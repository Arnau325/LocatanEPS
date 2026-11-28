"""Bounded, offline collection and normalization of a verified point field."""

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from math import atan, degrees, fsum, isfinite
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel

from app.domain.models import MIN_PARTIAL_SPATIAL_COVERAGE, Observation
from app.geo.nuts import Sample
from app.providers.locatan import LocatanClient, LocatanError

FetchStatus = Literal["ok", "absent", "out_of_coverage", "licence_restricted", "failed"]
ELEVATION_FIELD = "elevation_m"
PILOT_COORDINATES = (41.4036, 2.1744)


class PointMapping(BaseModel):
    field: str
    input_unit: str | None
    output_unit: str
    transformation: Literal[
        "positive_depth", "low_slope", "metres_to_km", "boolean_share", "identity", "built_up_class",
    ]
    aggregation: Literal["weighted_median", "proportion_weighted_by_land_area"]
    min_spatial_coverage: float
    point_min: float = 0
    point_max: float | None = None
    quality_flag: str | None = None
    coverage_prefixes: tuple[str, ...] = ()
    allow_undated: bool = False


def load_point_mapping(path: Path) -> dict[str, PointMapping]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {
        metric: PointMapping.model_validate(entry)
        for metric, entry in data["metrics"].items()
        if entry.get("operation") == "fetch" and entry.get("status") == "catalogue_verified"
    }


def load_locatan_mapping(directory: Path) -> dict[str, PointMapping]:
    mappings = load_point_mapping(directory / "locatan.yaml")
    extension = directory / "locatan_extended.yaml"
    if extension.is_file():
        mappings.update(load_point_mapping(extension))
        settings = yaml.safe_load(extension.read_text(encoding="utf-8"))
        coverage = settings.get("field_coverage", {})
        allow_undated = set(settings.get("allow_undated_fields", ()))
        mappings = {
            metric: mapping.model_copy(update={
                "coverage_prefixes": tuple(coverage.get(mapping.field, ())),
                "allow_undated": mapping.field in allow_undated,
            })
            for metric, mapping in mappings.items()
        }
    return mappings


@dataclass(frozen=True)
class FetchReading:
    status: FetchStatus
    value: float | None
    unit: str | None
    source: str | None
    source_url: str | None
    licence: str | None
    dataset_vintage: str | None
    fetched_at: datetime | None
    attribution: str | None = None


def optional_string(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def read_fetch(
    payload: dict[str, Any], field: str, unit: str | None, *, built_up_class: bool = False,
) -> FetchReading:
    fields = payload.get("fields")
    if not isinstance(fields, dict):
        raise LocatanError("Fetch no devolvió el objeto fields documentado.")
    return read_measurement(
        fields.get(field, {"status": "absent"}), payload.get("fetched_at"), unit, built_up_class=built_up_class,
    )


def read_measurement(
    data: Any, fetched: Any, unit: str | None, *, built_up_class: bool = False,
) -> FetchReading:
    if not isinstance(data, dict):
        raise LocatanError("Fetch devolvió una medición incompatible.")
    status = data.get("status")
    if status not in {"ok", "absent", "out_of_coverage", "licence_restricted", "failed"}:
        raise LocatanError("Fetch devolvió un estado de medición desconocido.")
    value = data.get("value")
    if status == "ok" and built_up_class:
        if value in ("built_up", "tree_cover", "shrubland", "grassland", "cropland",
                     "wetland", "water", "bare", "snow_ice"):
            value = value == "built_up"
        elif value == "unclassified":
            value = None
    if status == "ok" and value is None:
        status = "absent"
    if status == "ok":
        typed = isinstance(value, bool) if unit is None else (
            isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)
        )
        if data.get("unit") != unit or not typed:
            raise LocatanError("Fetch devolvió un valor o una unidad incompatible.")
    try:
        timestamp = datetime.fromisoformat(fetched) if isinstance(fetched, str) else None
        if timestamp is not None and timestamp.tzinfo is None:
            timestamp = None
    except ValueError:
        timestamp = None
    return FetchReading(
        status=status,
        value=float(value) if status == "ok" else None,
        unit=optional_string(data.get("unit")),
        source=optional_string(data.get("source")),
        source_url=optional_string(data.get("source_url")),
        licence=optional_string(data.get("licence")),
        dataset_vintage=optional_string(data.get("dataset_vintage")),
        fetched_at=timestamp,
        attribution=optional_string(data.get("attribution")),
    )


