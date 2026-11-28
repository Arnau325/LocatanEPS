"""Collect the requested Locatan indicators in the selected NUTS territories."""

import asyncio
import hashlib
import logging
import os
from collections import defaultdict
from datetime import UTC, datetime
from functools import cached_property
from math import fsum
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from app.application.errors import UseCaseError
from app.domain.models import Observation, Region
from app.domain.profiles import Registry
from app.etl.collect import load_point_mapping
from app.etl.locatan_pilot import MAX_POINTS, aggregate_metric, fetch_points, point_reading
from app.geo.nuts import GEOGRAPHY_SOURCE, Sample, sample_region
from app.infrastructure.locatan_cache import CacheJob, CacheResult, PointCache
from app.infrastructure.repositories import read_json, validate_content
from app.ports.snapshots import Snapshot, SnapshotManifest, SnapshotUnavailable
from app.providers.locatan import DEFAULT_ORIGIN, LocatanClient, LocatanError

SAMPLE_STEP_KM = 100
DOWNLOAD_DEADLINE_SECONDS = 115
DOWNLOAD_ATTEMPT_SECONDS = 55
DOWNLOAD_BATCH_SIZE = 4
DOWNLOAD_WAVE_SIZE = 32
PREFERRED_COUNTRIES = ("ES", "FR", "DE")
CACHEABLE_STATUSES = {"ok", "absent", "out_of_coverage", "licence_restricted"}
log = logging.getLogger(__name__)


