import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from shapely.geometry import MultiPolygon, Point, box, mapping

from app.application.territories import SUPPORTED_COUNTRIES
from app.domain.profiles import load_registry
from app.etl.collect import (
    FetchReading,
    aggregate_points,
    load_point_mapping,
    pilot,
    read_fetch,
)
from app.etl.snapshot import build_snapshot
from app.geo.nuts import Sample, prepare_geography, sample_region, to_equal_area
from app.infrastructure.repositories import FixtureRepository
from app.providers.locatan import LocatanClient, LocatanError

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def field_mapping():
    return load_point_mapping(ROOT / "config/mappings/locatan.yaml")


def test_dry_run_skips_transport_and_key(tmp_path, monkeypatch, field_mapping):
    monkeypatch.delenv("LOCATAN_API_KEY", raising=False)

    async def run():
        async with LocatanClient(
            env_path=tmp_path / ".env",
            dry_run=True,
            transport=httpx.MockTransport(lambda _: pytest.fail("Dry run contacted network")),
        ) as client:
            result = await pilot(client, field_mapping, proximity=True)
            assert result["cost_cap_eur_cents"] == 0
            assert (await client.search_areas({}))["cost_cap_eur_cents"] == 5

    asyncio.run(run())


def test_pilot_reads_local_key_and_checks_response_shape(tmp_path, monkeypatch, field_mapping):
    monkeypatch.setenv("LOCATAN_API_KEY", "before-local-env")
    monkeypatch.delenv("LOCATAN_API_KEY", raising=False)
    key_file = tmp_path / ".env"
    key_file.write_text("LOCATAN_API_KEY=unit-test-only\n")
    seen = []

    def respond(request):
        path = request.url.path
        seen.append(path)
        if path == "/v1/coverage/country":
            assert request.headers.get("Authorization") is None
            assert request.url.params.get("country") == "ES"
            return httpx.Response(200, json={"area_search_grains": ["municipi"]})
        assert request.headers["Authorization"] == "Bearer unit-test-only"
        if path == "/v1/fetch":
            assert json.loads(request.content)["fields"] == ["elevation_m"]
            return httpx.Response(
                200,
                json={
                    "fetched_at": "2026-01-01T12:00:00Z",
                    "fields": {
                        "elevation_m": {"status": "ok", "value": 0.0, "unit": "m", "source": "Test"},
                    },
                },
            )
        if path == "/v1/catalog" and request.url.params.get("kind") == "sets":
            return httpx.Response(
                200,
                json={
                    "sets": [{"key": "@airports", "enabled": True}, {"key": "@substations", "enabled": True}]
                },
            )
        assert path == "/v1/proximity"
        assert json.loads(request.content)["mode"] == "straightline"
        assert json.loads(request.content)["max_cost_eur_cents"] == 0
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "distance_m": 12000,
                        "unit": "m",
                        "source": "Test",
                        "source_url": "https://example.com",
                        "licence": "test licence",
                        "dataset_vintage": "2026",
                    }
                ],
                "partial_failures": [{"code": "out_of_coverage"}],
                "fetched_at": "2026-01-01T12:00:00Z",
            },
        )

    async def run():
        async with LocatanClient(env_path=key_file, transport=httpx.MockTransport(respond)) as client:
            result = await pilot(client, field_mapping, proximity=True)
            assert result["measurements"]["elevation_m"]["source"] == "Test"
            assert set(result["measurements"]) == {"elevation_m"}
            assert "slope_deg" not in result["measurements"]
            assert result["proximity"]["airport_distance_km"]["partial_failures"] == ["out_of_coverage"]
            assert result["proximity"]["airport_distance_km"]["value"] == 12
            assert result["proximity"]["airport_distance_km"]["unit"] == "km"
            assert "substation_distance_km" in result["proximity"]
            assert "unit-test-only" not in json.dumps(result)

    asyncio.run(run())
    assert seen == [
        "/v1/fetch",
        "/v1/coverage/country",
        "/v1/catalog",
        "/v1/proximity",
        "/v1/proximity",
    ]


