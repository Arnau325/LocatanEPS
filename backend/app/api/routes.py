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
    Identifier,
    RequirementParseRequest,
    RequirementProposal,
    SnapshotSummary,
    TerritoryOption,
)
from app.domain.models import RegionDetail
from app.domain.profiles import ProfileView, profile_view

QueryCountries = Annotated[str, Query(max_length=160, pattern=r"^[A-Z]{2}(,[A-Z]{2})*$")]
QueryLevel = Annotated[int, Query(ge=2, le=3)]
QuerySubtype = Annotated[str | None, Query(max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")]


def router_for(service: AnalysisService) -> APIRouter:
    router = APIRouter(prefix="/api/v1", responses=ERROR_RESPONSES)

    @router.get("/health", tags=["Sistema"])
    def health() -> Health:
        manifest = service.snapshot().manifest
        return Health(snapshot_id=manifest.snapshot_id, data_mode=manifest.data_mode)

    @router.get("/profiles", tags=["Configuración"])
    def profiles() -> list[ProfileView]:
        registry = service.registry
        return [profile_view(profile, registry.metrics) for profile in registry.profiles.values()]

    @router.get("/profiles/{profile_id}", tags=["Configuración"])
    def profile(profile_id: str) -> ProfileView:
        return profile_view(service.get_profile(profile_id), service.registry.metrics)

    @router.get("/territories", tags=["Configuración"])
    def territories(level: QueryLevel = 2, snapshot_id: Identifier | None = None) -> list[TerritoryOption]:
        return service.territories(level=level, snapshot_id=snapshot_id)

    @router.get("/regions", tags=["Geografía"])
    def regions(
        country: QueryCountries | None = None, level: QueryLevel = 2,
        snapshot_id: Identifier | None = None,
    ) -> GeoCollection:
        return service.regions(country.split(",") if country else None, level, snapshot_id)

    @router.get("/coverage", tags=["Configuración"])
    def coverage(
        profile_id: str,
        country: QueryCountries,
        level: QueryLevel = 2,
        snapshot_id: Identifier | None = None,
        subtype_id: QuerySubtype = None,
        sustainability_enabled: bool = True,
    ) -> Coverage:
        return service.coverage(
            profile_id,
            country.split(","),
            level=level,
            snapshot_id=snapshot_id,
            subtype_id=subtype_id,
            sustainability_enabled=sustainability_enabled,
        )

    @router.post(
        "/analyses",
        tags=["Análisis"],
        responses={413: {"model": ErrorResponse, "description": "Petición demasiado grande"}},
    )
    async def analyze(request: AnalysisRequest) -> Analysis:
        return await service.analyze_request(request)

    @router.get("/analyses/{analysis_id}", tags=["Análisis"])
    async def analysis(analysis_id: str) -> Analysis:
        return await service.refresh_analysis(analysis_id)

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
