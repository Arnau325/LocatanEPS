"""Reproducible NUTS 2 evaluation. Configuration, observations and dates are inputs."""

from collections.abc import Mapping, Sequence
from datetime import date
from math import isfinite
from numbers import Real

import numpy as np
from numpy.typing import NDArray

from app.domain.models import (
    MIN_PARTIAL_SPATIAL_COVERAGE,
    ConstraintDefinition,
    ConstraintInput,
    ConstraintResult,
    ConstraintStatus,
    CriterionPillar,
    MetricDefinition,
    MetricResult,
    MetricStatus,
    Observation,
    ObservationEvidence,
    Profile,
    Region,
    RegionDetail,
    ResultStatus,
)
from app.explanation.deterministic import explain_region

ALGORITHM_VERSION = "1.3.0"
RANKING_METHOD = "lower_bound_within_status_group"
DEFAULT_MIN_COVERAGE = 0.45
COVERAGE_EPSILON = 1e-10
CONSTRAINT_ORDER = {"compatible": 0, "unverified": 1, "incompatible": 2}


def utility(value: float, definition: MetricDefinition) -> float:
    width = definition.utility_max - definition.utility_min
    scaled = min(1.0, max(0.0, (value - definition.utility_min) / width))
    return scaled if definition.direction == "maximize" else 1.0 - scaled


def _dataset_date(vintage: str) -> date | None:
    if len(vintage) == 4:
        vintage = f"{vintage}-01-01"
    try:
        return date.fromisoformat(vintage)
    except ValueError:
        return None


def _observation_status(
    observation: Observation | None,
    metric: MetricDefinition,
    as_of: date | None,
) -> MetricStatus:
    if observation is None:
        return "absent"
    if observation.status != "ok":
        return observation.status
    if observation.value is None:
        return "absent"
    if observation.metric_id != metric.id or observation.unit != metric.unit:
        return "invalid"
    if not metric.valid_min <= observation.value <= metric.valid_max:
        return "invalid"
    if metric.min_spatial_coverage is not None and (
        observation.spatial_coverage is None
        or observation.spatial_coverage < (
            MIN_PARTIAL_SPATIAL_COVERAGE if "partial_spatial_evidence" in observation.quality_flags
            else metric.min_spatial_coverage
        )
    ):
        return "insufficient_coverage"
    if as_of and observation.dataset_vintage:
        vintage = _dataset_date(observation.dataset_vintage)
        if vintage is None or vintage > as_of:
            return "invalid"
        if as_of.year - vintage.year > metric.max_age_years:
            return "stale"
    return "ok"


def observation_is_valid(
    observation: Observation | None,
    metric: MetricDefinition,
    as_of: date | None = None,
) -> bool:
    return _observation_status(observation, metric, as_of) == "ok"


def normalize_weights(
    profile: Profile,
    weights: Mapping[str, float] | None = None,
) -> NDArray[np.float64]:
    defaults = {criterion.metric_id: criterion.weight for criterion in profile.criteria}
    supplied = defaults if weights is None else weights
    if supplied.keys() != defaults.keys():
        raise ValueError("Los pesos enviados deben corresponder a todos los criterios del perfil.")
    values = [supplied[metric_id] for metric_id in defaults]
    if any(
        not isinstance(value, Real) or isinstance(value, bool) or not isfinite(value) or value < 0
        for value in values
    ):
        raise ValueError("Los pesos deben ser números finitos no negativos.")
    data = np.asarray(values, dtype=np.float64)
    if (highest := float(data.max())) == 0:
        raise ValueError("Al menos un criterio debe tener peso positivo.")
    # Scale before summing so individually finite weights cannot overflow the total.
    scaled = data / highest
    return scaled / scaled.sum()


def _validate_constraints(
    constraints: Sequence[ConstraintInput],
    profile: Profile,
    metrics: Mapping[str, MetricDefinition],
) -> list[tuple[ConstraintInput, ConstraintDefinition, MetricDefinition]]:
    allowed = {constraint.metric_id: constraint for constraint in profile.allowed_constraints}
    seen: set[tuple[str, str]] = set()
    checks = []
    for request in constraints:
        definition = allowed.get(request.metric_id)
        if definition is None or request.operator not in definition.operators:
            raise ValueError(f"Requisito u operador no permitido: {request.metric_id}")
        metric = metrics[request.metric_id]
        if request.unit != metric.unit or not metric.valid_min <= request.value <= metric.valid_max:
            raise ValueError(f"Unidad o valor fuera de rango para {metric.label}.")
        key = (request.metric_id, request.operator)
        if key in seen:
            raise ValueError(f"Requisito duplicado para {metric.label}.")
        seen.add(key)
        checks.append((request, definition, metric))
    return checks


