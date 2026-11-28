"""Validate declarative metrics and profiles when creating the registry."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import Field

from app.domain.models import (
    ConstraintView,
    CriterionView,
    MetricDefinition,
    Model,
    NonEmpty,
    PolicyRule,
    PolicyRuleView,
    Profile,
    ProfileView,
)


class MetricConfig(Model):
    version: NonEmpty
    metrics: list[MetricDefinition] = Field(min_length=1)


class EnvironmentalPolicyConfig(Model):
    version: NonEmpty
    rules: list[PolicyRule] = Field(default_factory=list)


@dataclass(frozen=True)
class Registry:
    version: str
    metrics: dict[str, MetricDefinition]
    profiles: dict[str, Profile]
    policy_version: str = "1.0.0"
    mandatory_policy: tuple[PolicyRule, ...] = ()


def load_registry(config_dir: Path) -> Registry:
    metrics_file = config_dir / "metrics.yaml"
    config = MetricConfig.model_validate(yaml.safe_load(metrics_file.read_text(encoding="utf-8")))
    metrics = {metric.id: metric for metric in config.metrics}
    if len(metrics) != len(config.metrics):
        raise ValueError("El registro contiene métricas duplicadas.")

    policy_file = config_dir / "environmental_policy.yaml"
    policy_version = "1.0.0"
    mandatory_policy: list[PolicyRule] = []
    if policy_file.exists():
        policy_cfg = EnvironmentalPolicyConfig.model_validate(
            yaml.safe_load(policy_file.read_text(encoding="utf-8"))
        )
        policy_version = policy_cfg.version
        for rule in policy_cfg.rules:
            metric = metrics.get(rule.metric_id)
            if metric is None or metric.scope == "site" or rule.unit != metric.unit:
                raise ValueError(f"Regla de política ambiental inválida: {rule.id}")
            if not metric.valid_min <= rule.value <= metric.valid_max:
                raise ValueError(f"Valor fuera de rango en política ambiental: {rule.id}")
            mandatory_policy.append(rule)

    profiles: dict[str, Profile] = {}
    for path in sorted((config_dir / "profiles").glob("*.yaml")):
        profile = Profile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        if profile.id in profiles:
            raise ValueError(f"Perfil duplicado: {profile.id}")
        for criterion in profile.criteria:
            metric = metrics.get(criterion.metric_id)
            if metric is None or metric.scope == "site":
                raise ValueError(f"Criterio regional inválido en {profile.id}: {criterion.metric_id}")
        for constraint in profile.allowed_constraints:
            metric = metrics.get(constraint.metric_id)
            if metric is None or (metric.scope == "site" and constraint.scope != "site"):
                raise ValueError(f"Requisito inválido en {profile.id}: {constraint.metric_id}")
        profiles[profile.id] = profile

    if not profiles:
        raise ValueError("El registro no contiene perfiles.")
    return Registry(
        version=config.version,
        metrics=metrics,
        profiles=profiles,
        policy_version=policy_version,
        mandatory_policy=tuple(mandatory_policy),
    )


def profile_view(
    profile: Profile,
    metrics: Mapping[str, MetricDefinition],
    mandatory_policy: Sequence[PolicyRule] = (),
) -> ProfileView:
    criteria = []
    for criterion in profile.criteria:
        metric = metrics[criterion.metric_id]
        criteria.append(
            CriterionView(
                metric_id=metric.id,
                weight=criterion.weight,
                label=metric.label,
                description=metric.description,
                unit=metric.unit,
                proxy=metric.proxy,
            )
        )

    constraints = []
    for constraint in profile.allowed_constraints:
        metric = metrics[constraint.metric_id]
        constraints.append(
            ConstraintView(
                metric_id=metric.id,
                label=metric.label,
                unit=metric.unit,
                operators=constraint.operators,
                scope=constraint.scope,
                valid_min=metric.valid_min,
                valid_max=metric.valid_max,
            )
        )

    policy_views = [
        PolicyRuleView(
            id=rule.id,
            metric_id=rule.metric_id,
            label=metrics[rule.metric_id].label,
            operator=rule.operator,
            value=rule.value,
            unit=rule.unit,
            category=rule.category,
            description=rule.description,
        )
        for rule in mandatory_policy
        if rule.metric_id in metrics
    ]

    return ProfileView(
        **profile.model_dump(exclude={"criteria", "allowed_constraints"}),
        criteria=criteria,
        allowed_constraints=constraints,
        mandatory_policy=policy_views,
    )
