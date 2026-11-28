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
    assert client.get(f"{PREFIX}/profiles/{profile_id}").json()["criteria"]
    territories = client.get(PREFIX + "/territories").json()
    assert next(item["enabled"] for item in territories if item["id"] == "ES")
    assert not next(item["enabled"] for item in territories if item["id"] == "EU27")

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
    assert all(item["constraint_status"] == "unverified" for item in analysis["results"])
    assert any(item["missing_metrics"] for item in analysis["results"])
    assert any(item["score"] is None for item in analysis["results"])

    request["weights"] = {key: int(key == "tertiary_education_pct") for key in request["weights"]}
    request["constraints"].append(
        {"metric_id": "flood_exposure_pct", "operator": "lte", "value": 0, "unit": "%"}
    )
    changed = client.post(PREFIX + "/analyses", json=request)
    assert changed.status_code == 200, changed.text
    results = changed.json()["results"]
    assert [item["region_id"] for item in results] != [item["region_id"] for item in analysis["results"]]
    assert any(item["constraint_status"] == "incompatible" for item in results)


@pytest.mark.parametrize(
    ("populate", "code"),
    [
        ({"weights": {"airport_distance_km": 1}}, "INVALID_ANALYSIS"),
        ({"weights": {"airport_distance_km": -1}}, "VALIDATION_ERROR"),
        ({"weights": {"airport_distance_km": True}}, "VALIDATION_ERROR"),
        ({"territory": {"countries": ["ES", "ES"]}}, "INVALID_TERRITORY"),
        ({"territory": {"countries": ["PT"]}}, "UNSUPPORTED_TERRITORY"),
        ({"territory": {"countries": ["ES"], "level": 3}}, "VALIDATION_ERROR"),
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
