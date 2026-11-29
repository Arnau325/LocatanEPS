import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import PROJECT_DIR, create_app

PREFIX = "/api/v1"
FIXTURES = PROJECT_DIR / "contracts/fixtures"


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(data_mode="fixture", data_dir=tmp_path))


def request_for(profile_id: str = "data_center") -> dict:
    return {"profile_id": profile_id, "territory": {"countries": ["ES"], "level": 2}}


@pytest.mark.parametrize("profile_id", ["data_center", "factory", "theme_park"])
def test_fixture_territory_to_analysis(client: TestClient, profile_id: str) -> None:
    assert client.get(PREFIX + "/health").json()["data_mode"] == "fixture"
    profiles = client.get(PREFIX + "/profiles").json()
    assert profile_id in {profile["id"] for profile in profiles}
    profile_payload = client.get(f"{PREFIX}/profiles/{profile_id}").json()
    assert profile_payload["criteria"]
    terrain_criterion = next(item for item in profile_payload["criteria"] if item["metric_id"] == "flat_land_share_pct")
    assert terrain_criterion["label"] == "Superficie de suelo llano"
    assert terrain_criterion["direction"] == "maximize"
    terrain_constraint = next(
        item for item in profile_payload["allowed_constraints"] if item["metric_id"] == "flat_land_share_pct"
    )
    assert "suelo llano" in terrain_constraint["description"]
    territories = {item["id"]: item for item in client.get(PREFIX + "/territories").json()}
    assert territories["ES"]["enabled"] and territories["ES"]["region_count"] == 19
    assert territories["NO"]["enabled"] and territories["NO"]["region_count"] == 7
    assert territories["EU27"]["enabled"] and territories["EU27"]["region_count"] == 244
    assert territories["EU27_NO"]["enabled"] and territories["EU27_NO"]["region_count"] == 251

    all_countries = ",".join(territories["EU27_NO"]["countries"])
    eu_coverage = client.get(PREFIX + "/coverage", params={"country": all_countries, "profile_id": profile_id})
    assert eu_coverage.status_code == 200
    assert eu_coverage.json()["enabled"] and eu_coverage.json()["region_count"] == 251
    eu_analysis = client.post(
        PREFIX + "/analyses",
        json={"profile_id": profile_id, "territory": {"countries": territories["EU27_NO"]["countries"], "level": 2}},
    )
    assert eu_analysis.status_code == 200, eu_analysis.text
    assert len(eu_analysis.json()["results"]) == 251

    territories_l3 = {item["id"]: item for item in client.get(PREFIX + "/territories?level=3").json()}
    assert territories_l3["ES"]["enabled"] and territories_l3["ES"]["region_count"] == 59
    assert territories_l3["NO"]["enabled"] and territories_l3["NO"]["region_count"] == 17
    assert territories_l3["EU27_NO"]["enabled"] and territories_l3["EU27_NO"]["region_count"] == 1182
    es_l3 = client.post(
        PREFIX + "/analyses",
        json={"profile_id": profile_id, "territory": {"countries": ["ES"], "level": 3}},
    )
    assert es_l3.status_code == 200, es_l3.text
    assert es_l3.json()["level"] == 3
    assert len(es_l3.json()["results"]) == 59

    coverage = client.get(PREFIX + "/coverage", params={"country": "ES", "profile_id": profile_id})
    assert coverage.json()["enabled"]
    geography = client.get(PREFIX + "/regions?country=ES&level=2")
    assert geography.status_code == 200
    feature_ids = {feature["properties"]["region_id"] for feature in geography.json()["features"]}

    result = client.post(PREFIX + "/analyses", json=request_for(profile_id))
    assert result.status_code == 200, result.text
    analysis = result.json()
    assert analysis["snapshot_id"] == client.get(PREFIX + "/snapshots/current").json()["snapshot_id"]
    assert analysis["data_mode"] == "fixture"
    assert {region["region_id"] for region in analysis["results"]} == feature_ids
    assert [item["rank"] for item in analysis["results"]] == list(range(1, len(feature_ids) + 1))
    best = analysis["results"][0]
    assert "metrics" not in best
    resource = f"{PREFIX}/analyses/{analysis['analysis_id']}"
    assert client.get(resource).json() == analysis
    detail = client.get(f"{resource}/regions/{best['region_id']}").json()
    assert detail["score"] == best["score"]
    assert {metric["provider"] for metric in detail["metrics"] if metric["raw_value"] is not None} == {
        "fixture"
    }
    assert client.get(f"{resource}/regions/XX00").status_code == 404


def test_weights_requirements_and_unknown_values(client: TestClient) -> None:
    request = json.loads((FIXTURES / "analysis-request.json").read_text(encoding="utf-8"))
    response = client.post(PREFIX + "/analyses", json=request)
    assert response.status_code == 200, response.text
    analysis = response.json()
    assert analysis["sustainability_enabled"] is True
    assert any(item["missing_metrics"] for item in analysis["results"])
    assert any(item["score"] is None for item in analysis["results"])
    scored = [item for item in analysis["results"] if item["score"] is not None]
    assert scored and all(item["sustainability_weight"] == pytest.approx(0.175) for item in scored)
    assert all(item["sustainability_score"] is not None for item in scored)

    request["weights"] = {key: float(key == "wind_capacity_factor_pct") for key in request["weights"]}
    request["constraints"].append(
        {"metric_id": "flood_exposure_pct", "operator": "lte", "value": 0, "unit": "%"}
    )
    changed = client.post(PREFIX + "/analyses", json=request)
    assert changed.status_code == 200, changed.text
    results = changed.json()["results"]
    assert [item["region_id"] for item in results] != [item["region_id"] for item in analysis["results"]]
    assert any(item["constraint_status"] == "incompatible" for item in results)


def test_sustainability_toggle_in_analyses_and_coverage(client: TestClient) -> None:
    cov_on = client.get(
        PREFIX + "/coverage",
        params={"country": "ES", "profile_id": "theme_park", "subtype_id": "destination_resort", "sustainability_enabled": True},
    )
    cov_off = client.get(
        PREFIX + "/coverage",
        params={"country": "ES", "profile_id": "theme_park", "subtype_id": "destination_resort", "sustainability_enabled": False},
    )
    assert cov_on.status_code == 200 and cov_on.json()["sustainability_enabled"] is True
    assert cov_off.status_code == 200 and cov_off.json()["sustainability_enabled"] is False

    res_on = client.post(
        PREFIX + "/analyses",
        json={
            "profile_id": "theme_park",
            "subtype_id": "destination_resort",
            "sustainability_enabled": True,
            "territory": {"countries": ["ES"], "level": 2},
        },
    ).json()
    res_off = client.post(
        PREFIX + "/analyses",
        json={
            "profile_id": "theme_park",
            "subtype_id": "destination_resort",
            "sustainability_enabled": False,
            "territory": {"countries": ["ES"], "level": 2},
        },
    ).json()
    assert res_on["sustainability_enabled"] is True
    assert res_off["sustainability_enabled"] is False
    top_on = next(r for r in res_on["results"] if r["score"] is not None)
    top_off = next(r for r in res_off["results"] if r["region_id"] == top_on["region_id"])
    assert top_on["sustainability_weight"] == pytest.approx(0.175)
    assert top_on["sustainability_score"] is not None
    assert top_off["sustainability_weight"] == 0.0
    assert top_off["sustainability_score"] is None
    assert top_off["score"] == pytest.approx(top_off["operational_score"])


@pytest.mark.parametrize(
    ("populate", "code"),
    [
        ({"weights": {"airport_distance_km": 1}}, "INVALID_ANALYSIS"),
        ({"weights": {"airport_distance_km": -1}}, "VALIDATION_ERROR"),
        ({"weights": {"airport_distance_km": True}}, "VALIDATION_ERROR"),
        ({"territory": {"countries": ["ES", "ES"]}}, "INVALID_TERRITORY"),
        ({"territory": {"countries": ["CH"]}}, "UNSUPPORTED_TERRITORY"),
        ({"territory": {"countries": ["ES"], "level": 4}}, "VALIDATION_ERROR"),
        ({"profile_id": "../../private"}, "VALIDATION_ERROR"),
    ],
)
def test_consistent_input_errors(client: TestClient, populate: dict, code: str) -> None:
    response = client.post(PREFIX + "/analyses", json=request_for() | populate)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["request_id"]


def test_size_limit_and_cors(client: TestClient) -> None:
    origin = "http://localhost:3000"
    response = client.post(
        PREFIX + "/analyses",
        content=b" " * 40_000,
        headers={"Origin": origin},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"
    assert response.headers["access-control-allow-origin"] == origin
    denied = client.get(PREFIX + "/profiles", headers={"Origin": "https://external.invalid"})
    assert "access-control-allow-origin" not in denied.headers


def test_real_without_snapshot_returns_503_without_fixture_fallback(tmp_path: Path) -> None:
    client = TestClient(create_app(data_mode="real", data_dir=tmp_path))
    response = client.post(PREFIX + "/analyses", json=request_for())
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SNAPSHOT_UNAVAILABLE"


def test_contract_fixture_matches_live_response(client: TestClient) -> None:
    request = json.loads((FIXTURES / "analysis-request.json").read_text(encoding="utf-8"))
    expected = json.loads((FIXTURES / "analysis-response.json").read_text(encoding="utf-8"))
    result = client.post(PREFIX + "/analyses", json=request)
    assert result.status_code == 200, result.text
    result_payload = result.json()
    assert result_payload | {"analysis_id": expected["analysis_id"]} == expected


def test_published_schemas_match_runtime(client: TestClient) -> None:
    from jsonschema import Draft202012Validator

    contracts = FIXTURES.parent
    published = json.loads((contracts / "openapi.json").read_text(encoding="utf-8"))
    assert client.get("/openapi.json").json() == published

    observation = json.loads((FIXTURES / "observation.json").read_text(encoding="utf-8"))
    schema = json.loads((contracts / "observation.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(observation)
