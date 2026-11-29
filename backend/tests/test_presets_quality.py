"""Auditoría automatizada de especialización, coherencia metodológica y cuota transversal de sostenibilidad (82,5 % / 17,5 %)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domain.profiles import load_registry, profile_view, resolve_profile
from app.domain.scoring import evaluate
from app.infrastructure.repositories import FixtureRepository
from app.main import create_app

PROJECT_DIR = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_DIR / "config"
REGISTRY = load_registry(CONFIG_DIR)
SNAPSHOT = FixtureRepository(
    PROJECT_DIR / "contracts/fixtures",
    PROJECT_DIR / "contracts/fixtures/regions.geojson",
    REGISTRY.version,
).load()
ES_REGIONS = [region for region in SNAPSHOT.regions if region.country_code == "ES" and region.level == 2]
ES_OBSERVATIONS = [obs for obs in SNAPSHOT.observations if obs.region_id in {r.id for r in ES_REGIONS}]


@pytest.mark.parametrize(
    "profile_id",
    ["data_center", "factory", "logistics_hub", "rd_center", "theme_park", "custom"],
)
def test_presets_define_complete_business_methodology_and_balanced_sustainability(profile_id: str) -> None:
    profile = REGISTRY.profiles[profile_id]
    view = profile_view(profile, REGISTRY.metrics)

    assert profile.business_objective and len(profile.business_objective) >= 40
    assert profile.operational_needs
    assert profile.essential_requirements
    assert profile.key_preferences
    assert profile.unmeasurable_indicators
    assert profile.methodological_limitations

    for criterion in view.criteria:
        assert criterion.rationale and len(criterion.rationale) >= 20
        assert criterion.weight_justification and len(criterion.weight_justification) >= 15

    # Todo perfil base reparte exactamente 82,5 % operativa y 17,5 % sostenibilidad
    op_sum = sum(c.weight for c in profile.criteria if c.pillar == "operational")
    sust_sum = sum(c.weight for c in profile.criteria if c.pillar == "sustainability")
    assert op_sum == pytest.approx(82.5)
    assert sust_sum == pytest.approx(17.5)

    # Seguridad básica T100 y temperatura permanecen siempre en el bloque operativo
    for c in profile.criteria:
        if c.metric_id in {"flood_exposure_pct", "mean_temperature_c"}:
            assert c.pillar == "operational"

    # Ningún preset ni subtipo aplica restricciones bloqueantes ocultas si el usuario no solicita ninguna
    resolved_default = resolve_profile(profile, REGISTRY.metrics, subtype_id=profile.default_subtype_id)
    assert resolved_default.derived_constraints == []
    assert resolved_default.sustainability_enabled is True
    results = evaluate(ES_REGIONS, ES_OBSERVATIONS, resolved_default.profile, REGISTRY.metrics)
    assert all(item.constraints == [] for item in results)
    assert all(item.constraint_status == "compatible" for item in results)

    # Al desactivar sostenibilidad (OFF), todos los criterios sostenibles pasan a 0 y se mantiene el núcleo operativo
    resolved_off = resolve_profile(
        profile,
        REGISTRY.metrics,
        subtype_id=profile.default_subtype_id,
        sustainability_enabled=False,
    )
    assert resolved_off.sustainability_enabled is False
    for c in resolved_off.profile.criteria:
        if c.pillar == "sustainability":
            assert c.weight == 0.0
    assert sum(c.weight for c in resolved_off.profile.criteria if c.pillar == "operational") == pytest.approx(82.5)


@pytest.mark.parametrize(
    ("profile_id", "expected_subtypes"),
    [
        ("data_center", {"hyperscale_ai", "colocation_edge", "regional_cloud"}),
        ("factory", {"food_beverage", "chemical_process", "advanced_manufacturing", "light_assembly"}),
        ("logistics_hub", {"regional_distribution", "last_mile_urban", "cold_chain_logistics"}),
        ("rd_center", {"software_digital_rd", "biotech_experimental_lab"}),
        ("theme_park", {"amusement_park", "water_park", "destination_resort"}),
    ],
)
def test_subtypes_preserve_82_5_17_5_split_and_differentiate_activities(
    profile_id: str, expected_subtypes: set[str]
) -> None:
    profile = REGISTRY.profiles[profile_id]
    assert {sub.id for sub in profile.subtypes} == expected_subtypes
    assert profile.default_subtype_id in expected_subtypes
    assert len(profile.questionnaire) >= 3

    rankings_by_subtype: dict[str, list[str]] = {}
    positive_sets: dict[str, dict[str, float]] = {}

    for subtype in profile.subtypes:
        for criterion in subtype.criteria:
            assert criterion.rationale and len(criterion.rationale) >= 20
            assert criterion.weight_justification and len(criterion.weight_justification) >= 15
            if criterion.metric_id in {"flood_exposure_pct", "mean_temperature_c"}:
                assert criterion.pillar == "operational"

        op_sum = sum(c.weight for c in subtype.criteria if c.pillar == "operational")
        sust_sum = sum(c.weight for c in subtype.criteria if c.pillar == "sustainability")
        assert op_sum == pytest.approx(82.5)
        assert sust_sum == pytest.approx(17.5)

        active = {c.metric_id: c.weight for c in subtype.criteria if c.weight > 0}
        assert sum(active.values()) == pytest.approx(100.0)
        positive_sets[subtype.id] = active

        resolved = resolve_profile(profile, REGISTRY.metrics, subtype_id=subtype.id)
        evaluated = evaluate(ES_REGIONS, ES_OBSERVATIONS, resolved.profile, REGISTRY.metrics)
        rankings_by_subtype[subtype.id] = [item.region_id for item in evaluated]

    # Dos subtipos distintos nunca comparten exactamente el mismo modelo de criterios/pesos ni el mismo ranking
    subtype_ids = sorted(expected_subtypes)
    for idx, left in enumerate(subtype_ids):
        for right in subtype_ids[idx + 1 :]:
            assert positive_sets[left] != positive_sets[right]
            assert rankings_by_subtype[left] != rankings_by_subtype[right]


def test_questionnaires_materially_alter_weights_and_constraints() -> None:
    # 1. Data Center: refrigeración evaporativa + 80 MW + PPA renovable colindante
    dc = REGISTRY.profiles["data_center"]
    dc_dry = resolve_profile(dc, REGISTRY.metrics, subtype_id="hyperscale_ai")
    assert dc_dry.weights["domestic_water_use_per_capita"] == pytest.approx(2.0)
    assert dc_dry.weights["wind_capacity_factor_pct"] == pytest.approx(8.5)

    dc_wet_solar = resolve_profile(
        dc,
        REGISTRY.metrics,
        subtype_id="hyperscale_ai",
        answers={
            "power_capacity_mw": 80,
            "cooling_technology": "evaporative_towers",
            "energy_sourcing": "onsite_solar_ppa",
        },
    )
    assert dc_wet_solar.weights["domestic_water_use_per_capita"] == pytest.approx(8.0)
    assert dc_wet_solar.weights["wind_capacity_factor_pct"] == pytest.approx(13.5)
    assert dc_wet_solar.weights["substation_distance_km"] > dc_dry.weights["substation_distance_km"]
    constraint_map = {(c.metric_id, c.operator): c.value for c in dc_wet_solar.derived_constraints}
    assert constraint_map[("nearby_grid_demand_capacity_mw", "gte")] == 80

    # 2. Fábrica alimentaria con potencia alta + Just-in-Time
    factory = REGISTRY.profiles["factory"]
    food = resolve_profile(
        factory,
        REGISTRY.metrics,
        subtype_id="food_beverage",
        answers={"power_demand_mw": 30, "logistics_urgency": "just_in_time_corridor"},
    )
    assert food.weights["road_access_distance_km"] == pytest.approx(42.5)
    assert food.weights["substation_distance_km"] == pytest.approx(25.0)
    food_constraints = {(c.metric_id, c.operator): c.value for c in food.derived_constraints}
    assert food_constraints[("nearby_grid_demand_capacity_mw", "gte")] == 30
    assert food_constraints[("road_access_distance_km", "lte")] == 15

    # 3. Ocio/Hotel: parque temático o resort con foco internacional
    park = REGISTRY.profiles["theme_park"]
    intl_park = resolve_profile(
        park,
        REGISTRY.metrics,
        subtype_id="amusement_park",
        answers={"visitor_origin_focus": "international_fly_in", "water_and_landscape_footprint": "high_water_amenity"},
    )
    assert intl_park.weights["airport_distance_km"] == pytest.approx(25.0)
    assert intl_park.weights["domestic_water_use_per_capita"] == pytest.approx(5.0)
    park_constraints = {(c.metric_id, c.operator): c.value for c in intl_park.derived_constraints}
    assert park_constraints[("airport_distance_km", "lte")] == 60


def test_api_subtype_questionnaire_and_advisor_flow(tmp_path: Path) -> None:
    client = TestClient(create_app(data_mode="fixture", data_dir=tmp_path))

    cov = client.get(
        "/api/v1/coverage",
        params={"profile_id": "factory", "subtype_id": "food_beverage", "country": "ES", "level": 2},
    )
    assert cov.status_code == 200
    assert cov.json()["subtype_id"] == "food_beverage"
    assert cov.json()["enabled"]

    bad_cov = client.get(
        "/api/v1/coverage",
        params={"profile_id": "factory", "subtype_id": "unknown_sub", "country": "ES"},
    )
    assert bad_cov.status_code == 422

    food_res = client.post(
        "/api/v1/analyses",
        json={
            "profile_id": "factory",
            "subtype_id": "food_beverage",
            "answers": {"power_demand_mw": 30, "logistics_urgency": "just_in_time_corridor"},
            "territory": {"countries": ["ES"], "level": 2},
        },
    )
    assert food_res.status_code == 200, food_res.text
    food_payload = food_res.json()
    assert food_payload["subtype_id"] == "food_beverage"
    assert food_payload["sustainability_enabled"] is True
    top_region = food_payload["results"][0]["region_id"]
    detail = client.get(f"/api/v1/analyses/{food_payload['analysis_id']}/regions/{top_region}").json()
    constraint_metrics = {c["metric_id"]: c["status"] for c in detail["constraints"]}
    assert "nearby_grid_demand_capacity_mw" in constraint_metrics
    assert "road_access_distance_km" in constraint_metrics

    chem_res = client.post(
        "/api/v1/analyses",
        json={
            "profile_id": "factory",
            "subtype_id": "chemical_process",
            "territory": {"countries": ["ES"], "level": 2},
        },
    )
    assert chem_res.status_code == 200
    assert [r["region_id"] for r in food_payload["results"]] != [
        r["region_id"] for r in chem_res.json()["results"]
    ]

    # Intérprete de texto libre hacia presets visibles, hoteles y sostenibilidad activa por defecto
    cases = [
        (
            "Planta alimentaria láctea con cadena de frío y salida directa a autovía",
            "factory",
            "food_beverage",
            True,
        ),
        (
            "Campus hyperscale de entrenamiento de IA de 120 MW con autoconsumo solar",
            "data_center",
            "hyperscale_ai",
            True,
        ),
        (
            "Hotel vacacional sostenible en destino costero con aeropuerto cercano",
            "theme_park",
            "destination_resort",
            True,
        ),
        (
            "Hub logístico de distribución regional junto a autopista",
            "logistics_hub",
            "regional_distribution",
            True,
        ),
        (
            "Centro de I+D biotecnológico con laboratorio experimental y agua ultrapura",
            "rd_center",
            "biotech_experimental_lab",
            True,
        ),
        (
            "Fábrica de envases junto a autovía, no nos interesa la sostenibilidad ni energías renovables",
            "factory",
            "light_assembly",
            False,
        ),
    ]
    for description, expected_profile, expected_subtype, expected_sust in cases:
        parsed = client.post("/api/v1/requirements/parse", json={"description": description})
        assert parsed.status_code == 200, parsed.text
        body = parsed.json()
        assert body["recommended_profile_id"] == expected_profile
        assert body["recommended_subtype_id"] == expected_subtype
        assert body["suggested_sustainability_enabled"] is expected_sust
        assert body["engine"] == "deterministic_nlu"
        if not expected_sust:
            assert body["suggested_weights"]["wind_capacity_factor_pct"] == 0.0
            assert body["suggested_weights"]["built_up_land_share_pct"] == 0.0
            assert body["suggested_weights"]["rail_line_distance_km"] == 0.0

    # Negaciones, conversión de unidades/tiempos y avisos de no medibles
    nuanced = client.post(
        "/api/v1/requirements/parse",
        json={
            "description": (
                "Centro de datos hyperscale de 0.08 GW en 150000 m2 sin consumo de agua ni aeropuerto cercano, "
                "a menos de 20 minutos de autovía, valorando acceso ferroviario y suelo barato"
            )
        },
    ).json()
    assert nuanced["recommended_profile_id"] == "data_center"
    assert nuanced["recommended_subtype_id"] == "hyperscale_ai"
    assert nuanced["suggested_sustainability_enabled"] is True
    assert nuanced["suggested_answers"]["power_capacity_mw"] == 80.0
    assert nuanced["suggested_answers"]["cooling_technology"] == "closed_loop_dry"
    assert nuanced["suggested_weights"]["domestic_water_use_per_capita"] == 0.0
    assert any("Sin consumo relevante de agua" in item for item in nuanced["exclusions_applied"])
    assert any("Sin dependencia aeroportuaria" in item for item in nuanced["exclusions_applied"])
    assert any("ferroviario" in item.lower() for item in nuanced["unmeasurable_notices"])
    assert any("precio de suelo" in item.lower() for item in nuanced["unmeasurable_notices"])
    c_map = {(c["metric_id"], c["operator"]): c["value"] for c in nuanced["suggested_constraints"]}
    assert c_map[("road_access_distance_km", "lte")] == 20.0
    assert c_map[("nearby_grid_demand_capacity_mw", "gte")] == 80.0

    # Integración híbrida con Gemini API simulada (y fallback cuando falla)
    import httpx

    from app.application.advisor import parse_requirements

    def _mock_gemini_transport(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == "test-key"
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        '{"profile_id": "logistics_hub", "subtype_id": "last_mile_urban", '
                                        '"sustainability_enabled": true, '
                                        '"confidence": "high", "summary": "Hub de reparto urbano electrificado en primera corona.", '
                                        '"answers": {"fleet_and_automation_mw": 8}, '
                                        '"detected_needs": ["Proximidad urbana para última milla"], '
                                        '"exclusions_applied": [], "unmeasurable_notices": []}'
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(_mock_gemini_transport)) as mock_http:
        hybrid = parse_requirements(
            "Nave de reparto capilar urbano con furgonetas eléctricas",
            REGISTRY,
            api_key="test-key",
            http_client=mock_http,
        )
    assert hybrid.engine == "gemini_hybrid"
    assert hybrid.recommended_profile_id == "logistics_hub"
    assert hybrid.recommended_subtype_id == "last_mile_urban"
    assert hybrid.suggested_sustainability_enabled is True
    assert hybrid.suggested_answers["fleet_and_automation_mw"] == 8.0

    with httpx.Client(transport=httpx.MockTransport(lambda _req: httpx.Response(503))) as broken_http:
        fallback = parse_requirements(
            "Nave de reparto capilar urbano con furgonetas eléctricas",
            REGISTRY,
            api_key="test-key",
            http_client=broken_http,
        )
    assert fallback.engine == "deterministic_nlu"


def test_advisor_exclusive_focus_uses_current_catalog() -> None:
    from app.application.advisor import parse_requirements

    exclusive = parse_requirements(
        "Centro de datos de 0.8 GW. Lo único relevante es el terreno llano y la cercanía al puerto, "
        "ignora completamente la red eléctrica.",
        REGISTRY,
        api_key="",
    )
    assert exclusive.recommended_profile_id == "custom"
    assert {metric for metric, weight in exclusive.suggested_weights.items() if weight > 0} == {
        "flat_land_share_pct", "port_distance_km",
    }
    assert set(exclusive.suggested_weights) <= REGISTRY.metrics.keys()
    assert all(c.metric_id != "substation_distance_km" for c in exclusive.suggested_constraints)
    assert any("Red eléctrica excluida" in item for item in exclusive.exclusions_applied)


def test_explicit_constraints_can_replace_questionnaire_constraints() -> None:
    client = TestClient(create_app(data_mode="fixture"))
    payload = {
        "profile_id": "theme_park", "subtype_id": "amusement_park",
        "answers": {"max_airport_transfer": "under_60_km"},
        "territory": {"countries": ["ES"], "level": 3}, "constraints": [],
    }
    for use_questionnaire, expected in ((True, {"airport_distance_km"}), (False, set())):
        response = client.post("/api/v1/analyses", json={**payload, "use_questionnaire_constraints": use_questionnaire})
        assert response.status_code == 200, response.text
        result = response.json()
        detail = client.get(
            f"/api/v1/analyses/{result['analysis_id']}/regions/{result['results'][0]['region_id']}"
        ).json()
        assert {constraint["metric_id"] for constraint in detail["constraints"]} == expected


def test_hybrid_advisor_preserves_gemini_when_switching_to_current_custom_catalog() -> None:
    import json

    import httpx

    from app.application.advisor import parse_requirements

    def gemini(request: httpx.Request) -> httpx.Response:
        prompt = json.loads(request.content)["systemInstruction"]["parts"][0]["text"]
        catalog = json.loads(prompt.split("CATÁLOGO: ", 1)[1])
        assert {metric["id"] for metric in catalog["metrics"]} == REGISTRY.metrics.keys()
        center = next(profile for profile in catalog["profiles"] if profile["profile_id"] == "data_center")
        subtype = next(item for item in center["subtypes"] if item["id"] == "hyperscale_ai")
        assert "flat_land_share_pct" in subtype["criteria_metrics"]
        assert subtype["allowed_constraints"]
        proposal = {
            "profile_id": "data_center",
            "subtype_id": "hyperscale_ai",
            "confidence": "high",
            "weight_overrides": {"substation_distance_km": 95, "population_total": 100},
            "constraints": [{"metric_id": "substation_distance_km", "operator": "lte", "value": 4}],
            "detected_needs": None,
            "unmeasurable_notices": ["La conexión ferroviaria requiere verificación."],
        }
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(proposal)}]}}]})

    with httpx.Client(transport=httpx.MockTransport(gemini)) as client:
        result = parse_requirements(
            "Centro de datos. Solo importa el terreno llano y la cercanía al puerto. Ignora la red eléctrica.",
            REGISTRY, api_key="test-key", model="test-model", http_client=client,
        )
    assert result.engine == "gemini_hybrid"
    assert result.recommended_profile_id == "custom"
    assert result.recommended_subtype_id is None
    assert {key: weight for key, weight in result.suggested_weights.items() if weight} == {
        "flat_land_share_pct": 50, "port_distance_km": 50,
    }
    assert not result.suggested_constraints
    assert "La conexión ferroviaria requiere verificación." in result.unmeasurable_notices


def test_advisor_reads_gemini_configuration_from_primary_worktree(tmp_path: Path, monkeypatch) -> None:
    from app.application import advisor

    primary = tmp_path / "primary"
    linked = tmp_path / "linked"
    git_dir = primary / ".git" / "worktrees" / "linked"
    git_dir.mkdir(parents=True)
    linked.mkdir()
    (linked / ".git").write_text("gitdir: ../primary/.git/worktrees/linked\n")
    (git_dir / "commondir").write_text("../..\n")
    (primary / ".env").write_text("GEMINI_API_KEY=shared-test-key\nGEMINI_MODEL=shared-test-model\n")
    (linked / ".env").write_text("GEMINI_MODEL=local-test-model\n")
    monkeypatch.setattr(advisor, "PROJECT_DIR", linked)
    for key in ("PYTEST_CURRENT_TEST", "GEMINI_API_KEY", "GEMINI_MODEL"):
        monkeypatch.delenv(key, raising=False)
    assert advisor._resolve_gemini_credentials() == ("shared-test-key", "local-test-model")
    monkeypatch.setenv("GEMINI_API_KEY", "process-test-key")
    assert advisor._resolve_gemini_credentials() == ("process-test-key", "local-test-model")