def catalog_keys(catalog: dict[str, Any]) -> set[str]:
    if not isinstance(catalog.get("fields"), list):
        raise LocatanError("El catálogo público no devolvió el objeto fields documentado.")
    return {
        item["key"]
        for item in catalog["fields"]
        if isinstance(item, dict) and isinstance(item.get("key"), str)
    }


def reading_summary(reading: FetchReading) -> dict[str, Any]:
    return {key: value for key, value in asdict(reading).items() if key not in {"value", "fetched_at"}}


async def pilot(
    client: LocatanClient,
    mapping: dict[str, PointMapping],
    *,
    proximity: bool = False,
) -> dict[str, Any]:
    if client.dry_run:
        return {
            "dry_run": True,
            "cost_cap_eur_cents": 0,
            "operations": ["POST /v1/fetch", "GET /v1/catalog?kind=sets", "POST /v1/proximity"]
            + (["GET /v1/coverage/country"] if proximity else []),
        }
    fetch_field = ELEVATION_FIELD
    latitude, longitude = PILOT_COORDINATES
    response = await client.fetch(latitude, longitude, [fetch_field])
    coverage = await client.coverage("ES")
    measurements = {
        fetch_field: reading_summary(read_fetch(response, fetch_field, "m")),
    }
    result: dict[str, Any] = {
        "country": "ES",
        "fetched_at": optional_string(response.get("fetched_at")),
        "cost_cap_eur_cents": 0,
        "measurements": measurements,
        "configured_search_grains": coverage.get("area_search_grains"),
        "proximity": {},
    }

    sets = await client.proximity_sets()
    if not isinstance(sets.get("sets"), list):
        raise LocatanError("El catálogo de proximidad devolvió una respuesta incompatible.")
    available_sets = {
        item.get("key"): item
        for item in sets["sets"]
        if isinstance(item, dict) and isinstance(item.get("key"), str)
    }
    requested_sets = {
        "airport_distance_km": "@airports",
        "substation_distance_km": "@substations",
    }

    for metric_id, set_id in requested_sets.items():
        feature_set = available_sets.get(set_id)
        if feature_set is None:
            result["proximity"][metric_id] = {"set": set_id, "status": "unavailable"}
            continue
        nearby = await client.proximity(latitude, longitude, set_id)
        matches = nearby.get("results", [])
        failures = nearby.get("partial_failures", [])
        if not isinstance(matches, list) or not isinstance(failures, list):
            raise LocatanError("Proximity devolvió una respuesta incompatible.")
        match = matches[0] if matches and isinstance(matches[0], dict) else None
        if match is not None:
            distance = match.get("distance_m")
            if not isinstance(distance, dict):
                distance = {**match, "value": distance, "status": match.get("status", "ok"), "unit": match.get("unit", "m")}
            reading = read_measurement(distance, nearby.get("fetched_at"), "m")
            measurement = reading_summary(reading)
            measurement["value"] = reading.value / 1000 if reading.value is not None else None
            measurement["unit"] = "km"
        else:
            measurement = {"status": "out_of_coverage", "value": None, "unit": "km"}
        result["proximity"][metric_id] = {
            "set": set_id,
            **measurement,
            "partial_failures": [failure.get("code") for failure in failures if isinstance(failure, dict)],
        }

    return result


