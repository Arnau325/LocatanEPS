from datetime import date
from pathlib import Path

import pytest

from app.domain.models import ConstraintInput, Observation, Profile, Region
from app.domain.profiles import load_registry, profile_view
from app.domain.scoring import evaluate, normalize_weights, utility

CONFIG = Path(__file__).resolve().parents[2] / "config"
REGISTRY = load_registry(CONFIG)
METRICS = REGISTRY.metrics
PROFILE = REGISTRY.profiles["data_center"]
CATALONIA = Region(id="ES51", name="Cataluña", country_code="ES")
MADRID = Region(id="ES30", name="Comunidad de Madrid", country_code="ES")
BASE_WEIGHTS = {criterion.metric_id: criterion.weight for criterion in PROFILE.criteria}


def observation(metric_id, value, *, region=CATALONIA, **changes):
    defaults = {
        "region_id": region.id,
        "metric_id": metric_id,
        "value": value,
        "unit": METRICS[metric_id].unit,
        "status": "ok",
        "provider": "fixture",
        "source": "synthetic_fixture",
        "spatial_coverage": 1.0,
        "quality_flags": ["synthetic"],
        "method_version": "1.0.0",
    }
    return Observation.model_validate(defaults | changes)


def constraint(metric_id, operator, value):
    return ConstraintInput(
        metric_id=metric_id,
        operator=operator,
        value=value,
        unit=METRICS[metric_id].unit,
    )


def analyze(observations, regions=(CATALONIA,), **kwargs):
    return evaluate(regions, observations, PROFILE, METRICS, **kwargs)


@pytest.mark.parametrize("bad_weight", [-1, float("nan"), float("inf"), True, "10"])
def test_rejects_invalid_weights(bad_weight):
    with pytest.raises(ValueError, match="finitos no negativos"):
        analyze([], weights=BASE_WEIGHTS | {"flat_land_share_pct": bad_weight})


def test_rejects_partial_and_all_zero_weights():
    with pytest.raises(ValueError, match="todos los criterios"):
        analyze([], weights={"flat_land_share_pct": 50})
    with pytest.raises(ValueError, match="peso positivo"):
        analyze([], weights=dict.fromkeys(BASE_WEIGHTS, 0))


def test_normalizes_large_weights_without_overflow():
    weights = normalize_weights(PROFILE, dict.fromkeys(BASE_WEIGHTS, 1e308))
    assert weights.sum() == pytest.approx(1)
    assert weights.tolist() == pytest.approx([1 / len(BASE_WEIGHTS)] * len(BASE_WEIGHTS))


def test_linear_utility_saturates_and_respects_direction():
    airport = METRICS["airport_distance_km"]
    assert [utility(value, airport) for value in (0, 20, 70, 120, 250)] == [1, 1, 0.5, 0, 0]
    education = METRICS["tertiary_education_pct"]
    assert [utility(value, education) for value in (0, 15, 35, 55, 100)] == [0, 0, 0.5, 1, 1]


def test_coverage_exactly_at_threshold_and_interval_from_missing_criterion():
    weights = dict.fromkeys(BASE_WEIGHTS, 0) | {
        "broadband_coverage_pct": 50,
        "tertiary_education_pct": 30,
        "flat_land_share_pct": 20,
    }
    result = analyze(
        [observation("broadband_coverage_pct", 90), observation("tertiary_education_pct", 51)],
        weights=weights,
    )[0]
    assert result.score == pytest.approx(67)
    assert result.data_coverage == pytest.approx(0.8)
    assert result.status == "provisional"
    assert result.score_min == pytest.approx(67)
    assert result.score_max == pytest.approx(87)
    by_metric = {item.metric_id: item for item in result.metrics}
    assert by_metric["flat_land_share_pct"].raw_value is None
    assert by_metric["flat_land_share_pct"].contribution_points is None
    assert by_metric["broadband_coverage_pct"].provider == "fixture"
    assert sum(item.contribution_points or 0 for item in result.metrics) == pytest.approx(67)


