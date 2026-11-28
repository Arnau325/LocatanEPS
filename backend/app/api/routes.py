from typing import Annotated

from fastapi import APIRouter, Query

from app.api.errors import ERROR_RESPONSES
from app.application.advisor import parse_requirements
from app.application.analysis import AnalysisService
from app.application.contracts import (
    Analysis,
    AnalysisRequest,
    Coverage,
    ErrorResponse,
    GeoCollection,
    Health,
    RequirementParseRequest,
    RequirementProposal,
    SnapshotSummary,
    TerritoryOption,
)
from app.domain.models import RegionDetail
from app.domain.profiles import ProfileView, profile_view

QueryCountries = Annotated[str, Query(max_length=80, pattern=r"^[A-Z]{2}(,[A-Z]{2})*$")]


def router_for(service: AnalysisService) -> APIRouter:
    router = APIRouter(prefix="/api/v1", responses=ERROR_RESPONSES)

    @router.get("/health", tags=["Sistema"])
    def health() -> Health:
        manifest = service.snapshot().manifest
        return Health(snapshot_id=manifest.snapshot_id, data_mode=manifest.data_mode)

    @router.get("/profiles", tags=["Configuración"])
    def profiles() -> list[ProfileView]:
        registry = service.registry
        return [
            profile_view(profile, registry.metrics, registry.mandatory_policy)
            for profile in registry.profiles.values()
        ]

    @router.get("/profiles/{profile_id}", tags=["Configuración"])
    def profile(profile_id: str) -> ProfileView:
        registry = service.registry
        return profile_view(service.get_profile(profile_id), registry.metrics, registry.mandatory_policy)

    @router.get("/territories", tags=["Configuración"])
    def territories() -> list[TerritoryOption]:
        return service.territories()

    @router.get("/regions", tags=["Geografía"])
    def regions(
        country: QueryCountries | None = None, level: Annotated[int, Query(ge=2, le=2)] = 2
    ) -> GeoCollection:
        return service.regions(country.split(",") if country else None)

    @router.get("/coverage", tags=["Configuración"])
    def coverage(profile_id: str, country: QueryCountries) -> Coverage:
        return service.coverage(profile_id, country.split(","))

    @router.post(
        "/analyses",
        tags=["Análisis"],
        responses={413: {"model": ErrorResponse, "description": "Petición demasiado grande"}},
    )
    def analyze(request: AnalysisRequest) -> Analysis:
        return service.analyze(request)

    @router.get("/analyses/{analysis_id}", tags=["Análisis"])
    def analysis(analysis_id: str) -> Analysis:
        return service.scenario(analysis_id).analysis

    @router.get("/analyses/{analysis_id}/regions/{region_id}", tags=["Análisis"])
    def detail(analysis_id: str, region_id: str) -> RegionDetail:
        return service.detail(analysis_id, region_id)

    @router.post("/requirements/parse", tags=["Asesoramiento"])
    def parse(request: RequirementParseRequest) -> RequirementProposal:
        return parse_requirements(request.description, service.registry)

    @router.get("/snapshots/current", tags=["Sistema"])
    def snapshot() -> SnapshotSummary:
        return service.snapshot_summary()

    return router