def reduce_samples(points: dict[str, list[Sample]]) -> dict[str, list[Sample]]:
    """Keep at least one point per sampled region and preserve its total area."""
    if sum(map(len, points.values())) <= MAX_POINTS:
        return points
    priority = sorted(
        (region_id for region_id in points if points[region_id]),
        key=lambda region_id: (-fsum(point.area_km2 for point in points[region_id]), region_id),
    )
    if len(priority) > MAX_POINTS:
        raise UseCaseError(422, "TOO_MANY_REGIONS", "Selecciona un territorio con menos regiones NUTS 3.")
    quotas = dict.fromkeys(priority, 1)
    remaining = MAX_POINTS - len(quotas)
    while remaining:
        priority = [region_id for region_id in priority if quotas[region_id] < len(points[region_id])]
        for region_id in priority[:remaining]:
            quotas[region_id] += 1
        remaining -= min(remaining, len(priority))

    reduced = dict(points)
    for region_id, quota in quotas.items():
        samples = points[region_id]
        if quota == len(samples):
            continue
        ordered = sorted(samples, key=lambda point: (point.latitude, point.longitude))
        groups = [ordered[i * len(samples) // quota:(i + 1) * len(samples) // quota] for i in range(quota)]
        reduced[region_id] = []
        for group in groups:
            representative = max(group, key=lambda point: point.area_km2)
            reduced[region_id].append(Sample(
                representative.latitude, representative.longitude, fsum(point.area_km2 for point in group),
            ))
    return reduced


class LiveAnalysis:
    def __init__(
        self, geography: Path, registry: Registry, config: Path, env_file: Path, cache_path: Path,
    ) -> None:
        self.geography_dir = geography
        self.registry = registry
        self.mapping_path = config / "mappings" / "locatan.yaml"
        self.mapping = load_point_mapping(self.mapping_path)
        self.env_file = env_file
        self.cache_path = cache_path
        self.wake_worker = asyncio.Event()
        self._samples: dict[str, list[Sample]] = {}

    @cached_property
    def cache(self) -> PointCache:
        origin = os.getenv("LOCATAN_API_BASE") or dotenv_values(self.env_file).get("LOCATAN_API_BASE")
        digest = hashlib.sha256()
        digest.update((origin or DEFAULT_ORIGIN).rstrip("/").encode())
        digest.update(self.mapping_path.read_bytes())
        return PointCache(self.cache_path, digest.hexdigest())

    @cached_property
    def catalog(self) -> Snapshot:
        try:
            geometry_file = self.geography_dir / "geometry.geojson"
            sampling_file = self.geography_dir / "sampling.geojson"
            regions_file = self.geography_dir / "regions.json"
            geometry = read_json(geometry_file)
            if geometry["geography_source"] != GEOGRAPHY_SOURCE:
                raise ValueError("Origen cartográfico incorrecto.")
            regions = tuple(Region.model_validate(item) for item in read_json(regions_file))
            token = hashlib.sha256()
            for path in (geometry_file, regions_file, sampling_file):
                token.update(hashlib.sha256(path.read_bytes()).digest())
            manifest = SnapshotManifest(
                snapshot_id=f"geography-eu-{token.hexdigest()[:16]}",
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
            raise SnapshotUnavailable("Prepara la geografía oficial con make geography.") from exc

    def load(self, snapshot_id: str | None = None) -> Snapshot:
        catalog = self.catalog
        if snapshot_id not in (None, catalog.manifest.snapshot_id):
            raise SnapshotUnavailable("La geografía del análisis cambió. Recarga la página.")
        return catalog

    def geography(self, snapshot: Snapshot) -> dict:
        return snapshot.geometry

    @cached_property
    def sampling_geometries(self) -> dict[str, dict[str, Any]]:
        try:
            geometry = read_json(self.geography_dir / "sampling.geojson")
            if (
                geometry["geography_source"] != GEOGRAPHY_SOURCE
                or geometry["geography_version"] != self.catalog.manifest.geography_version
            ):
                raise ValueError("Geografía de muestreo incompatible.")
            # Only sample NUTS 3. Each NUTS 2 score is derived from these child regions.
            ids = {region.id for region in self.catalog.regions if region.level == 3}
            return {
                item["properties"]["region_id"]: item["geometry"]
                for item in geometry["features"]
                if item["properties"]["region_id"] in ids
            }
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise SnapshotUnavailable("No se pudo cargar la cartografía de muestreo.") from exc

    def samples_for(self, regions: list[Region]) -> dict[str, list[Sample]]:
        points = {}
        for region in regions:
            if region.id not in self._samples:
                geometry = self.sampling_geometries.get(region.id)
                self._samples[region.id] = sample_region(geometry, SAMPLE_STEP_KM) if geometry else []
            points[region.id] = self._samples[region.id]
        return points

    def seed_cache(self) -> None:
        by_country: dict[str, list[Region]] = defaultdict(list)
        for region in self.catalog.regions:
            if region.level == 3:
                by_country[region.country_code].append(region)
        countries = dict.fromkeys((*PREFERRED_COUNTRIES, *sorted(by_country)))
        fields = tuple(dict.fromkeys(mapping.field for mapping in self.mapping.values()))
        for country in countries:
            points = self.samples_for(by_country.get(country, []))
            self.cache.seed(
                (
                    (sample.latitude, sample.longitude, field)
                    for samples in points.values()
                    for sample in samples
                    for field in fields
                ),
                priority=10 if country in PREFERRED_COUNTRIES else 0,
            )

    async def download_field(
        self, client: LocatanClient, token: str, field: str, jobs: list[CacheJob],
    ) -> bool:
        samples = [Sample(job.key[0], job.key[1], 1.0) for job in jobs]
        try:
            responses = await fetch_points(
                client, samples, [field], deadline=DOWNLOAD_DEADLINE_SECONDS,
                batch_size=DOWNLOAD_BATCH_SIZE, attempt_seconds=DOWNLOAD_ATTEMPT_SECONDS,
            )
        except LocatanError as exc:
            reason = f"fetch_error_http_{exc.status_code}" if exc.status_code else "fetch_error_network"
            await asyncio.to_thread(self.cache.finish, token, [CacheResult(job, None, reason) for job in jobs])
            return False

        metric_id = next(metric_id for metric_id, mapping in self.mapping.items() if mapping.field == field)
        mapping = self.mapping[metric_id]
        metric = self.registry.metrics[metric_id]
        today = datetime.now(UTC).date()
        results = []
        for job, response in zip(jobs, responses, strict=True):
            _, reason = point_reading(response, mapping, metric, today)
            payload = None
            if response is not None and reason in CACHEABLE_STATUSES:
                # Keep the field envelope so the analysis applies the same validation to cached data.
                payload = {"fields": response["fields"], "fetched_at": response.get("fetched_at")}
            results.append(CacheResult(job, payload, reason))
        await asyncio.to_thread(self.cache.finish, token, results)
        return True

    async def download_forever(self) -> None:
        seeded = False
        while True:
            try:
                async with LocatanClient(env_path=self.env_file, live=True) as client:
                    if not client.key:
                        log.warning("Precarga de Locatan desactivada: falta LOCATAN_API_KEY.")
                        return
                    if not seeded:
                        await asyncio.to_thread(self.seed_cache)
                        seeded = True
                    while True:
                        self.wake_worker.clear()
                        token, jobs = await asyncio.to_thread(self.cache.claim, DOWNLOAD_WAVE_SIZE)
                        if not jobs:
                            try:
                                await asyncio.wait_for(self.wake_worker.wait(), timeout=10)
                            except TimeoutError:
                                pass
                            continue
                        by_field: dict[str, list[CacheJob]] = defaultdict(list)
                        for job in jobs:
                            by_field[job.key[2]].append(job)
                        try:
                            async with asyncio.TaskGroup() as group:
                                tasks = [
                                    group.create_task(self.download_field(client, token, field, field_jobs))
                                    for field, field_jobs in by_field.items()
                                ]
                            if any(not task.result() for task in tasks):
                                await asyncio.sleep(60)
                        finally:
                            await asyncio.to_thread(self.cache.release, token)
            except Exception:
                log.exception("Falló la precarga de Locatan. Se reintentará.")
                await asyncio.sleep(60)

    def cached_observations(self, metric_ids: set[str], regions: list[Region]) -> list[Observation]:
        mapped = {metric: self.mapping[metric] for metric in sorted(metric_ids & self.mapping.keys())}
        if not mapped:
            return []
        samples = self.samples_for(regions)
        points = reduce_samples(samples)
        fields = tuple(dict.fromkeys(mapping.field for mapping in mapped.values()))
        cache = self.cache.read_and_queue(
            (sample.latitude, sample.longitude, field)
            for candidates in points.values()
            for sample in candidates
            for field in fields
        )
        as_of = datetime.now(UTC).date()
        observations = []
        for region in regions:
            candidates = points[region.id]
            for metric_id, mapping in mapped.items():
                responses = [cache[sample.latitude, sample.longitude, mapping.field] for sample in candidates]
                row, _ = aggregate_metric(
                    region.id,
                    candidates,
                    responses,
                    mapping,
                    self.registry.metrics[metric_id],
                    as_of,
                )
                if len(candidates) < len(samples[region.id]):
                    row.quality_flags.append("reduced_sampling")
                observations.append(row)
        return observations

    async def collect(self, metric_ids: set[str], regions: list[Region]) -> list[Observation]:
        observations = await asyncio.to_thread(self.cached_observations, metric_ids, regions)
        self.wake_worker.set()
        return observations
