from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domain.models import Observation, Region
from app.domain.profiles import load_registry
from app.domain.scoring import evaluate
from app.main import PROJECT_DIR, create_app

PREFIX = "/api/v1"


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(data_mode="fixture", data_dir=tmp_path))


def _obs(region_id: str, metric_id: str, value: float | None, unit: str) -> Observation:
    return Observation(
        region_id=region_id,
        metric_id=metric_id,
        value=value,
        unit=unit,
        status="absent" if value is None else "ok",
        provider="test",
        source="test",
        spatial_coverage=0.95 if value is not None else None,
        method_version="1.0.0",
    )


def test_mandatory_environmental_policy_cannot_be_compensated() -> None:
    registry = load_registry(PROJECT_DIR / "config")
    profile = registry.profiles["data_center"]
    regions = [
        Region(id="ES11", name="Región Verde", country_code="ES"),
        Region(id="ES12", name="Región Dañina", country_code="ES"),
        Region(id="ES13", name="Región Sin Datos", country_code="ES"),
    ]
    observations = []
    for region_id in ("ES11", "ES12", "ES13"):
        is_best_econ = region_id == "ES12"
        observations.extend(
            [
                _obs(region_id, "substation_distance_km", 1.0 if is_best_econ else 15.0, "km"),
                _obs(region_id, "broadband_coverage_pct", 100.0 if is_best_econ else 75.0, "%"),
                _obs(region_id, "tertiary_education_pct", 55.0 if is_best_econ else 30.0, "%"),
                _obs(region_id, "road_access_distance_km", 2.0 if is_best_econ else 15.0, "km"),
                _obs(region_id, "flat_land_share_pct", 75.0 if is_best_econ else 40.0, "%"),
                _obs(region_id, "flood_exposure_pct", 0.0, "%"),
            ]
        )
    # ES11 passes mandatory policy; ES12 fails protected_land_share_pct; ES13 is missing renewable land
    observations.extend(
        [
            _obs("ES11", "protected_land_share_pct", 20.0, "%"),
            _obs("ES11", "water_stress_index", 25.0, "%"),
            _obs("ES11", "renewable_suitable_land_pct", 25.0, "%"),
            _obs("ES12", "protected_land_share_pct", 85.0, "%"),
            _obs("ES12", "water_stress_index", 20.0, "%"),
            _obs("ES12", "renewable_suitable_land_pct", 30.0, "%"),
            _obs("ES13", "protected_land_share_pct", 20.0, "%"),
            _obs("ES13", "water_stress_index", 25.0, "%"),
            _obs("ES13", "renewable_suitable_land_pct", None, "%"),
        ]
    )

    results = evaluate(
        regions,
        observations,
        profile,
        registry.metrics,
        mandatory_policy=registry.mandatory_policy,
    )
    by_id = {item.region_id: item for item in results}
    assert by_id["ES11"].constraint_status == "compatible"
    assert by_id["ES12"].constraint_status == "incompatible"
    assert by_id["ES13"].constraint_status == "unverified"
    assert [item.region_id for item in results] == ["ES11", "ES13", "ES12"]
    assert any(c.origin == "environmental_policy" and c.status == "fail" for c in by_id["ES12"].constraints)
    assert any(c.origin == "renewable_policy" and c.status == "unverified" for c in by_id["ES13"].constraints)


@pytest.mark.parametrize(
    "profile_id",
    ["logistics_hub", "solar_wind_farm", "rd_center", "battery_gigafactory", "custom"],
)
def test_new_presets_and_mandatory_policy_exposed_in_api(client: TestClient, profile_id: str) -> None:
    profile = client.get(f"{PREFIX}/profiles/{profile_id}").json()
    assert profile["id"] == profile_id
    assert len(profile["mandatory_policy"]) >= 4
    response = client.post(
        f"{PREFIX}/analyses",
        json={"profile_id": profile_id, "territory": {"countries": ["ES"], "level": 2}},
    )
    assert response.status_code == 200, response.text
    analysis = response.json()
    assert len(analysis["results"]) == 19
    first = analysis["results"][0]
    detail = client.get(f"{PREFIX}/analyses/{analysis['analysis_id']}/regions/{first['region_id']}").json()
    assert any(c["origin"] in {"environmental_policy", "renewable_policy"} for c in detail["constraints"])


def test_requirements_advisor_parses_natural_language(client: TestClient) -> None:
    response = client.post(
        f"{PREFIX}/requirements/parse",
        json={
            "description": (
                "Quiero construir una fábrica de baterías con 25 MW de potencia eléctrica, "
                "acceso a carretera, agua suficiente y generación solar fotovoltaica."
            )
        },
    )
    assert response.status_code == 200, response.text
    proposal = response.json()
    assert proposal["recommended_profile_id"] == "battery_gigafactory"
    assert proposal["detected_sector"] == "industrial"
    assert sum(proposal["suggested_weights"].values()) > 100.0
    assert proposal["suggested_weights"]["substation_distance_km"] >= 50.0
    # El advisor debe detectar al menos agua o solar como restricción sugerida
    constraint_metrics = {c["metric_id"] for c in proposal["suggested_constraints"]}
    assert constraint_metrics & {"water_stress_index", "renewable_suitable_land_pct", "substation_distance_km"}, (
        f"Se esperaban restricciones relacionadas con agua/solar/subestación, se obtuvo: {constraint_metrics}"
    )
    assert len(proposal["environmental_guarantees"]) >= 4
