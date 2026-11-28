import hashlib
import json
import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pyarrow.parquet as pq
from pyarrow import ArrowException

from app.domain.models import Observation, Region
from app.ports.snapshots import Snapshot, SnapshotManifest, SnapshotUnavailable

logger = logging.getLogger(__name__)
SNAPSHOT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
CHECKED_FILES = {
    "regions.parquet",
    "observations.parquet",
    "geometry.geojson",
    "qa_report.json",
    "coverage_report.json",
}
READ_ERRORS = (OSError, ValueError, KeyError, TypeError, ArrowException)


def read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def file_digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def validate_content(snapshot: Snapshot) -> Snapshot:
    manifest = snapshot.manifest
    region_ids = {region.id for region in snapshot.regions}
    features = snapshot.geometry["features"]
    feature_by_id = {item["properties"]["region_id"]: item for item in features}
    if (
        len(region_ids) != len(snapshot.regions)
        or len(feature_by_id) != len(features)
        or region_ids != feature_by_id.keys()
        or len(region_ids) != manifest.region_count
        or snapshot.geometry["type"] != "FeatureCollection"
    ):
        raise ValueError("El catálogo regional no coincide con las geometrías o el manifest.")

    for region in snapshot.regions:
        feature = feature_by_id[region.id]
        if (
            feature["properties"]["country_code"] != region.country_code
            or feature["properties"].get("level", 2) != region.level
            or region.geography_version != manifest.geography_version
            or feature["geometry"]["type"] not in {"Polygon", "MultiPolygon"}
        ):
            raise ValueError("El snapshot mezcla límites incompatibles.")

    keys: set[tuple[str, str]] = set()
    for observation in snapshot.observations:
        key = observation.region_id, observation.metric_id
        if key in keys or observation.region_id not in region_ids:
            raise ValueError("La observación está duplicada o carece de una región válida.")
        keys.add(key)
        synthetic = observation.provider == "fixture" or "synthetic" in observation.quality_flags
        if synthetic != (manifest.data_mode == "fixture"):
            raise ValueError("El snapshot mezcla observaciones simuladas y reales.")
        if observation.provider not in manifest.providers:
            raise ValueError("El proveedor no figura en el manifest.")
        if observation.source_url and urlparse(observation.source_url).scheme not in {"http", "https"}:
            raise ValueError("La procedencia tiene una URL inválida.")
    return snapshot


class GeographicRepository:
    def __init__(self, geography_path: Path) -> None:
        self.geography_path = geography_path

    def geography(self, snapshot: Snapshot) -> dict[str, Any]:
        if not self.geography_path.is_file():
            return snapshot.geometry
        try:
            prepared = self._prepared(self.geography_path, self.geography_path.stat().st_mtime_ns)
            if prepared.get("geography_version") != snapshot.manifest.geography_version:
                return snapshot.geometry
            return prepared
        except READ_ERRORS as exc:
            logger.warning("No se pudo leer la geografía preparada: %s", type(exc).__name__)
            return snapshot.geometry

    @staticmethod
    @lru_cache(maxsize=2)
    def _prepared(path: Path, _revision: int) -> dict[str, Any]:
        geometry = read_json(path)
        if geometry["type"] != "FeatureCollection" or not isinstance(geometry["features"], list):
            raise ValueError("Geografía preparada inválida.")
        return geometry


class FixtureRepository(GeographicRepository):
    def __init__(self, fixture_dir: Path, geography_path: Path, registry_version: str) -> None:
        super().__init__(geography_path)
        self.fixture_dir = fixture_dir
        self.registry_version = registry_version

    @staticmethod
    @lru_cache(maxsize=2)
    def _fixture(fixture_dir: Path, registry_version: str) -> Snapshot:
        geometry = read_json(fixture_dir / "regions.geojson")
        metadata = {
            "attribution": geometry["attribution"],
            "geography_source": geometry["geography_source"],
        }
        geography_version = geometry.get("geography_version", "2024")
        regions = tuple(Region.model_validate(item) for item in read_json(fixture_dir / "regions.json"))
        manifest = SnapshotManifest(
            snapshot_id="fixture-v1",
            created_at="2026-01-01T00:00:00Z",
            geography_version=geography_version,
            metric_registry_version=registry_version,
            data_mode="fixture",
            providers=["fixture"],
            region_count=len(regions),
            **metadata,
        )
        observations = tuple(
            Observation.model_validate(item) for item in read_json(fixture_dir / "observations.json")
        )
        return validate_content(Snapshot(manifest, regions, observations, geometry))

    def load(self, snapshot_id: str | None = None) -> Snapshot:
        if snapshot_id not in (None, "fixture-v1"):
            raise SnapshotUnavailable("El snapshot solicitado no está disponible en modo demo.")
        try:
            return self._fixture(self.fixture_dir, self.registry_version)
        except READ_ERRORS as exc:
            logger.warning("El fixture no está disponible: %s", type(exc).__name__)
            raise SnapshotUnavailable("El snapshot de demostración no está disponible.") from exc


class ParquetRepository(GeographicRepository):
    def __init__(self, data_dir: Path, geography_path: Path, registry_version: str) -> None:
        super().__init__(geography_path)
        self.data_dir = data_dir
        self.registry_version = registry_version
        self._load_version = lru_cache(maxsize=4)(self._validated_snapshot)

    def load(self, snapshot_id: str | None = None) -> Snapshot:
        try:
            identifier = snapshot_id or read_json(self.data_dir / "current.json")["snapshot_id"]
            if not isinstance(identifier, str) or not SNAPSHOT_ID.fullmatch(identifier):
                raise ValueError("Identificador de snapshot inválido.")
            return self._load_version(identifier)
        except READ_ERRORS as exc:
            logger.warning("Snapshot real no disponible: %s", type(exc).__name__)
            raise SnapshotUnavailable("No hay un snapshot real validado para esta consulta.") from exc

    def _validated_snapshot(self, identifier: str) -> Snapshot:
        directory = self.data_dir / identifier
        manifest = SnapshotManifest.model_validate(read_json(directory / "manifest.json"))
        if (
            manifest.snapshot_id != identifier
            or manifest.data_mode != "real"
            or manifest.metric_registry_version != self.registry_version
            or not CHECKED_FILES.issubset(manifest.checksums)
        ):
            raise ValueError("Manifest incompatible con modo real o versión de métricas.")
        if any(
            file_digest(directory / filename) != manifest.checksums[filename] for filename in CHECKED_FILES
        ):
            raise ValueError("Los checksums del snapshot no coinciden.")
        if read_json(directory / "qa_report.json").get("passed") is not True:
            raise ValueError("El snapshot no tiene un control de calidad aprobado.")
        geometry = read_json(directory / "geometry.geojson")
        regions = tuple(
            Region.model_validate(item) for item in pq.read_table(directory / "regions.parquet").to_pylist()
        )
        observations = tuple(
            Observation.model_validate(item)
            for item in pq.read_table(directory / "observations.parquet").to_pylist()
        )
        return validate_content(Snapshot(manifest, regions, observations, geometry))