def _check_constraint(
    request: ConstraintInput,
    definition: ConstraintDefinition,
    metric: MetricDefinition,
    observation: Observation | None,
    as_of: date | None,
) -> ConstraintResult:
    observed_value = None
    evidence = None
    status = "unverified"
    if definition.scope == "site":
        explanation = f"{metric.label} requiere evidencia del emplazamiento."
    else:
        observation_status = _observation_status(observation, metric, as_of)
        evidence = _evidence(metric, observation, observation_status)
        observed_value = evidence.raw_value
        if observation_status == "ok" and observation and "road_proximity_proxy" in observation.quality_flags:
            explanation = "La distancia a la carretera no permite verificar la distancia a un acceso o enlace."
        elif observation_status == "ok" and observation and "partial_spatial_evidence" in observation.quality_flags:
            explanation = "La cobertura espacial parcial deja este requisito sin verificar."
        elif observation_status == "ok" and observation and "mixed_elevation_models" in observation.quality_flags:
            explanation = "Los modelos de elevación tienen resoluciones distintas. El requisito queda sin verificar."
        elif observation_status == "ok" and observation and "undated_static_source" in observation.quality_flags:
            explanation = "La fuente carece de fecha de origen y deja este requisito sin verificar."
        elif observed_value is None:
            explanation = f"Faltan datos regionales válidos para verificar {metric.label.lower()}."
        else:
            meets_minimum = request.operator == "gte" and observed_value >= request.value
            meets_maximum = request.operator == "lte" and observed_value <= request.value
            passes = meets_minimum or meets_maximum
            status = "pass" if passes else "fail"
            comparator = "≥" if request.operator == "gte" else "≤"
            condition = f"{comparator} {request.value:g} {request.unit}"
            outcome = "cumple" if passes else "incumple"
            explanation = (
                f"{metric.label} ({observed_value:g} {request.unit}) {outcome} el requisito ({condition})."
            )
    return ConstraintResult(
        **request.model_dump(),
        label=metric.label,
        status=status,
        observed_value=observed_value,
        explanation=explanation,
        evidence=evidence,
    )


def _constraint_status(constraints: Sequence[ConstraintResult]) -> ConstraintStatus:
    states = {constraint.status for constraint in constraints}
    if "fail" in states:
        return "incompatible"
    if "unverified" in states:
        return "unverified"
    return "compatible"


def _evidence(
    metric: MetricDefinition,
    observation: Observation | None,
    status: MetricStatus,
) -> ObservationEvidence:
    return ObservationEvidence(
        metric_id=metric.id,
        label=metric.label,
        raw_value=observation.value if observation and status == "ok" else None,
        unit=metric.unit,
        status=status,
        provider=observation.provider if observation else None,
        source=observation.source if observation else None,
        source_url=observation.source_url if observation else None,
        licence=observation.licence if observation else None,
        attribution=observation.attribution if observation else None,
        dataset_vintage=observation.dataset_vintage if observation else None,
        fetched_at=observation.fetched_at if observation else None,
        spatial_coverage=observation.spatial_coverage if observation else None,
        quality_flags=observation.quality_flags if observation else [],
        proxy=metric.proxy,
    )


def _detail(
    metric: MetricDefinition,
    observation: Observation | None,
    status: MetricStatus,
    pillar: CriterionPillar,
    normalized: float | None,
    weight: float,
    contribution: float | None,
) -> MetricResult:
    return MetricResult(
        **_evidence(metric, observation, status).model_dump(),
        pillar=pillar,
        utility=normalized,
        weight=weight,
        contribution_points=contribution,
    )