def test_zero_weight_for_missing_criteria_preserves_complete_score():
    weights = dict.fromkeys(BASE_WEIGHTS, 0) | {"broadband_coverage_pct": 3}
    result = analyze([observation("broadband_coverage_pct", 75)], weights=weights)[0]
    assert result.status == "complete"
    assert result.score == result.score_min == result.score_max == 50
    assert result.data_coverage == 1
    assert "flat_land_share_pct" in result.missing_metrics


def test_no_data_and_below_threshold_never_publish_scores():
    missing = analyze([])[0]
    assert (missing.score, missing.score_min, missing.score_max) == (None, 0, 100)
    result = analyze([observation("broadband_coverage_pct", 100)])[0]
    assert result.score is None
    assert result.status == "insufficient_data"
    assert result.data_coverage == pytest.approx(0.25)
    assert "NaN" not in result.model_dump_json()


@pytest.mark.parametrize(
    ("metric_id", "value", "metadata", "expected"),
    [
        ("broadband_coverage_pct", 102, {}, "invalid"),
        ("broadband_coverage_pct", 50, {"unit": "km"}, "invalid"),
        ("broadband_coverage_pct", 50, {"dataset_vintage": "2010"}, "stale"),
        ("broadband_coverage_pct", 50, {"dataset_vintage": "2026-incorrect"}, "invalid"),
        ("broadband_coverage_pct", 50, {"dataset_vintage": "2030"}, "invalid"),
        ("broadband_coverage_pct", 50, {"dataset_vintage": "2026-12-01"}, "invalid"),
        ("substation_distance_km", 50, {"spatial_coverage": 0.6}, "insufficient_coverage"),
        ("substation_distance_km", 50, {"spatial_coverage": None}, "insufficient_coverage"),
        ("broadband_coverage_pct", None, {"status": "out_of_coverage"}, "out_of_coverage"),
    ],
)
def test_unknown_or_invalid_observations_do_not_contribute(metric_id, value, metadata, expected):
    result = analyze(
        [observation(metric_id, value, **metadata)],
        as_of=date(2026, 1, 1),
    )[0]
    metric = next(item for item in result.metrics if item.metric_id == metric_id)
    assert (metric.status, metric.raw_value, metric.utility, metric.provider) == (
        expected,
        None,
        None,
        "fixture",
    )
    assert result.data_coverage == 0


def test_verified_zero_contributes_as_a_value():
    weights = dict.fromkeys(BASE_WEIGHTS, 0) | {"flood_exposure_pct": 1}
    result = analyze([observation("flood_exposure_pct", 0)], weights=weights)[0]
    assert result.score == 100
    assert result.metrics[-1].raw_value == 0


def test_requirement_is_compatible_only_with_valid_regional_evidence():
    limits = [constraint("flood_exposure_pct", "lte", 5)]
    compatible = analyze([observation("flood_exposure_pct", 5)], constraints=limits)[0]
    assert compatible.constraint_status == "compatible"
    assert compatible.constraints[0].status == "pass"
    assert compatible.constraints[0].evidence.provider == "fixture"
    unknown = analyze([], constraints=limits)[0]
    assert unknown.constraint_status == "unverified"
    assert unknown.constraints[0].observed_value is None
    assert unknown.constraints[0].evidence.status == "absent"


def test_site_requirement_never_passes_and_verified_failure_takes_precedence():
    capacity = constraint("grid_demand_capacity_mw", "gte", 20)
    observations = [
        observation("flood_exposure_pct", 18),
        observation("grid_demand_capacity_mw", 50),
    ]
    must_verify = analyze(observations, constraints=[capacity])[0]
    assert must_verify.constraint_status == "unverified"
    assert must_verify.constraints[0].observed_value is None
    assert must_verify.constraints[0].evidence is None
    failed = analyze(
        observations,
        constraints=[capacity, constraint("flood_exposure_pct", "lte", 9)],
    )[0]
    assert failed.constraint_status == "incompatible"
    assert failed.constraints[1].observed_value == 18


def test_validates_operators_units_bounds_and_duplicate_requirements():
    valid = constraint("flood_exposure_pct", "lte", 10)
    for invalid in (
        valid.model_copy(update={"unit": "km"}),
        valid.model_copy(update={"value": 1000}),
        valid.model_copy(update={"operator": "gte"}),
    ):
        with pytest.raises(ValueError):
            analyze([], constraints=[invalid])
    with pytest.raises(ValueError, match="duplicado"):
        analyze([], constraints=[valid, valid])


