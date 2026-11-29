"""Build immutable Parquet snapshots, validate their contents and publish atomically."""

import hashlib
import json
import tempfile
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

try:
    from fcntl import LOCK_EX, flock
except ImportError:  # pragma: no cover - Windows fallback
    LOCK_EX = 0
    flock = None
    import msvcrt

import pyarrow as pa
import pyarrow.parquet as pq
from shapely.geometry import shape

from app.domain.models import Observation, Region
from app.domain.profiles import Registry
from app.domain.scoring import DEFAULT_MIN_COVERAGE, observation_is_valid
from app.geo.nuts import GEOGRAPHY_SOURCE, write_json
from app.infrastructure.repositories import CHECKED_FILES, file_digest, validate_content
from app.ports.snapshots import Snapshot, SnapshotManifest


@contextmanager
def _exclusive_lock(lock_path: Path) -> Iterator[None]:
    with lock_path.open("a+") as lock:
        if flock is not None:
            flock(lock, LOCK_EX)
            yield
        else:  # pragma: no cover - Windows fallback
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def prepare_coverage(
    regions: tuple[Region, ...],
    observations: tuple[Observation, ...],
    registry: Registry,
    mode: Literal["fixture", "real"],
    as_of: date,
) -> dict[str, Any]:
    observed = {(row.region_id, row.metric_id): row for row in observations}
    country_regions: dict[str, list[Region]] = defaultdict(list)
    for region in regions:
        country_regions[region.country_code].append(region)
    profile_coverage = []
    for country, candidates in sorted(country_regions.items()):
        for profile in registry.profiles.values():
            total_weight = sum(criterion.weight for criterion in profile.criteria)
            eligible = 0
            coverage = 0.0
            for region in candidates:
                weighted_evidence = 0.0
                material_locatan = False
                for criterion in profile.criteria:
                    row = observed.get((region.id, criterion.metric_id))
                    if criterion.weight > 0 and observation_is_valid(
                        row,
                        registry.metrics[criterion.metric_id],
                        as_of,
                    ):
                        weighted_evidence += criterion.weight
                        material_locatan |= bool(row and row.provider == "locatan")
                completeness = weighted_evidence / total_weight
                coverage += completeness
                if completeness + 1e-10 >= DEFAULT_MIN_COVERAGE and (mode == "fixture" or material_locatan):
                    eligible += 1
            profile_coverage.append(
                {
                    "country": country,
                    "profile_id": profile.id,
                    "region_count": len(candidates),
                    "eligible_regions": eligible,
                    "mean_coverage": coverage / len(candidates),
                }
            )
    return {"threshold": DEFAULT_MIN_COVERAGE, "by_country_and_profile": profile_coverage}


def validate_values(
    geometry: dict[str, Any],
    observations: tuple[Observation, ...],
    registry: Registry,
    mode: Literal["fixture", "real"],
    as_of: date,
) -> None:
    if mode == "real" and geometry.get("geography_source") != GEOGRAPHY_SOURCE:
        raise ValueError("Un snapshot real requiere límites oficiales de GISCO preparados localmente.")
    for item in geometry["features"]:
        polygon = shape(item["geometry"])
        if polygon.is_empty or not polygon.is_valid:
            raise ValueError("El snapshot contiene una geometría inválida o vacía.")
    for observation in observations:
        definition = registry.metrics.get(observation.metric_id)
        if definition is None or definition.unit != observation.unit:
            raise ValueError(f"Unidad o métrica desconocida para {observation.metric_id}.")
        if observation.status != "ok":
            if observation.value is not None:
                raise ValueError("Las observaciones desconocidas deben tener valor nulo.")
            continue
        if not observation_is_valid(observation, definition, as_of):
            raise ValueError(f"Valor, cobertura o fecha inválidos para {observation.metric_id}.")
        if mode == "real" and not (
            observation.source_url
            and observation.dataset_vintage
            and observation.fetched_at
        ):
            raise ValueError(f"Falta trazabilidad para {observation.metric_id}.")


def point_snapshot(data_dir: Path, pointer: str, snapshot_id: str) -> None:
    with tempfile.TemporaryDirectory(prefix=".publish-", dir=data_dir) as staging:
        source = Path(staging) / pointer
        write_json(source, {"snapshot_id": snapshot_id})
        source.replace(data_dir / pointer)


def build_snapshot(
    *,
    data_dir: Path,
    geometry: dict[str, Any],
    regions: tuple[Region, ...],
    observations: tuple[Observation, ...],
    registry: Registry,
    mode: Literal["fixture", "real"],
    publish: bool = False,
    diagnostic: bool = False,
) -> SnapshotManifest:
    now = datetime.now(UTC)
    validate_values(geometry, observations, registry, mode, now.date())
    coverage = prepare_coverage(regions, observations, registry, mode, now.date())
    has_ranking = any(item["eligible_regions"] for item in coverage["by_country_and_profile"])
    if publish and mode == "fixture" and not has_ranking:
        raise ValueError("La cobertura es insuficiente para publicar un perfil en este snapshot.")
    if mode == "real" and not observations:
        raise ValueError("El snapshot real necesita observaciones.")
    payload = json.dumps(
        {
            "geometry": geometry,
            "regions": [region.model_dump(mode="json") for region in regions],
            "observations": [observation.model_dump(mode="json") for observation in observations],
            "registry": registry.version,
            "profiles": [profile.model_dump(mode="json") for _, profile in sorted(registry.profiles.items())],
            "mode": mode,
            "as_of": now.date().isoformat(),
        },
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
    )
    snapshot_id = f"{mode}-{hashlib.sha256(payload.encode()).hexdigest()[:16]}"
    manifest = SnapshotManifest(
        snapshot_id=snapshot_id,
        created_at=now,
        geography_version=geometry["geography_version"],
        metric_registry_version=registry.version,
        data_mode=mode,
        providers=sorted({row.provider for row in observations}),
        region_count=len(regions),
        attribution=geometry["attribution"],
        geography_source=geometry["geography_source"],
    )
    validate_content(Snapshot(manifest, regions, observations, geometry))
    data_dir.mkdir(parents=True, exist_ok=True)
    destination = data_dir / snapshot_id
    with tempfile.TemporaryDirectory(prefix=".snapshot-", dir=data_dir) as staging:
        directory = Path(staging) / snapshot_id
        directory.mkdir()
        pq.write_table(
            pa.Table.from_pylist([region.model_dump() for region in regions]),
            directory / "regions.parquet",
        )
        pq.write_table(
            pa.Table.from_pylist([observation.model_dump() for observation in observations]),
            directory / "observations.parquet",
        )
        write_json(directory / "geometry.geojson", geometry)
        write_json(directory / "coverage_report.json", coverage)
        write_json(
            directory / "qa_report.json",
            {
                "passed": True,
                "regions": len(regions),
                "observations": len(observations),
                "data_mode": mode,
                "validated_at": now.isoformat(),
            },
        )
        manifest.checksums.update({name: file_digest(directory / name) for name in sorted(CHECKED_FILES)})
        write_json(directory / "manifest.json", manifest.model_dump(mode="json"))
        try:
            directory.rename(destination)
        except OSError:
            # A retry or concurrent build of the same content preserves the immutable artifact.
            if not destination.is_dir():
                raise
            manifest = SnapshotManifest.model_validate_json(
                (destination / "manifest.json").read_text(encoding="utf-8"),
            )
            if manifest.snapshot_id != snapshot_id or any(
                file_digest(destination / name) != manifest.checksums.get(name) for name in CHECKED_FILES
            ):
                raise ValueError("El snapshot existente está incompleto o corrupto.") from None
    if publish:
        pointer = "current.json" if mode == "real" else "fixture-current.json"
        with _exclusive_lock(data_dir / f".{pointer}.lock"):
            if has_ranking or (diagnostic and mode == "real" and not (data_dir / pointer).exists()):
                point_snapshot(data_dir, pointer, snapshot_id)
    return manifest
