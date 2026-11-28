"""Domain data shared by snapshots, configuration and evaluation."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

MetricId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
RegionId = Annotated[str, Field(pattern=r"^[A-Z]{2}[A-Z0-9]{2}$")]
NonEmpty = Annotated[str, Field(min_length=1)]
Nonnegative = Annotated[FiniteFloat, Field(ge=0, strict=True)]
Fraction = Annotated[FiniteFloat, Field(ge=0, le=1, strict=True)]
Operator = Literal["gte", "lte"]
Scope = Literal["region", "site"]
PolicyCategory = Literal["environmental_policy", "renewable_policy"]
ConstraintOrigin = Literal["project", "environmental_policy", "renewable_policy"]
ObservationStatus = Literal[
    "ok",
    "absent",
    "out_of_coverage",
    "licence_restricted",
    "failed",
    "stale",
    "insufficient_coverage",
    "unmapped",
]
MetricStatus = ObservationStatus | Literal["invalid"]
ConstraintStatus = Literal["compatible", "incompatible", "unverified"]
ResultStatus = Literal["complete", "provisional", "insufficient_data"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Region(Model):
    id: RegionId
    name: NonEmpty
    country_code: Annotated[str, Field(pattern=r"^[A-Z]{2}$")]
    level: Literal[2] = 2
    parent_id: str | None = None
    geography_version: str = "2024"
    area_km2: Nonnegative | None = None
    geometry_ref: str | None = None


class Observation(Model):
    region_id: RegionId
    metric_id: MetricId
    value: Annotated[FiniteFloat, Field(strict=True)] | None
    unit: NonEmpty
    status: ObservationStatus
    provider: NonEmpty
    source: NonEmpty
    source_url: str | None = None
    licence: str | None = None
    dataset_vintage: str | None = None
    fetched_at: datetime | None = None
    spatial_coverage: Fraction | None = None
    quality_flags: list[str] = Field(default_factory=list)
    method_version: NonEmpty


class MetricDefinition(Model):
    id: MetricId
    label: NonEmpty
    description: NonEmpty
    category: NonEmpty
    unit: NonEmpty
    direction: Literal["maximize", "minimize"]
    valid_min: FiniteFloat
    valid_max: FiniteFloat
    utility_type: Literal["linear"]
    utility_min: FiniteFloat
    utility_max: FiniteFloat
    aggregation: NonEmpty
    source_priority: Annotated[list[NonEmpty], Field(min_length=1)]
    scope: Literal["nuts2", "point_aggregated_to_nuts2", "site"]
    max_age_years: Annotated[int, Field(gt=0)]
    availability: Literal["fixture_only", "unmapped", "validated"]
    proxy: str | None = None
    min_spatial_coverage: Fraction | None = None

    @model_validator(mode="after")
    def validate_bounds(self) -> "MetricDefinition":
        if not self.valid_min <= self.utility_min < self.utility_max <= self.valid_max:
            raise ValueError("Los límites de utilidad deben estar ordenados y dentro del rango válido.")
        return self


class Criterion(Model):
    metric_id: MetricId
    weight: Nonnegative


class ConstraintDefinition(Model):
    metric_id: MetricId
    operators: Annotated[list[Operator], Field(min_length=1, max_length=2)]
    scope: Scope
    verification: Literal["regional_indicator", "local_required"]

    @model_validator(mode="after")
    def validate_verification(self) -> "ConstraintDefinition":
        expected = "regional_indicator" if self.scope == "region" else "local_required"
        if self.verification != expected or len(set(self.operators)) != len(self.operators):
            raise ValueError("Definición de verificación u operadores de requisito inválida.")
        return self


class ProfileMetadata(Model):
    id: MetricId
    sector: MetricId
    name: NonEmpty
    description: NonEmpty
    version: NonEmpty
    warnings: list[str] = Field(default_factory=list)


class Profile(ProfileMetadata):
    criteria: Annotated[list[Criterion], Field(min_length=1)]
    allowed_constraints: list[ConstraintDefinition] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_criteria(self) -> "Profile":
        if not any(criterion.weight > 0 for criterion in self.criteria):
            raise ValueError("El perfil debe tener algún criterio con peso positivo.")
        for definitions in (self.criteria, self.allowed_constraints):
            if len({definition.metric_id for definition in definitions}) != len(definitions):
                raise ValueError("El perfil contiene criterios o requisitos duplicados.")
        return self


class CriterionView(Criterion):
    label: str
    description: str
    unit: str
    proxy: str | None


class ConstraintView(Model):
    metric_id: str
    label: str
    unit: str
    operators: list[Operator]
    scope: Scope
    valid_min: float
    valid_max: float


class PolicyRule(Model):
    id: MetricId
    metric_id: MetricId
    operator: Operator
    value: Annotated[FiniteFloat, Field(strict=True)]
    unit: NonEmpty
    category: PolicyCategory
    description: NonEmpty


class PolicyRuleView(Model):
    id: str
    metric_id: str
    label: str
    operator: Operator
    value: float
    unit: str
    category: PolicyCategory
    description: str


class ProfileView(ProfileMetadata):
    criteria: list[CriterionView]
    allowed_constraints: list[ConstraintView]
    mandatory_policy: list[PolicyRuleView] = Field(default_factory=list)


class ConstraintInput(Model):
    metric_id: MetricId
    operator: Operator
    value: Annotated[FiniteFloat, Field(strict=True)]
    unit: NonEmpty


class ObservationEvidence(Model):
    metric_id: str
    label: str
    raw_value: float | None
    unit: str
    status: MetricStatus
    provider: str | None
    source: str | None
    source_url: str | None
    licence: str | None
    dataset_vintage: str | None
    fetched_at: datetime | None
    spatial_coverage: float | None
    quality_flags: list[str]
    proxy: str | None


class MetricResult(ObservationEvidence):
    utility: float | None
    weight: float
    contribution_points: float | None


class ConstraintResult(ConstraintInput):
    label: str
    status: Literal["pass", "fail", "unverified"]
    observed_value: float | None
    explanation: str
    evidence: ObservationEvidence | None
    origin: ConstraintOrigin = "project"


class RegionResult(Model):
    region_id: str
    name: str
    country_code: str
    rank: int
    score: float | None
    score_min: float
    score_max: float
    data_coverage: float
    constraint_status: ConstraintStatus
    status: ResultStatus
    missing_metrics: list[str]
    warnings: list[str]


class RegionDetail(RegionResult):
    metrics: list[MetricResult]
    constraints: list[ConstraintResult]
    explanations: list[str]
