from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.application.territories import SUPPORTED_COUNTRIES
from app.domain.models import ConstraintInput, MetricStatus, NutsLevel, RegionResult

DataMode = Literal["fixture", "real"]
CountryCode = Annotated[str, Field(pattern=r"^[A-Z]{2}$")]
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")]
Weight = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
CoverageThreshold = Annotated[float, Field(strict=True, gt=0, le=1, allow_inf_nan=False)]


class Territory(BaseModel):
    model_config = ConfigDict(extra="forbid")

    countries: list[CountryCode] = Field(min_length=1, max_length=len(SUPPORTED_COUNTRIES))
    level: NutsLevel = 2


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_id: Identifier
    territory: Territory
    weights: dict[str, Weight] | None = Field(default=None, max_length=64)
    constraints: list[ConstraintInput] = Field(default_factory=list, max_length=24)
    min_data_coverage: CoverageThreshold = 0.45
    snapshot_id: Identifier | None = None


class Analysis(BaseModel):
    analysis_id: str
    snapshot_id: str
    profile_id: str
    profile_version: str
    algorithm_version: str
    data_mode: DataMode
    level: NutsLevel = 2
    live: bool = False
    fetched_at: str | None = None
    subregion_results: list[RegionResult] = Field(default_factory=list)
    ranking_method: Literal["lower_bound_within_status_group"] = "lower_bound_within_status_group"
    results: list[RegionResult]


class TerritoryOption(BaseModel):
    id: str
    name: str
    countries: list[str]
    enabled: bool
    region_count: int


class MissingIndicator(BaseModel):
    metric_id: str
    label: str
    status: MetricStatus
    quality_flags: list[str]


class RegionCoverage(BaseModel):
    region_id: str
    data_coverage: float
    eligible: bool
    missing_metrics: list[MissingIndicator]


class Coverage(BaseModel):
    profile_id: str
    countries: list[str]
    level: NutsLevel = 2
    region_count: int
    eligible_regions: int
    mean_coverage: float
    min_data_coverage: float = 0.45
    enabled: bool
    data_mode: DataMode
    warnings: list[str]
    snapshot_id: str
    regions: list[RegionCoverage]


class SnapshotSummary(BaseModel):
    snapshot_id: str
    created_at: str
    geography_version: str
    metric_registry_version: str
    data_mode: DataMode
    providers: list[str]
    region_count: int
    live: bool = False


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    snapshot_id: str
    data_mode: DataMode


class GeoProperties(BaseModel):
    region_id: str
    name: str
    country_code: str
    level: NutsLevel = 2


class GeoFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    properties: GeoProperties
    geometry: dict[str, object]


class GeoCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[GeoFeature]
    attribution: str
    geography_source: str


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorBody
