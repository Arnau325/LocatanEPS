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
from time import monotonic
from typing import Any

from dotenv import dotenv_values

from app.application.errors import UseCaseError
from app.domain.models import Observation, Region
from app.domain.profiles import Registry
from app.etl.collect import load_locatan_mapping, load_point_mapping
from app.etl.locatan_pilot import MAX_POINTS, aggregate_metric, fetch_points, point_reading
from app.geo.nuts import GEOGRAPHY_SOURCE, Sample, sample_region
from app.infrastructure.locatan_cache import CacheJob, CacheResult, PointCache
from app.infrastructure.repositories import read_json, validate_content
from app.ports.snapshots import Snapshot, SnapshotManifest, SnapshotUnavailable
from app.providers.locatan import DEFAULT_ORIGIN, LocatanClient, LocatanError

SAMPLE_STEP_KM = 100
DOWNLOAD_DEADLINE_SECONDS = 115
DOWNLOAD_ATTEMPT_SECONDS = 30
DOWNLOAD_BATCH_SIZE = 8
DOWNLOAD_WAVE_SIZE = 160
PREFERRED_COUNTRIES = ("ES", "FR", "DE")
CACHEABLE_STATUSES = {
    "ok", "absent", "out_of_coverage", "licence_restricted", "stale", "missing_vintage", "invalid_vintage",
}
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
        self.mapping = load_locatan_mapping(self.mapping_path.parent)
        self.env_file = env_file
        self.cache_path = cache_path
        self.wake_worker = asyncio.Event()
        self._samples: dict[str, list[Sample]] = {}
        self._covered_points: dict[str, set[tuple[float, float]]] = {}

    @cached_property
    def cache(self) -> PointCache:
        origin = os.getenv("LOCATAN_API_BASE") or dotenv_values(self.env_file).get("LOCATAN_API_BASE")
        digest = hashlib.sha256()
        digest.update((origin or DEFAULT_ORIGIN).rstrip("/").encode())
        # New fields have their own field keys and can reuse the existing cache scope.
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
        base_mappings = [self.mapping[metric] for metric in load_point_mapping(self.mapping_path)]
        scoped = [mapping for mapping in self.mapping.values() if mapping.coverage_prefixes]
        covered_points = {mapping.field: set() for mapping in scoped}
        for country in countries:
            regions = by_country.get(country, [])
            points = self.samples_for(regions)
            for region in regions:
                for mapping in scoped:
                    if region.id.startswith(mapping.coverage_prefixes):
                        covered_points[mapping.field].update(
                            (sample.latitude, sample.longitude) for sample in points[region.id]
                        )
            self.cache.seed(
                (
                    (sample.latitude, sample.longitude, mapping.field)
                    for region in regions
                    for sample in points[region.id]
                    for mapping in base_mappings
                    if not mapping.coverage_prefixes or region.id.startswith(mapping.coverage_prefixes)
                ),
                priority=10 if country in PREFERRED_COUNTRIES else 0,
            )
        self._covered_points = covered_points
        self.cache.retry_validation(
            "missing_vintage", tuple(mapping.field for mapping in self.mapping.values() if mapping.allow_undated),
        )
        self.cache.retry_validation("invalid_value", ("flood_depth_100y_jrc_m", "flood_depth_500y_jrc_m"))
        self.cache.recover_active_backoff()

    def cache_results(
        self, jobs: list[CacheJob], responses: list[dict[str, Any] | None],
    ) -> list[CacheResult]:
        today = datetime.now(UTC).date()
        by_field = {mapping.field: (metric_id, mapping) for metric_id, mapping in self.mapping.items()}
        results = []
        for job, response in zip(jobs, responses, strict=True):
            metric_id, mapping = by_field[job.key[2]]
            _, reason = point_reading(response, mapping, self.registry.metrics[metric_id], today)
            payload = None
            if response is not None and reason in CACHEABLE_STATUSES:
                fields = response["fields"]
                if mapping.field in fields:
                    payload = {
                        "fields": {mapping.field: fields[mapping.field]},
                        "fetched_at": response.get("fetched_at"),
                    }
                else:
                    reason = "fetch_error_missing_result"
            results.append(CacheResult(job, payload, reason))
        return results

    async def download_points(
        self, client: LocatanClient, token: str, fields: tuple[str, ...], points: list[list[CacheJob]],
        deadline_at: float | None = None,
    ) -> None:
        deadline_at = deadline_at if deadline_at is not None else monotonic() + DOWNLOAD_DEADLINE_SECONDS
        samples = [Sample(point[0].key[0], point[0].key[1], 1.0) for point in points]
        try:
            responses = await fetch_points(
                client, samples, list(fields), deadline=max(0.0, deadline_at - monotonic()),
                batch_size=DOWNLOAD_BATCH_SIZE, attempt_seconds=DOWNLOAD_ATTEMPT_SECONDS,
            )
        except LocatanError as exc:
            reason = f"fetch_error_http_{exc.status_code}" if exc.status_code else (
                exc.reason or "fetch_error_network"
            )
            responses = [{"__locatan_error__": reason}] * len(points)
        restricted = [
            point for point, response in zip(points, responses, strict=True)
            if response and response.get("__locatan_error__") == "fetch_error_http_403"
        ]
        if restricted and len(fields) > 1:
            # Isolate a licensed field without losing the usable siblings in the same request.
            midpoint = len(fields) // 2
            usable = [
                (point, response) for point, response in zip(points, responses, strict=True)
                if not response or response.get("__locatan_error__") != "fetch_error_http_403"
            ]
            if usable:
                jobs = [job for point, _ in usable for job in point]
                expanded = [response for point, response in usable for _ in point]
                await asyncio.to_thread(self.cache.finish, token, self.cache_results(jobs, expanded))
            async with asyncio.TaskGroup() as group:
                for subset in (fields[:midpoint], fields[midpoint:]):
                    selected = [[job for job in point if job.key[2] in subset] for point in restricted]
                    group.create_task(self.download_points(client, token, subset, selected, deadline_at))
            return
        if len(fields) == 1:
            field = fields[0]
            responses = [
                {"fields": {field: {"status": "licence_restricted"}}}
                if response and response.get("__locatan_error__") == "fetch_error_http_403" else response
                for response in responses
            ]
        jobs = [job for point_jobs in points for job in point_jobs]
        expanded = [
            response for point_jobs, response in zip(points, responses, strict=True) for _ in point_jobs
        ]
        await asyncio.to_thread(self.cache.finish, token, self.cache_results(jobs, expanded))

    async def download_forever(self) -> None:
        seeded = False
        allowed_fields = tuple(mapping.field for mapping in self.mapping.values())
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
                        token, jobs = await asyncio.to_thread(
                            self.cache.claim, DOWNLOAD_WAVE_SIZE, allowed_fields=allowed_fields,
                        )
                        if not jobs:
                            try:
                                await asyncio.wait_for(self.wake_worker.wait(), timeout=10)
                            except TimeoutError:
                                pass
                            continue
                        by_point: dict[tuple[float, float], list[CacheJob]] = defaultdict(list)
                        by_fields: dict[tuple[str, ...], list[list[CacheJob]]] = defaultdict(list)
                        off_footprint = []
                        for job in jobs:
                            lat, lon, field = job.key
                            allowed = self._covered_points.get(field)
                            if allowed is not None and (lat, lon) not in allowed:
                                off_footprint.append(CacheResult(job, None, "outside_provider_coverage"))
                            else:
                                by_point[lat, lon].append(job)
                        for point_jobs in by_point.values():
                            by_fields[tuple(sorted(job.key[2] for job in point_jobs))].append(point_jobs)
                        try:
                            if off_footprint:
                                await asyncio.to_thread(self.cache.finish, token, off_footprint)
                            async with asyncio.TaskGroup() as group:
                                for fields, points in by_fields.items():
                                    for start in range(0, len(points), DOWNLOAD_BATCH_SIZE):
                                        batch = points[start:start + DOWNLOAD_BATCH_SIZE]
                                        group.create_task(self.download_points(client, token, fields, batch))
                        finally:
                            await asyncio.to_thread(self.cache.release, token)
            except Exception:
                log.exception("Falló la precarga de Locatan. Se reintentará.")
                await asyncio.sleep(60)

    def cached_observations(self, metric_ids: set[str], regions: list[Region]) -> list[Observation]:
        mapped = {metric: self.mapping[metric] for metric in sorted(metric_ids & self.mapping.keys())}
        observations: list[Observation] = []
        if not mapped:
            return observations
        samples = self.samples_for(regions)
        points = reduce_samples(samples)
        supported = {
            region.id: {
                metric: mapping for metric, mapping in mapped.items()
                if not mapping.coverage_prefixes or region.id.startswith(mapping.coverage_prefixes)
            }
            for region in regions
        }
        priority = {region_id: sorted(candidates, key=lambda sample: -sample.area_km2)
                    for region_id, candidates in points.items()}
        anchors = [
            (candidates[0].latitude, candidates[0].longitude, mapping.field)
            for region_id, candidates in priority.items() if candidates
            for mapping in supported[region_id].values()
        ]
        cache = self.cache.read_and_queue(
            (
                (sample.latitude, sample.longitude, mapping.field)
                for region_id, candidates in priority.items()
                for sample in candidates
                for mapping in supported[region_id].values()
            ),
            anchors=anchors,
        )
        as_of = datetime.now(UTC).date()
        retry_from_cache: list[tuple[int, str, str]] = []
        for region in regions:
            candidates = points[region.id]
            for metric_id, mapping in mapped.items():
                if metric_id not in supported[region.id]:
                    observations.append(Observation(
                        region_id=region.id, metric_id=metric_id, value=None,
                        unit=self.registry.metrics[metric_id].unit, status="out_of_coverage",
                        provider="locatan", source=mapping.field, spatial_coverage=0.0,
                        quality_flags=["outside_provider_coverage"], method_version="1.0.0",
                    ))
                    continue
                responses = [cache[sample.latitude, sample.longitude, mapping.field] for sample in candidates]
                row, _ = aggregate_metric(
                    region.id,
                    candidates,
                    responses,
                    mapping,
                    self.registry.metrics[metric_id],
                    as_of,
                    allow_partial=True,
                )
                if row.status == "licence_restricted":
                    row.quality_flags.append("free_tier_unavailable")
                if len(candidates) < len(samples[region.id]):
                    row.quality_flags.append("reduced_sampling")
                    if row.status == "insufficient_coverage" or (
                        row.status == "out_of_coverage" and mapping.coverage_prefixes
                    ):
                        retry_from_cache.append((len(observations), region.id, metric_id))
                observations.append(row)
        if retry_from_cache:
            cached = self.cache.read_and_queue(
                (
                    (sample.latitude, sample.longitude, mapped[metric_id].field)
                    for _, region_id, metric_id in retry_from_cache
                    for sample in samples[region_id]
                ),
                queue=False,
            )
            for index, region_id, metric_id in retry_from_cache:
                candidates = samples[region_id]
                mapping = mapped[metric_id]
                responses = [cached.get((sample.latitude, sample.longitude, mapping.field)) for sample in candidates]
                row, _ = aggregate_metric(
                    region_id, candidates, responses, mapping, self.registry.metrics[metric_id], as_of,
                    allow_partial=True,
                )
                if row.status == "ok":
                    observations[index] = row
        return observations

    async def collect(self, metric_ids: set[str], regions: list[Region]) -> list[Observation]:
        observations = await asyncio.to_thread(self.cached_observations, metric_ids, regions)
        self.wake_worker.set()
        return observations
