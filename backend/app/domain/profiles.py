"""Validate declarative metrics and profiles, and resolve subtypes and questionnaires."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

import yaml
from pydantic import Field

from app.domain.models import (
    ConstraintDefinition,
    ConstraintInput,
    ConstraintView,
    Criterion,
    CriterionView,
    MetricDefinition,
    Model,
    NonEmpty,
    Profile,
    ProfileQuestion,
    ProfileView,
    SubtypeView,
)

AnswerValue = str | float | int


class MetricConfig(Model):
    version: NonEmpty
    metrics: list[MetricDefinition] = Field(min_length=1)


@dataclass(frozen=True)
class Registry:
    version: str
    metrics: dict[str, MetricDefinition]
    profiles: dict[str, Profile]


@dataclass(frozen=True)
class ResolvedProfileConfig:
    profile: Profile
    subtype_id: str | None
    sustainability_enabled: bool
    weights: dict[str, float]
    derived_constraints: list[ConstraintInput]
    extra_warnings: list[str]


def _validate_criteria_and_constraints(
    owner_label: str,
    criteria: Sequence[Criterion],
    allowed_constraints: Sequence[ConstraintDefinition],
    metrics: Mapping[str, MetricDefinition],
) -> None:
    for criterion in criteria:
        metric = metrics.get(criterion.metric_id)
        if metric is None or metric.scope == "site":
            raise ValueError(f"Criterio regional inválido en {owner_label}: {criterion.metric_id}")
    if not any(c.weight > 0 and c.pillar == "operational" for c in criteria):
        raise ValueError(f"{owner_label} debe tener al menos un criterio operativo con peso positivo.")
    for constraint in allowed_constraints:
        metric = metrics.get(constraint.metric_id)
        if metric is None or (metric.scope == "site" and constraint.scope != "site"):
            raise ValueError(f"Requisito inválido en {owner_label}: {constraint.metric_id}")


def _validate_questionnaire(profile: Profile, metrics: Mapping[str, MetricDefinition]) -> None:
    all_criteria_metrics = {c.metric_id for c in profile.criteria} | {
        c.metric_id for sub in profile.subtypes for c in sub.criteria
    }
    all_constraint_defs: dict[str, list[ConstraintDefinition]] = {}
    for cdef in [*profile.allowed_constraints, *(c for sub in profile.subtypes for c in sub.allowed_constraints)]:
        all_constraint_defs.setdefault(cdef.metric_id, []).append(cdef)

    for question in profile.questionnaire:
        if question.question_type == "select":
            for opt in question.options:
                for metric_id in opt.weight_deltas:
                    if metric_id not in metrics or metrics[metric_id].scope == "site":
                        raise ValueError(
                            f"Delta de peso inválido '{metric_id}' en pregunta '{question.id}' de {profile.id}."
                        )
                    if metric_id not in all_criteria_metrics:
                        raise ValueError(
                            f"La métrica '{metric_id}' en pregunta '{question.id}' no figura en criterios de {profile.id}."
                        )
                for c_in in opt.constraints:
                    metric = metrics.get(c_in.metric_id)
                    if metric is None or c_in.unit != metric.unit:
                        raise ValueError(
                            f"Restricción inválida '{c_in.metric_id}' en pregunta '{question.id}' de {profile.id}."
                        )
                    if not metric.valid_min <= c_in.value <= metric.valid_max:
                        raise ValueError(
                            f"Valor fuera de rango en restricción de pregunta '{question.id}' de {profile.id}."
                        )
                    if c_in.metric_id not in all_constraint_defs:
                        raise ValueError(
                            f"La métrica '{c_in.metric_id}' de pregunta '{question.id}' no está en allowed_constraints."
                        )
        else:
            target = question.target_constraint_metric
            assert target is not None and question.target_operator is not None
            metric = metrics.get(target)
            if metric is None:
                raise ValueError(f"Métrica objetivo inexistente '{target}' en pregunta '{question.id}'.")
            if question.unit is not None and question.unit != metric.unit:
                raise ValueError(f"Unidad incompatible en pregunta '{question.id}': {question.unit} != {metric.unit}.")
            if target not in all_constraint_defs:
                raise ValueError(
                    f"La métrica '{target}' de pregunta '{question.id}' debe declararse en allowed_constraints."
                )
            for rule in question.threshold_rules:
                for metric_id in rule.weight_deltas:
                    if metric_id not in all_criteria_metrics:
                        raise ValueError(
                            f"Delta de umbral '{metric_id}' en pregunta '{question.id}' no pertenece a criterios."
                        )


def load_registry(config_dir: Path) -> Registry:
    metrics_file = config_dir / "metrics.yaml"
    config = MetricConfig.model_validate(yaml.safe_load(metrics_file.read_text(encoding="utf-8")))
    metrics = {metric.id: metric for metric in config.metrics}
    if len(metrics) != len(config.metrics):
        raise ValueError("El registro contiene métricas duplicadas.")

    profiles: dict[str, Profile] = {}
    for path in sorted((config_dir / "profiles").glob("*.yaml")):
        profile = Profile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        if profile.id in profiles:
            raise ValueError(f"Perfil duplicado: {profile.id}")
        _validate_criteria_and_constraints(profile.id, profile.criteria, profile.allowed_constraints, metrics)
        for subtype in profile.subtypes:
            _validate_criteria_and_constraints(
                f"{profile.id}/{subtype.id}", subtype.criteria, subtype.allowed_constraints, metrics
            )
        _validate_questionnaire(profile, metrics)
        profiles[profile.id] = profile

    if not profiles:
        raise ValueError("El registro no contiene perfiles.")
    return Registry(version=config.version, metrics=metrics, profiles=profiles)


def resolve_profile(
    profile: Profile,
    metrics: Mapping[str, MetricDefinition],
    *,
    subtype_id: str | None = None,
    answers: Mapping[str, AnswerValue] | None = None,
    sustainability_enabled: bool = True,
) -> ResolvedProfileConfig:
    """Materializa determinísticamente subtipo y respuestas en un Profile estándar para scoring."""
    active_criteria = list(profile.criteria)
    active_constraints = list(profile.allowed_constraints)
    base_warnings = list(profile.warnings)

    if subtype_id is not None:
        subtype = next((item for item in profile.subtypes if item.id == subtype_id), None)
        if subtype is None:
            raise ValueError(f"El subtipo '{subtype_id}' no existe en el perfil '{profile.id}'.")
        active_criteria = list(subtype.criteria)
        active_constraints = list(subtype.allowed_constraints)
        if subtype.warnings:
            base_warnings = list(dict.fromkeys([*base_warnings, *subtype.warnings]))

    weights: dict[str, float] = {c.metric_id: float(c.weight) for c in active_criteria}
    allowed_by_metric: dict[str, ConstraintDefinition] = {c.metric_id: c for c in active_constraints}
    derived_by_key: dict[tuple[str, str], ConstraintInput] = {}
    extra_warnings: list[str] = []

    if answers:
        questions_by_id: dict[str, ProfileQuestion] = {q.id: q for q in profile.questionnaire}
        unknown_questions = set(answers) - set(questions_by_id)
        if unknown_questions:
            raise ValueError(f"Preguntas desconocidas para el perfil '{profile.id}': {sorted(unknown_questions)}")

        for q_id, raw_answer in answers.items():
            question = questions_by_id[q_id]
            if (
                subtype_id is not None
                and question.applies_to_subtypes
                and subtype_id not in question.applies_to_subtypes
            ):
                continue

            if question.question_type == "select":
                if not isinstance(raw_answer, str):
                    raise ValueError(f"La respuesta a '{q_id}' debe ser el identificador de una opción.")
                option = next((opt for opt in question.options if opt.id == raw_answer), None)
                if option is None:
                    raise ValueError(f"Opción '{raw_answer}' inválida para la pregunta '{q_id}'.")
                for m_id, delta in option.weight_deltas.items():
                    if m_id in weights:
                        weights[m_id] = max(0.0, weights[m_id] + float(delta))
                for c_in in option.constraints:
                    cdef = allowed_by_metric.get(c_in.metric_id)
                    if cdef and c_in.operator in cdef.operators:
                        derived_by_key[(c_in.metric_id, c_in.operator)] = c_in
                extra_warnings.extend(option.warnings)
            else:
                if isinstance(raw_answer, bool) or not isinstance(raw_answer, (int, float)) or not isfinite(raw_answer):
                    raise ValueError(f"La respuesta a '{q_id}' debe ser un número finito.")
                numeric_val = float(raw_answer)
                if numeric_val <= 0:
                    continue
                target_metric_id = question.target_constraint_metric
                target_op = question.target_operator
                assert target_metric_id is not None and target_op is not None
                metric = metrics[target_metric_id]
                if not metric.valid_min <= numeric_val <= metric.valid_max:
                    raise ValueError(
                        f"El valor de '{q_id}' debe estar entre {metric.valid_min:g} y {metric.valid_max:g} {metric.unit}."
                    )
                cdef = allowed_by_metric.get(target_metric_id)
                if cdef and target_op in cdef.operators:
                    derived_by_key[(target_metric_id, target_op)] = ConstraintInput(
                        metric_id=target_metric_id,
                        operator=target_op,
                        value=numeric_val,
                        unit=metric.unit,
                    )
                for rule in question.threshold_rules:
                    if numeric_val >= rule.min_value:
                        for m_id, delta in rule.weight_deltas.items():
                            if m_id in weights:
                                weights[m_id] = max(0.0, weights[m_id] + float(delta))
                        extra_warnings.extend(rule.warnings)

    if not sustainability_enabled:
        for criterion in active_criteria:
            if criterion.pillar == "sustainability":
                weights[criterion.metric_id] = 0.0

    if not any(value > 0 for value in weights.values()):
        raise ValueError("La configuración resultante debe conservar al menos un criterio con peso positivo.")

    resolved_criteria = [
        criterion.model_copy(update={"weight": weights[criterion.metric_id]}) for criterion in active_criteria
    ]
    merged_warnings = list(dict.fromkeys([*base_warnings, *extra_warnings]))
    effective_profile = profile.model_copy(
        update={
            "criteria": resolved_criteria,
            "allowed_constraints": active_constraints,
            "warnings": merged_warnings,
        }
    )
    return ResolvedProfileConfig(
        profile=effective_profile,
        subtype_id=subtype_id,
        sustainability_enabled=sustainability_enabled,
        weights=weights,
        derived_constraints=list(derived_by_key.values()),
        extra_warnings=list(dict.fromkeys(extra_warnings)),
    )


def _criterion_views(criteria: Sequence[Criterion], metrics: Mapping[str, MetricDefinition]) -> list[CriterionView]:
    views: list[CriterionView] = []
    for criterion in criteria:
        metric = metrics[criterion.metric_id]
        views.append(
            CriterionView(
                metric_id=metric.id,
                weight=criterion.weight,
                tier=criterion.tier,
                pillar=criterion.pillar,
                rationale=criterion.rationale,
                weight_justification=criterion.weight_justification,
                is_hypothesis=criterion.is_hypothesis,
                label=metric.label,
                description=metric.description,
                category=metric.category,
                unit=metric.unit,
                direction=metric.direction,
                valid_min=metric.valid_min,
                valid_max=metric.valid_max,
                utility_type=metric.utility_type,
                utility_min=metric.utility_min,
                utility_max=metric.utility_max,
                aggregation=metric.aggregation,
                availability=metric.availability,
                proxy=metric.proxy,
            )
        )
    return views


def _constraint_views(
    constraints: Sequence[ConstraintDefinition], metrics: Mapping[str, MetricDefinition]
) -> list[ConstraintView]:
    views: list[ConstraintView] = []
    for constraint in constraints:
        metric = metrics[constraint.metric_id]
        views.append(
            ConstraintView(
                metric_id=metric.id,
                label=metric.label,
                description=metric.description,
                unit=metric.unit,
                operators=constraint.operators,
                scope=constraint.scope,
                valid_min=metric.valid_min,
                valid_max=metric.valid_max,
                rationale=constraint.rationale,
                recommended_threshold=constraint.recommended_threshold,
            )
        )
    return views


def profile_view(profile: Profile, metrics: Mapping[str, MetricDefinition]) -> ProfileView:
    subtype_views = [
        SubtypeView(
            id=sub.id,
            name=sub.name,
            description=sub.description,
            business_objective=sub.business_objective,
            operational_needs=sub.operational_needs,
            essential_requirements=sub.essential_requirements,
            key_preferences=sub.key_preferences,
            criteria=_criterion_views(sub.criteria, metrics),
            allowed_constraints=_constraint_views(sub.allowed_constraints, metrics),
            warnings=sub.warnings,
        )
        for sub in profile.subtypes
    ]
    return ProfileView(
        **profile.model_dump(exclude={"criteria", "allowed_constraints", "subtypes"}),
        criteria=_criterion_views(profile.criteria, metrics),
        allowed_constraints=_constraint_views(profile.allowed_constraints, metrics),
        subtypes=subtype_views,
    )
