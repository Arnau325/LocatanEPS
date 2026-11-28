import asyncio
import json
from copy import deepcopy
from datetime import UTC, date, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app.domain.profiles import load_registry
from app.etl.collect import load_point_mapping
from app.etl.locatan_pilot import aggregate_metric, fetch_points
from app.etl.snapshot import build_snapshot
from app.geo.nuts import GEOGRAPHY_SOURCE, Sample
from app.infrastructure.repositories import FixtureRepository
from app.main import PROJECT_DIR, create_app
from app.providers.locatan import LocatanClient

CONFIG = PROJECT_DIR / "config"


def test_batches_preserve_point_order_and_isolate_failures(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCATAN_API_KEY", "pilot-test")
    batches = []

    def respond(request):
        assert request.url.path == "/v1/fetch/batch"
        points = json.loads(request.content)["locations"]
        batches.append(len(points))
        if len(points) == 1:
            return httpx.Response(422)
        return httpx.Response(
            200,
            json={
                "results": [
                    {"index": index, "ok": index != 3, "result": point}
                    for index, point in reversed(list(enumerate(points)))
                ]
            },
        )

    async def run():
        async with LocatanClient(
            env_path=tmp_path / ".env", transport=httpx.MockTransport(respond)
        ) as client:
            points = [Sample(40, -4 + index / 100, 1) for index in range(26)]
            return await fetch_points(client, points, ["slope_deg"])

    results = asyncio.run(run())
    assert sorted(batches) == [1, 25]
    assert results[0] == {"lat": 40, "lng": -4}
    assert results[3] is None and results[25] is None
    assert results[24]["lng"] == pytest.approx(-3.76)


def test_spatial_threshold_and_licence_diagnostics():
    mapping = load_point_mapping(CONFIG / "mappings/locatan.yaml")["flood_exposure_pct"]
    definition = load_registry(CONFIG).metrics["flood_exposure_pct"]
    covered = {
        "fetched_at": "2026-01-01T00:00:00Z",
        "fields": {
            mapping.field: {
                "value": 0.5,
                "status": "ok",
                "unit": "m",
                "source": "Test data",
                "source_url": "https://example.test/data",
                "licence": "test licence",
                "dataset_vintage": "2025",
            }
        },
    }
    samples = [Sample(40, -4, 8), Sample(41, -4, 2)]
    responses = [covered, {"fields": {}}]
    inputs = ("ES51", samples, responses, mapping, definition)
    as_of = date(2026, 1, 1)
    row, reasons = aggregate_metric(*inputs, as_of)
    assert row.status == "ok"
    assert row.spatial_coverage == 0.8 and row.value == 100
    assert reasons == {"ok": 1, "absent": 1}
    without_licence = deepcopy(covered)
    without_licence["fields"][mapping.field].pop("licence")
    row, reasons = aggregate_metric("ES51", samples, [without_licence, responses[1]], mapping, definition, as_of)
    assert row.value == 100 and row.spatial_coverage == 0.8
    assert reasons == {"ok": 1, "absent": 1}
    second_location = deepcopy(covered)
    second_location["fields"][mapping.field]["source_url"] = "https://example.test/other-feature"
    row, _ = aggregate_metric(
        "ES51", samples, [covered, second_location], mapping, definition, as_of,
    )
    assert row.status == "ok" and row.spatial_coverage == 1
    assert "multiple_source_links" in row.quality_flags


def test_real_pilot_coverage_and_snapshot_publication(tmp_path):
    registry = load_registry(CONFIG)
    fixture = FixtureRepository(
        PROJECT_DIR / "contracts/fixtures", tmp_path / "geometry", registry.version
    ).load()
    regions = tuple(region for region in fixture.regions if region.country_code == "ES")
    ids = {region.id for region in regions}
    geometry = {
        **fixture.geometry,
        "geography_source": GEOGRAPHY_SOURCE,
        "features": [
            feature for feature in fixture.geometry["features"] if feature["properties"]["region_id"] in ids
        ],
    }
    options = {
        "data_dir": tmp_path,
        "geometry": geometry,
        "regions": regions,
        "registry": registry,
        "mode": "real",
        "publish": True,
    }
    metrics = {"substation_distance_km", "flat_land_share_pct", "flood_exposure_pct"}
    licensed = tuple(
        row.model_copy(
            update={
                "provider": "locatan",
                "source_url": "https://example.test/data",
                "licence": "test licence",
                "dataset_vintage": str(date.today().year),
                "quality_flags": [],
                "fetched_at": datetime.now(UTC),
            }
        )
        for row in fixture.observations
        if row.region_id == "ES51" and row.metric_id in metrics and row.status == "ok"
    )
    assert len(licensed) == 3
    unavailable = tuple(
        row.model_copy(update={"status": "out_of_coverage", "value": None}) for row in licensed
    )
    build_snapshot(**options, observations=unavailable)
    assert not (tmp_path / "current.json").exists()
    diagnostic = build_snapshot(**options, observations=unavailable, diagnostic=True)

    client = TestClient(create_app(data_mode="real", data_dir=tmp_path))
    params = {"profile_id": "data_center_locatan", "country": "ES"}
    coverage = client.get("/api/v1/coverage", params=params).json()
    assert coverage["snapshot_id"] == diagnostic.snapshot_id
    assert not coverage["enabled"] and coverage["region_count"] == len(regions)
    catalonia = next(region for region in coverage["regions"] if region["region_id"] == "ES51")
    assert {metric["status"] for metric in catalonia["missing_metrics"]} == {"out_of_coverage"}

    active = build_snapshot(**options, observations=licensed)
    build_snapshot(**options, observations=unavailable, diagnostic=True)
    coverage = client.get("/api/v1/coverage", params=params).json()
    assert coverage["snapshot_id"] == active.snapshot_id
    assert coverage["enabled"] and coverage["eligible_regions"] == 1
    analysis = client.post(
        "/api/v1/analyses",
        json={
            "profile_id": params["profile_id"],
            "territory": {"countries": ["ES"]},
            "snapshot_id": active.snapshot_id,
        },
    )
    assert analysis.status_code == 200
    results = analysis.json()["results"]
    assert [(row["region_id"], row["rank"]) for row in results if row["score"] is not None] == [("ES51", 1)]
    assert all(row["rank"] == 0 for row in results if row["score"] is None)

    factory = {
        "profile_id": "factory_locatan",
        "territory": {"countries": ["ES"]},
        "weights": {
            "substation_distance_km": 30,
            "flat_land_share_pct": 20,
            "flood_exposure_pct": 30,
            "airport_distance_km": 20,
        },
    }
    response = client.post("/api/v1/analyses", json=factory)
    assert response.status_code == 200
    catalonia = next(row for row in response.json()["results"] if row["region_id"] == "ES51")
    assert catalonia["data_coverage"] == pytest.approx(1.0)
    assert catalonia["status"] == "provisional"
    factory["weights"]["airport_distance_km"] = 21
    response = client.post("/api/v1/analyses", json=factory)
    assert response.status_code == 200
    assert all(row["score"] is None and row["rank"] == 0 for row in response.json()["results"])
