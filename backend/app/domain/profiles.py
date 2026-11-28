"""Validate declarative metrics and profiles when creating the registry."""

from collections.abc import Mapping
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
    Profile,
    ProfileView,
)


class MetricConfig(Model):
    version: NonEmpty
    metrics: list[MetricDefinition] = Field(min_length=1)


@dataclass(frozen=True)
class Registry:
    version: str
    metrics: dict[str, MetricDefinition]
    profiles: dict[str, Profile]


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
    return Registry(version=config.version, metrics=metrics, profiles=profiles)


def profile_view(profile: Profile, metrics: Mapping[str, MetricDefinition]) -> ProfileView:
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
                direction=metric.direction,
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
                description=metric.description,
                unit=metric.unit,
                operators=constraint.operators,
                scope=constraint.scope,
                valid_min=metric.valid_min,
                valid_max=metric.valid_max,
            )
        )
    return ProfileView(
        **profile.model_dump(exclude={"criteria", "allowed_constraints"}),
        criteria=criteria,
        allowed_constraints=constraints,
    )
