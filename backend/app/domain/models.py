"""Domain data shared by snapshots, configuration and evaluation."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

MIN_PARTIAL_SPATIAL_COVERAGE = 0.25

MetricId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
RegionId = Annotated[str, Field(pattern=r"^[A-Z]{2}[A-Z0-9]{2,3}$")]
NutsLevel = Literal[2, 3]
NonEmpty = Annotated[str, Field(min_length=1)]
Nonnegative = Annotated[FiniteFloat, Field(ge=0, strict=True)]
Fraction = Annotated[FiniteFloat, Field(ge=0, le=1, strict=True)]
Operator = Literal["gte", "lte"]
Scope = Literal["region", "site"]
CriterionTier = Literal["primary", "secondary"]
CriterionPillar = Literal["operational", "sustainability"]
QuestionType = Literal["select", "number"]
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
    level: NutsLevel = 2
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
    attribution: str | None = None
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
    tier: CriterionTier = "primary"
    pillar: CriterionPillar = "operational"
    rationale: str | None = None
    weight_justification: str | None = None
    is_hypothesis: bool = False


class ConstraintDefinition(Model):
    metric_id: MetricId
    operators: Annotated[list[Operator], Field(min_length=1, max_length=2)]
    scope: Scope
    verification: Literal["regional_indicator", "local_required"]
    rationale: str | None = None
    recommended_threshold: FiniteFloat | None = None

    @model_validator(mode="after")
    def validate_verification(self) -> "ConstraintDefinition":
        expected = "regional_indicator" if self.scope == "region" else "local_required"
        if self.verification != expected or len(set(self.operators)) != len(self.operators):
            raise ValueError("Definición de verificación u operadores de requisito inválida.")
        return self


class ConstraintInput(Model):
    metric_id: MetricId
    operator: Operator
    value: Annotated[FiniteFloat, Field(strict=True)]
    unit: NonEmpty


class UnmeasurableIndicator(Model):
    name: NonEmpty
    why_relevant: NonEmpty
    why_unmeasurable: NonEmpty
    recommended_verification: NonEmpty


class QuestionOptionEffect(Model):
    id: MetricId
    label: NonEmpty
    description: str | None = None
    weight_deltas: dict[MetricId, FiniteFloat] = Field(default_factory=dict)
    constraints: list[ConstraintInput] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class NumberThresholdRule(Model):
    min_value: FiniteFloat
    weight_deltas: dict[MetricId, FiniteFloat] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class ProfileQuestion(Model):
    id: MetricId
    prompt: NonEmpty
    help_text: str | None = None
    impact_explanation: NonEmpty
    question_type: QuestionType
    applies_to_subtypes: list[MetricId] = Field(default_factory=list)
    # Para question_type == "select"
    options: list[QuestionOptionEffect] = Field(default_factory=list)
    default_option_id: MetricId | None = None
    # Para question_type == "number"
    target_constraint_metric: MetricId | None = None
    target_operator: Operator | None = None
    unit: str | None = None
    min_value: FiniteFloat | None = None
    max_value: FiniteFloat | None = None
    placeholder: str | None = None
    threshold_rules: list[NumberThresholdRule] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_question_shape(self) -> "ProfileQuestion":
        if self.question_type == "select":
            if len(self.options) < 2:
                raise ValueError(f"La pregunta '{self.id}' de tipo select requiere al menos dos opciones.")
            option_ids = [opt.id for opt in self.options]
            if len(set(option_ids)) != len(option_ids):
                raise ValueError(f"Opciones duplicadas en pregunta '{self.id}'.")
            if self.default_option_id is not None and self.default_option_id not in option_ids:
                raise ValueError(f"default_option_id inválido en pregunta '{self.id}'.")
        else:
            if self.target_constraint_metric is None or self.target_operator is None:
                raise ValueError(
                    f"La pregunta numérica '{self.id}' requiere target_constraint_metric y target_operator."
                )
        return self


class ProfileSubtype(Model):
    id: MetricId
    name: NonEmpty
    description: NonEmpty
    business_objective: NonEmpty
    operational_needs: list[str] = Field(default_factory=list)
    essential_requirements: list[str] = Field(default_factory=list)
    key_preferences: list[str] = Field(default_factory=list)
    criteria: Annotated[list[Criterion], Field(min_length=1)]
    allowed_constraints: list[ConstraintDefinition] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_subtype_criteria(self) -> "ProfileSubtype":
        if not any(criterion.weight > 0 for criterion in self.criteria):
            raise ValueError(f"El subtipo '{self.id}' debe tener algún criterio con peso positivo.")
        for definitions in (self.criteria, self.allowed_constraints):
            if len({definition.metric_id for definition in definitions}) != len(definitions):
                raise ValueError(f"El subtipo '{self.id}' contiene criterios o requisitos duplicados.")
        return self


class ProfileMetadata(Model):
    id: MetricId
    sector: MetricId
    name: NonEmpty
    description: NonEmpty
    version: NonEmpty
    business_objective: str | None = None
    default_subtype_id: MetricId | None = None
    operational_needs: list[str] = Field(default_factory=list)
    essential_requirements: list[str] = Field(default_factory=list)
    key_preferences: list[str] = Field(default_factory=list)
    unmeasurable_indicators: list[UnmeasurableIndicator] = Field(default_factory=list)
    methodological_limitations: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class Profile(ProfileMetadata):
    criteria: Annotated[list[Criterion], Field(min_length=1)]
    allowed_constraints: list[ConstraintDefinition] = Field(default_factory=list)
    subtypes: list[ProfileSubtype] = Field(default_factory=list)
    questionnaire: list[ProfileQuestion] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_criteria(self) -> "Profile":
        if not any(criterion.weight > 0 for criterion in self.criteria):
            raise ValueError("El perfil debe tener algún criterio con peso positivo.")
        for definitions in (self.criteria, self.allowed_constraints):
            if len({definition.metric_id for definition in definitions}) != len(definitions):
                raise ValueError("El perfil contiene criterios o requisitos duplicados.")
        subtype_ids = [item.id for item in self.subtypes]
        if len(set(subtype_ids)) != len(subtype_ids):
            raise ValueError("El perfil contiene subtipos duplicados.")
        if self.default_subtype_id is not None and self.default_subtype_id not in subtype_ids:
            raise ValueError("default_subtype_id no corresponde a ningún subtipo del perfil.")
        question_ids = [item.id for item in self.questionnaire]
        if len(set(question_ids)) != len(question_ids):
            raise ValueError("El cuestionario contiene preguntas duplicadas.")
        for question in self.questionnaire:
            unknown_subtypes = set(question.applies_to_subtypes) - set(subtype_ids)
            if unknown_subtypes:
                raise ValueError(
                    f"La pregunta '{question.id}' referencia subtipos inexistentes: {sorted(unknown_subtypes)}"
                )
        return self


class CriterionView(Criterion):
    label: str
    description: str
    category: str
    unit: str
    direction: Literal["maximize", "minimize"]
    valid_min: float
    valid_max: float
    utility_type: Literal["linear"]
    utility_min: float
    utility_max: float
    aggregation: str
    availability: Literal["fixture_only", "unmapped", "validated"]
    proxy: str | None


class ConstraintView(Model):
    metric_id: str
    label: str
    description: str
    unit: str
    operators: list[Operator]
    scope: Scope
    valid_min: float
    valid_max: float
    rationale: str | None = None
    recommended_threshold: float | None = None


class SubtypeView(Model):
    id: str
    name: str
    description: str
    business_objective: str
    operational_needs: list[str]
    essential_requirements: list[str]
    key_preferences: list[str]
    criteria: list[CriterionView]
    allowed_constraints: list[ConstraintView]
    warnings: list[str]


class ProfileView(ProfileMetadata):
    criteria: list[CriterionView]
    allowed_constraints: list[ConstraintView]
    subtypes: list[SubtypeView] = Field(default_factory=list)
    questionnaire: list[ProfileQuestion] = Field(default_factory=list)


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
    attribution: str | None = None
    dataset_vintage: str | None
    fetched_at: datetime | None
    spatial_coverage: float | None
    quality_flags: list[str]
    proxy: str | None


class MetricResult(ObservationEvidence):
    pillar: CriterionPillar = "operational"
    utility: float | None
    weight: float
    contribution_points: float | None


class ConstraintResult(ConstraintInput):
    label: str
    status: Literal["pass", "fail", "unverified"]
    observed_value: float | None
    explanation: str
    evidence: ObservationEvidence | None


class RegionResult(Model):
    region_id: str
    name: str
    country_code: str
    rank: int
    score: float | None
    operational_score: float | None = None
    sustainability_score: float | None = None
    sustainability_weight: float = 0.0
    score_min: float
    score_max: float
    data_coverage: float
    constraint_status: ConstraintStatus
    status: ResultStatus
    missing_metrics: list[str]
    warnings: list[str]
    coverage_diagnostics: list[str] = Field(default_factory=list)


class RegionDetail(RegionResult):
    metrics: list[MetricResult]
    constraints: list[ConstraintResult]
    explanations: list[str]