def evaluate(
    regions: Sequence[Region],
    observations: Sequence[Observation],
    profile: Profile,
    metrics: Mapping[str, MetricDefinition],
    weights: Mapping[str, float] | None = None,
    constraints: Sequence[ConstraintInput] = (),
    min_data_coverage: float = DEFAULT_MIN_COVERAGE,
    as_of: date | None = None,
    free_locatan: bool = False,
) -> list[RegionDetail]:
    if not isfinite(min_data_coverage) or not 0 < min_data_coverage <= 1:
        raise ValueError("El umbral de cobertura debe estar entre 0 y 1.")
    normalized_weights = normalize_weights(profile, weights)
    requested_checks = _validate_constraints(constraints, profile, metrics)

    indexed = {(item.region_id, item.metric_id): item for item in observations}
    if len(indexed) != len(observations):
        raise ValueError("Hay observaciones duplicadas para la misma región e indicador.")
    definitions = [metrics[criterion.metric_id] for criterion in profile.criteria]
    pillars: list[CriterionPillar] = [criterion.pillar for criterion in profile.criteria]
    op_mask = np.array([pillar == "operational" for pillar in pillars], dtype=bool)
    sust_mask = ~op_mask
    shape = (len(regions), len(definitions))
    utilities = np.full(shape, np.nan)
    confidence = np.zeros(shape)
    statuses = []
    eligible = np.ones(shape, dtype=bool)
    for row, region in enumerate(regions):
        row_statuses = []
        for column, metric in enumerate(definitions):
            observation = indexed.get((region.id, metric.id))
            status = _observation_status(observation, metric, as_of)
            row_statuses.append(status)
            if free_locatan and observation is not None and (
                status in {"unmapped", "licence_restricted"}
                or status == "out_of_coverage" and {
                    "outside_provider_coverage", "outside_sample_coverage",
                }.intersection(observation.quality_flags)
            ):
                eligible[row, column] = False
            if status == "ok" and observation is not None and observation.value is not None:
                utilities[row, column] = utility(observation.value, metric)
                confidence[row, column] = 1.0
                if "partial_spatial_evidence" in observation.quality_flags and metric.min_spatial_coverage:
                    confidence[row, column] = min(
                        1.0, (observation.spatial_coverage or 0.0) / metric.min_spatial_coverage,
                    )
                if "undated_static_source" in observation.quality_flags:
                    confidence[row, column] *= 0.85
                if "mixed_elevation_models" in observation.quality_flags:
                    confidence[row, column] *= 0.90
        statuses.append(row_statuses)

    known = np.isfinite(utilities)
    # Reassign weight only for confirmed structural gaps. A lookup in progress or
    # a transient failure remains part of the evidence expected for the region.
    applicable_weights = eligible * normalized_weights
    available_weights = applicable_weights.sum(axis=1)
    effective_weights = np.divide(
        applicable_weights, available_weights[:, None], out=np.zeros_like(applicable_weights),
        where=available_weights[:, None] > 0,
    )
    contributions = np.where(known, utilities, 0) * confidence * effective_weights
    coverages = np.clip((confidence * effective_weights).sum(axis=1), 0, 1)
    minima = np.clip(100 * contributions.sum(axis=1), 0, 100)
    maxima = np.clip(minima + 100 * (1 - coverages), 0, 100)
    provisional = np.divide(
        minima,
        coverages,
        out=np.zeros(len(regions)),
        where=coverages > 0,
    ).clip(0, 100)

    ranked = []
    for row, region in enumerate(regions):
        coverage = float(coverages[row])
        publish_threshold = min_data_coverage
        publish = coverage > 0 and coverage + COVERAGE_EPSILON >= publish_threshold
        # Missing criteria contribute no points. This is the conservative lower
        # bound already used for ranking, so low evidence reduces the displayed
        # score instead of presenting the observed-only mean as equally certain.
        score = float(minima[row]) if publish else None
        op_weight_total = float(effective_weights[row, op_mask].sum()) if op_mask.any() else 0.0
        sust_weight_total = float(effective_weights[row, sust_mask].sum()) if sust_mask.any() else 0.0
        operational_score: float | None = None
        sustainability_score: float | None = None
        if publish and op_weight_total > COVERAGE_EPSILON:
            op_cov = float((confidence[row, op_mask] * effective_weights[row, op_mask]).sum() / op_weight_total)
            if op_cov > 0 and op_cov + COVERAGE_EPSILON >= publish_threshold:
                operational_score = float(np.clip(100.0 * contributions[row, op_mask].sum() / op_weight_total, 0.0, 100.0))
        if publish and sust_weight_total > COVERAGE_EPSILON:
            sust_cov = float((confidence[row, sust_mask] * effective_weights[row, sust_mask]).sum() / sust_weight_total)
            if sust_cov > 0 and sust_cov + COVERAGE_EPSILON >= publish_threshold:
                sustainability_score = float(
                    np.clip(100.0 * contributions[row, sust_mask].sum() / sust_weight_total, 0.0, 100.0)
                )
        status: ResultStatus = "insufficient_data"
        if publish:
            has_missing_weight = bool(np.any((confidence[row] < 1) & (effective_weights[row] > 0)))
            status = "provisional" if has_missing_weight else "complete"
        checks = [
            _check_constraint(request, definition, metric, indexed.get((region.id, metric.id)), as_of)
            for request, definition, metric in requested_checks
        ]
        constraints_status = _constraint_status(checks)
        details = [
            _detail(
                metric,
                indexed.get((region.id, metric.id)),
                statuses[row][column],
                pillars[column],
                float(utilities[row, column]) if known[row, column] else None,
                float(effective_weights[row, column]),
                float(100 * contributions[row, column]) if known[row, column] else None,
            )
            for column, metric in enumerate(definitions)
        ]
        explanations = explain_region(details, checks, coverage, publish_threshold)
        warnings = [check.explanation for check in checks if check.status != "pass"]
        if np.any((confidence[row] > 0) & (confidence[row] < 1) & (effective_weights[row] > 0)):
            warnings.append("La evidencia parcial o la menor confianza en las fuentes reducen los puntos.")
        if available_weights[row] < 1 - COVERAGE_EPSILON:
            warnings.append(
                "Los criterios con falta de cobertura confirmada o acceso restringido se excluyen de la puntuación "
                "y la cobertura de esta región."
            )
        diagnostic_codes = {
            "absent", "out_of_coverage", "failed", "stale", "insufficient_coverage",
            "invalid", "invalid_response", "invalid_value", "invalid_vintage", "future_dated", "missing_source",
            "missing_source_url", "missing_fetched_at", "missing_vintage", "fetch_error",
            "fetch_error_network", "fetch_error_timeout", "fetch_error_not_sent", "fetch_error_missing_result",
            "fetch_error_point", "fetch_error_invalid_response",
            "cache_pending",
            "free_tier_unavailable", "outside_provider_coverage", "outside_sample_coverage", "mixed_sources_or_periods",
        }
        diagnostics = [
            detail for column, detail in enumerate(details)
            if detail.utility is None and (not free_locatan or normalized_weights[column] > 0)
        ]
        coverage_diagnostics = sorted({
            f"{detail.metric_id}:{detail.status}:{flag}"
            for detail in diagnostics
            for flag in detail.quality_flags
            if flag in diagnostic_codes or flag.startswith("fetch_error_http_")
        })
        coverage_diagnostics.extend(
            f"{detail.metric_id}:{detail.status}:{detail.status}"
            for detail in diagnostics if not any(
                item.startswith(f"{detail.metric_id}:") for item in coverage_diagnostics
            )
        )
        coverage_diagnostics = sorted(set(coverage_diagnostics))
        if status == "insufficient_data":
            warnings.insert(0, "Cobertura ponderada insuficiente para publicar una puntuación.")
        result = RegionDetail(
            region_id=region.id,
            name=region.name,
            country_code=region.country_code,
            rank=0,
            score=score,
            operational_score=operational_score,
            sustainability_score=sustainability_score,
            sustainability_weight=sust_weight_total if available_weights[row] > 0 else 0.0,
            score_min=float(minima[row]),
            score_max=float(maxima[row]),
            data_coverage=coverage,
            constraint_status=constraints_status,
            status=status,
            missing_metrics=[
                detail.metric_id for column, detail in enumerate(details)
                if detail.utility is None and (not free_locatan or effective_weights[row, column] > 0)
            ],
            warnings=warnings,
            coverage_diagnostics=coverage_diagnostics,
            metrics=details,
            constraints=checks,
            explanations=explanations,
        )
        ordering = (
            CONSTRAINT_ORDER[constraints_status],
            not publish,
            -result.score_min,
            -float(provisional[row]),
            region.id,
        )
        ranked.append((ordering, result))

    return [
        result.model_copy(update={"rank": rank})
        for rank, (_, result) in enumerate(sorted(ranked, key=lambda item: item[0]), start=1)
    ]