def test_ranking_groups_then_lower_bound_then_region_code():
    weights = dict.fromkeys(BASE_WEIGHTS, 0) | {
        "broadband_coverage_pct": 8,
        "tertiary_education_pct": 2,
    }
    observations = [
        observation("broadband_coverage_pct", 100),
        observation("broadband_coverage_pct", 92.5, region=MADRID),
        observation("tertiary_education_pct", 49, region=MADRID),
    ]
    ranked = analyze(observations, regions=(CATALONIA, MADRID), weights=weights)
    assert [region.region_id for region in ranked] == [MADRID.id, CATALONIA.id]
    assert ranked[0].score < ranked[1].score
    assert ranked[0].score_min > ranked[1].score_min

    tied = analyze([], regions=(CATALONIA, MADRID))
    assert [(region.region_id, region.rank) for region in tied] == [(MADRID.id, 1), (CATALONIA.id, 2)]

    hazard_observations = observations + [
        observation("flood_exposure_pct", 50, region=MADRID),
        observation("flood_exposure_pct", 5),
    ]
    ranked = analyze(
        hazard_observations,
        regions=(MADRID, CATALONIA),
        weights=weights,
        constraints=[constraint("flood_exposure_pct", "lte", 10)],
    )
    assert [region.constraint_status for region in ranked] == ["compatible", "incompatible"]


def test_reproducibility_and_subset_invariance():
    observations = [
        observation("broadband_coverage_pct", 85),
        observation("broadband_coverage_pct", 95, region=MADRID),
    ]
    weights = dict.fromkeys(BASE_WEIGHTS, 0) | {"broadband_coverage_pct": 3}
    all_regions = analyze(observations, regions=(CATALONIA, MADRID), weights=weights)
    permuted = analyze(observations[::-1], regions=(MADRID, CATALONIA), weights=weights)
    assert all_regions == permuted
    one_region = analyze(
        observations[:1],
        weights={key: value * 27 for key, value in weights.items()},
    )[0]
    assert all_regions[1].model_dump(exclude={"rank"}) == one_region.model_dump(exclude={"rank"})


def test_add_profile_via_config_without_scoring_changes(tmp_path):
    profile_dir = tmp_path / "profiles"
    profile_dir.mkdir()
    (tmp_path / "metrics.yaml").write_bytes((CONFIG / "metrics.yaml").read_bytes())
    custom = (CONFIG / "profiles" / "factory.yaml").read_text(encoding="utf-8")
    (profile_dir / "custom.yaml").write_text(
        custom.replace("id: factory", "id: custom", 1),
        encoding="utf-8",
    )
    config = load_registry(tmp_path)
    profile = config.profiles["custom"]
    assert isinstance(profile, Profile)
    assert profile_view(profile, config.metrics).criteria[0].unit == "km"
    assert evaluate([CATALONIA], [], profile, config.metrics)[0].status == "insufficient_data"


@pytest.mark.parametrize(
    ("status", "flags", "coverage", "score"),
    [
        ("out_of_coverage", ["outside_provider_coverage"], 1.0, 100.0),
        ("licence_restricted", [], 1.0, 100.0),
        ("failed", ["fetch_error_http_429"], 0.5, 50.0),
        ("failed", ["cache_pending"], 0.5, 50.0),
        ("absent", [], 0.5, 50.0),
    ],
)
def test_live_score_reweights_only_confirmed_unavailable_criteria(status, flags, coverage, score):
    weights = dict.fromkeys(BASE_WEIGHTS, 0) | {"flat_land_share_pct": 1, "substation_distance_km": 1}
    result = analyze(
        [
            observation("flat_land_share_pct", 75, provider="locatan", quality_flags=[]),
            observation("substation_distance_km", None, provider="locatan", status=status, quality_flags=flags),
        ],
        weights=weights,
        free_locatan=True,
    )[0]
    assert result.data_coverage == pytest.approx(coverage)
    assert result.score == pytest.approx(score)
    metrics = {metric.metric_id: metric for metric in result.metrics}
    assert metrics["substation_distance_km"].weight == pytest.approx(1 - coverage)