def weighted_median(values_and_areas: list[tuple[float, float]], covered_area: float) -> float:
    running_area = 0.0
    for value, area in sorted(values_and_areas):
        running_area += area
        if running_area >= covered_area / 2:
            return value
    raise ValueError("La mediana requiere superficie observada.")


def aggregate_points(
    region_id: str,
    metric_id: str,
    mapping: PointMapping,
    samples: Sequence[tuple[Sample, FetchReading]],
    *,
    allow_partial: bool = False,
    allow_mixed_sources: bool = False,
) -> Observation:
    total = fsum(sample.area_km2 for sample, _ in samples)
    if total <= 0:
        raise ValueError("No hay muestras de superficie terrestre.")
    for _, reading in samples:
        if reading.status == "ok" and (
            not reading.source
            or not reading.source_url
            or (not reading.dataset_vintage and not mapping.allow_undated)
        ):
            raise LocatanError("Un dato del piloto carece de fuente, enlace o fecha de origen.")
    for _, reading in samples:
        if reading.value is not None and reading.value < mapping.point_min:
            raise LocatanError("Fetch devolvió un valor inferior al mínimo del indicador.")
    usable = [
        (sample, reading)
        for sample, reading in samples
        if reading.status == "ok"
        and reading.value is not None
        and (mapping.point_max is None or reading.value <= mapping.point_max)
    ]
    covered_area = fsum(sample.area_km2 for sample, _ in usable)
    coverage = min(1.0, covered_area / total)
    evidence = {
        (reading.source, reading.dataset_vintage)
        for _, reading in usable
    }
    if len(evidence) > 1 and not allow_mixed_sources:
        raise LocatanError("El piloto mezcla fuentes o periodos en una misma región.")
    sources = sorted({source for source, _ in evidence if source})
    source = " · ".join(sources) or mapping.field
    vintage = min(value for _, value in evidence if value) if evidence and all(
        value for _, value in evidence
    ) else None
    source_urls = sorted({reading.source_url for _, reading in usable if reading.source_url})
    licences = sorted({reading.licence for _, reading in usable if reading.licence})
    attributions = sorted({reading.attribution for _, reading in usable if reading.attribution})
    partial = allow_partial and MIN_PARTIAL_SPATIAL_COVERAGE <= coverage < mapping.min_spatial_coverage
    status = "ok" if partial or coverage >= mapping.min_spatial_coverage else "insufficient_coverage"
    if not usable and len({reading.status for _, reading in samples}) == 1 and samples[0][1].status != "ok":
        status = samples[0][1].status
    value = None
    if status == "ok":
        values_and_areas = [
            (reading.value, sample.area_km2) for sample, reading in usable if reading.value is not None
        ]
        if mapping.aggregation == "weighted_median":
            value = weighted_median(values_and_areas, covered_area)
            if mapping.transformation == "metres_to_km":
                value /= 1000
        else:
            is_favourable = (
                (lambda value: value <= degrees(atan(0.05)))
                if mapping.transformation == "low_slope"
                else (lambda value: value > 0)
            )
            value = 100 * min(
                1.0, fsum(area for raw, area in values_and_areas if is_favourable(raw)) / covered_area,
            )
    fetched_times = [reading.fetched_at for _, reading in usable if reading.fetched_at is not None]
    return Observation(
        region_id=region_id,
        metric_id=metric_id,
        value=value,
        unit=mapping.output_unit,
        status=status,
        provider="locatan",
        source=source,
        source_url=source_urls[0] if source_urls and (not allow_mixed_sources or len(source_urls) == 1) else None,
        licence="; ".join(licences) or None,
        attribution=" · ".join(attributions) or None,
        dataset_vintage=vintage,
        fetched_at=max(fetched_times) if fetched_times else datetime.now(UTC),
        spatial_coverage=coverage,
        quality_flags=[
            "grid_pilot", mapping.transformation,
            *(["partial_spatial_evidence"] if partial else []),
            *([mapping.quality_flag] if mapping.quality_flag else []),
        ],
        method_version="1.0.0",
    )
