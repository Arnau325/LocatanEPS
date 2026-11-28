from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from app.domain.models import Observation, Region


class SnapshotManifest(BaseModel):
    snapshot_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
    created_at: datetime
    geography_version: str
    metric_registry_version: str
    data_mode: Literal["fixture", "real"]
    providers: list[str]
    region_count: int = Field(ge=1)
    checksums: dict[str, str] = Field(default_factory=dict)
    attribution: str
    geography_source: str


@dataclass(frozen=True)
class Snapshot:
    manifest: SnapshotManifest
    regions: tuple[Region, ...]
    observations: tuple[Observation, ...]
    geometry: dict[str, Any]


class SnapshotUnavailable(Exception):
    """Snapshot ausente, incompatible o inválido para el modo solicitado."""


class SnapshotRepository(Protocol):
    def load(self, snapshot_id: str | None = None) -> Snapshot: ...

    def geography(self, snapshot: Snapshot) -> dict[str, Any]: ...
