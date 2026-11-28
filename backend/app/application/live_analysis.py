"""Collect the indicators required by an analysis over Spain."""

import asyncio
import hashlib
from datetime import UTC, datetime
from functools import cached_property
from pathlib import Path

from app.application.errors import UseCaseError
from app.domain.models import Observation, Region
from app.domain.profiles import Registry
from app.etl.collect import load_point_mapping
from app.etl.locatan_pilot import MAX_POINTS, aggregate_metric, fetch_points
from app.geo.nuts import GEOGRAPHY_SOURCE, Sample, sample_region
from app.infrastructure.repositories import read_json, validate_content
from app.ports.snapshots import Snapshot, SnapshotManifest, SnapshotUnavailable
from app.providers.locatan import LocatanClient, LocatanError

SAMPLE_STEP_KM = 100
FETCH_DEADLINE_SECONDS = 75


class LiveAnalysis:
    def __init__(self, geography: Path, registry: Registry, config: Path, env_file: Path) -> None:
        self.geography_dir = geography
        self.registry = registry
        self.mapping = load_point_mapping(config / "mappings" / "locatan.yaml")
        self.env_file = env_file
        self.slot = asyncio.Semaphore(1)

    @cached_property
    def catalog(self) -> Snapshot:
        try:
            geometry_file = self.geography_dir / "geometry.geojson"
            sampling_file = self.geography_dir / "sampling.geojson"
            regions_file = self.geography_dir / "regions.json"
            geometry = read_json(geometry_file)
            if geometry["geography_source"] != GEOGRAPHY_SOURCE:
                raise ValueError("Origen cartográfico incorrecto.")
            regions = tuple(
                Region.model_validate(item)
                for item in read_json(regions_file)
                if item["country_code"] == "ES"
            )
            geometry["features"] = [
                item for item in geometry["features"] if item["properties"]["country_code"] == "ES"
            ]
            token = hashlib.sha256()
            for path in (geometry_file, regions_file, sampling_file):
                token.update(hashlib.sha256(path.read_bytes()).digest())
            manifest = SnapshotManifest(
                snapshot_id=f"geography-es-{token.hexdigest()[:16]}",
                created_at=datetime.fromtimestamp(geometry_file.stat().st_mtime, UTC),
                geography_version=geometry["geography_version"],
                metric_registry_version=self.registry.version,
                data_mode="real",
                providers=["locatan"],
                region_count=len(regions),
                attribution=geometry["attribution"],
                geography_source=GEOGRAPHY_SOURCE,
            )
            return validate_content(Snapshot(manifest, regions, (), geometry))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise SnapshotUnavailable("Prepara la geografía oficial de España con make geography.") from exc

    def load(self, snapshot_id: str | None = None) -> Snapshot:
        catalog = self.catalog
        if snapshot_id not in (None, catalog.manifest.snapshot_id):
            raise SnapshotUnavailable("La geografía del análisis cambió. Recarga la página.")
        return catalog

    def geography(self, snapshot: Snapshot) -> dict:
        return snapshot.geometry

    @cached_property
    def samples(self) -> dict[str, list[Sample]]:
        try:
            geometry = read_json(self.geography_dir / "sampling.geojson")
            if (
                geometry["geography_source"] != GEOGRAPHY_SOURCE
                or geometry["geography_version"] != self.catalog.manifest.geography_version
            ):
                raise ValueError("Geografía de muestreo incompatible.")
            # Only sample NUTS 3. Each NUTS 2 score is derived from these child regions.
            ids = {region.id for region in self.catalog.regions if region.level == 3}
            samples = {
                item["properties"]["region_id"]: sample_region(item["geometry"], SAMPLE_STEP_KM)
                for item in geometry["features"]
                if item["properties"]["region_id"] in ids
            }
            if not samples or sum(map(len, samples.values())) > MAX_POINTS:
                raise ValueError("Muestreo fuera de los límites del análisis.")
            return samples
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise SnapshotUnavailable("No se pudo preparar el muestreo de España.") from exc

    async def collect(self, metric_ids: set[str], regions: list[Region]) -> list[Observation]:
        mapped = {metric: self.mapping[metric] for metric in sorted(metric_ids & self.mapping.keys())}
        if not mapped:
            return []
        if self.slot.locked():
            raise UseCaseError(
                429, "ANALYSIS_BUSY", "Ya hay una consulta a Locatan en curso. Vuelve a intentarlo en breve."
            )
        async with self.slot:
            samples = await asyncio.to_thread(lambda: self.samples)
            points = {region.id: samples.get(region.id, []) for region in regions}
            unique = {
                (sample.latitude, sample.longitude): sample
                for candidates in points.values()
                for sample in candidates
            }
            fields = list(dict.fromkeys(mapping.field for mapping in mapped.values()))
            try:
                async with LocatanClient(env_path=self.env_file) as client:
                    if not client.key:
                        raise UseCaseError(
                            503, "LOCATAN_NOT_CONFIGURED", "Configura LOCATAN_API_KEY en el servidor."
                        )
                    results = await fetch_points(
                        client,
                        list(unique.values()),
                        fields,
                        deadline=FETCH_DEADLINE_SECONDS,
                    )
            except LocatanError as exc:
                raise UseCaseError(
                    503,
                    "LOCATAN_UNAVAILABLE",
                    "No se pudo acceder a Locatan. Revisa la configuración de la API.",
                ) from exc

        by_point = dict(zip(unique, results, strict=True))
        as_of = datetime.now(UTC).date()
        observations = []
        for region in regions:
            candidates = points[region.id]
            responses = [by_point[sample.latitude, sample.longitude] for sample in candidates]
            for metric_id, mapping in mapped.items():
                row, _ = aggregate_metric(
                    region.id,
                    candidates,
                    responses,
                    mapping,
                    self.registry.metrics[metric_id],
                    as_of,
                )
                observations.append(row)
        return observations