def test_paid_is_opt_in_and_retries_same_request_once(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCATAN_API_KEY", "unit-test-only")
    monkeypatch.setenv("LOCATAN_BUDGET_EUR_CENTS", "5")
    seen = []

    def respond(request):
        seen.append((request.headers["Idempotency-Key"], request.content))
        if len(seen) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"matches": []})

    async def run():
        async with LocatanClient(
            env_path=tmp_path / ".env", transport=httpx.MockTransport(respond)
        ) as client:
            with pytest.raises(LocatanError, match="autorización"):
                await client.search_areas({})
            await client.search_areas({"country": "ES"}, allow_paid=True)
            with pytest.raises(LocatanError, match="presupuesto"):
                await client.search_areas({"country": "ES"}, allow_paid=True)

    asyncio.run(run())
    assert len(seen) == 2
    assert seen[0] == seen[1]
    assert json.loads(seen[0][1])["max_cost_eur_cents"] == 5


def test_catalog_cursor_and_unauthorized_requests(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCATAN_API_KEY", "unit-test-only")
    paths = []

    def respond(request):
        path = request.url.path
        paths.append(path)
        if path == "/v1/fetch":
            return httpx.Response(401, json={"sensitive": "must not leak"})
        assert path == "/v1/catalog"
        assert request.url.params.get("kind") == "fields"
        assert request.url.params.get("operation") == "fetch"
        if request.url.params.get("cursor") is None:
            return httpx.Response(200, json={"fields": [{"key": "first"}], "next_cursor": "page-two"})
        return httpx.Response(200, json={"fields": [{"key": "second"}], "next_cursor": None})

    async def run():
        async with LocatanClient(
            env_path=tmp_path / ".env", transport=httpx.MockTransport(respond)
        ) as client:
            assert await client.catalog_fields("fetch") == [{"key": "first"}, {"key": "second"}]
            with pytest.raises(LocatanError, match=r"HTTP 401 en POST /v1/fetch\.$"):
                await client.fetch(1, 2, ["elevation_m"])

    asyncio.run(run())
    assert paths == ["/v1/catalog", "/v1/catalog", "/v1/fetch"]


def test_fetch_preserves_unknown_and_validates_units():
    def payload(value, unit="m", status="ok"):
        return {"fields": {"field": {"value": value, "unit": unit, "status": status}}}

    assert read_fetch(payload(0), "field", "m").value == 0
    assert read_fetch(payload(None, status="absent"), "field", "m").value is None
    assert read_fetch(payload(0, status="out_of_coverage"), "field", "m").value is None
    with pytest.raises(LocatanError, match="unidad"):
        read_fetch(payload(1, unit="km"), "field", "m")
    with pytest.raises(LocatanError, match="valor"):
        read_fetch(payload(True), "field", "m")


def test_sampling_is_inside_reproducible_and_preserves_island_area():
    shape = MultiPolygon([box(-9, 43, -8.1, 43.4), box(-8.0, 43.1, -7.98, 43.12)])
    samples = sample_region(mapping(shape), 50)
    assert samples == sample_region(mapping(shape), 50)
    assert len(samples) > 1
    assert all(shape.covers(Point(sample.longitude, sample.latitude)) for sample in samples)
    assert sum(sample.area_km2 for sample in samples) == pytest.approx(to_equal_area(shape).area / 1e6)
    assert any(sample.longitude > -8 for sample in samples)


def test_prepare_geography_includes_eu27_and_norway(tmp_path):
    features = []
    for index, code in enumerate(sorted(SUPPORTED_COUNTRIES)):
        lon = -10 + (index % 7) * 4
        lat = 38 + (index // 7) * 5
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "NUTS_ID": f"{code}01",
                    "CNTR_CODE": code,
                    "LEVL_CODE": 2,
                    "NAME_LATN": f"Región {code}",
                    "NUTS_NAME": f"Región {code}",
                },
                "geometry": mapping(box(lon, lat, lon + 1, lat + 1)),
            }
        )
    features.append(
        {
            "type": "Feature",
            "properties": {
                "NUTS_ID": "CH01",
                "CNTR_CODE": "CH",
                "LEVL_CODE": 2,
                "NAME_LATN": "Suiza",
                "NUTS_NAME": "Suiza",
            },
            "geometry": mapping(box(7, 46, 8, 47)),
        }
    )
    source = tmp_path / "gisco.geojson"
    source.write_text(json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8")
    out = tmp_path / "prepared"
    assert prepare_geography(source, out) == len(SUPPORTED_COUNTRIES)
    prepared = json.loads((out / "geometry.geojson").read_text(encoding="utf-8"))
    countries = {item["properties"]["country_code"] for item in prepared["features"]}
    assert countries == set(SUPPORTED_COUNTRIES)
    assert "NO" in countries and "CH" not in countries


def reading(value, status="ok"):
    return FetchReading(
        status,
        value,
        "m",
        "Test terrain",
        "https://example.com",
        "test licence",
        "2026",
        datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_regional_proportion_uses_degrees_without_requiring_a_licence(field_mapping):
    definition = field_mapping["flat_land_share_pct"]
    samples = [(Sample(43, -7, 7), reading(2.5)), (Sample(43, -8, 2), reading(3))]
    args = ("ES51", "flat_land_share_pct", definition)
    samples.append((Sample(43, -9, 1), reading(None, "absent")))
    regional = aggregate_points(*args, samples)
    assert regional.value == pytest.approx(700 / 9)
    assert regional.spatial_coverage == pytest.approx(0.9)
    assert regional.source_url == "https://example.com"
    samples_without_licence = [
        (sample, replace(reading_item, licence=None))
        for sample, reading_item in samples
    ]
    without_licence = aggregate_points(*args, samples_without_licence)
    assert without_licence.value == regional.value
    missing = aggregate_points(*args, [(Sample(43, -9, 1), reading(None, "absent"))])
    assert missing.status == "absent"
    assert missing.value is None


def test_regional_distance_weighted_median_converts_metres(field_mapping):
    definition = field_mapping["substation_distance_km"]
    regional = aggregate_points(
        "ES51",
        "substation_distance_km",
        definition,
        [(Sample(43, -9, 3), reading(100)), (Sample(43, -8, 4), reading(1000))],
    )
    assert regional.value == pytest.approx(1)
    assert regional.unit == "km"


def test_snapshot_write_and_publish_fixture_are_isolated(tmp_path):
    registry = load_registry(ROOT / "config")
    fixture = FixtureRepository(
        ROOT / "contracts/fixtures",
        tmp_path / "no-geometry",
        registry.version,
    ).load()
    args = {
        "data_dir": tmp_path,
        "regions": fixture.regions,
        "observations": fixture.observations,
        "geometry": fixture.geometry,
        "registry": registry,
    }
    manifest = build_snapshot(**args, mode="fixture", publish=True)
    assert manifest == build_snapshot(**args, mode="fixture", publish=True)
    assert (tmp_path / manifest.snapshot_id / "observations.parquet").is_file()
    assert not (tmp_path / "current.json").exists()
    assert json.loads((tmp_path / "fixture-current.json").read_text())["snapshot_id"] == manifest.snapshot_id
    with pytest.raises(ValueError, match="GISCO"):
        build_snapshot(**args, mode="real", publish=True)


def test_locatan_404_error_identifies_http_method_and_path(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCATAN_API_KEY", "unit-test-only")
    key_file = tmp_path / ".env"
    key_file.write_text("")

    async def run():
        async with LocatanClient(
            env_path=key_file,
            transport=httpx.MockTransport(
                lambda _: httpx.Response(404, json={"error": {"code": "not_found"}})
            ),
        ) as client:
            with pytest.raises(LocatanError, match=r"GET /v1/catalog.*not_found"):
                await client.proximity_sets()

    asyncio.run(run())
