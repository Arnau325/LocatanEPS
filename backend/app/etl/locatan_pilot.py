"""Acquire and assess the Locatan observations used by the Spanish pilots."""

import asyncio
import logging
import re
from collections import Counter
from dataclasses import replace
from datetime import date, datetime
from time import monotonic
from typing import Any

from app.domain.models import MetricDefinition, Observation, Region
from app.domain.profiles import Registry
from app.domain.scoring import evaluate, observation_is_valid
from app.etl.collect import FetchReading, PointMapping, aggregate_points, read_fetch
from app.geo.nuts import Sample
from app.providers.locatan import LIVE_ATTEMPT_SECONDS, LocatanClient, LocatanError

COLLECTION_PROFILES = ("factory", "data_center", "theme_park")
BATCH_SIZE = 25
MAX_POINTS = 2_000
COMPARABLE_SLOPE_SOURCES = {
    "Copernicus DEM GLO-30 (AWS open data COG)",
    "ICGC terrain model 2 m (MDT 2 m), WMS",
    "IGN Spain terrain model (MDT) via IDEE WMS",
}
log = logging.getLogger(__name__)
COPERNICUS_VINTAGE = re.compile(r"Copernicus_DSM_\w+ v\d+ \(([^()]+)\)")
QUARTER_VINTAGE = re.compile(r"(\d{4})[ -]?Q([1-4])", re.IGNORECASE)
CLIMATE_PERIOD = re.compile(r"(\d{4})\s*[-–/]\s*(\d{4})")


async def fetch_points(
    client: LocatanClient,
    samples: list[Sample],
    fields: list[str],
    *,
    deadline: float | None = None,
    batch_size: int = BATCH_SIZE,
    attempt_seconds: float = LIVE_ATTEMPT_SECONDS,
) -> list[dict[str, Any] | None]:
    if not client.key:
        raise LocatanError("Añade LOCATAN_API_KEY al archivo .env de la raíz.")

    pending_reason: dict[int, str] = {}
    start = monotonic()
    deadline_at = start + deadline if deadline is not None else None

    def error_reason(exc: LocatanError) -> str:
        if exc.status_code is not None:
            return f"fetch_error_http_{exc.status_code}"
        return exc.reason or "fetch_error_network"

    async def batch(index: int, points: list[Sample]) -> list[dict[str, Any] | None]:
        def on_attempt() -> None:
            pending_reason[index] = "fetch_error_timeout"

        def on_retry(exc: LocatanError) -> None:
            pending_reason[index] = error_reason(exc)

        try:
            response = await client.fetch_batch(
                [{"lat": point.latitude, "lng": point.longitude} for point in points],
                fields,
                deadline_at=deadline_at,
                attempt_seconds=attempt_seconds,
                on_attempt=on_attempt,
                on_retry=on_retry,
            )
        except LocatanError as exc:
            if exc.status_code in (401, 403):
                raise
            return [{"__locatan_error__": error_reason(exc)} for _ in points]
        entries = response.get("results")
        if not isinstance(entries, list):
            return [{"__locatan_error__": "fetch_error_invalid_response"} for _ in points]
        indexed: dict[int, dict[str, Any] | None] = {}
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            index, result = entry.get("index"), entry.get("result")
            if type(index) is not int or not 0 <= index < len(points):
                continue
            indexed[index] = (
                result
                if index not in indexed and entry.get("ok") is True and isinstance(result, dict)
                else {"__locatan_error__": "fetch_error_point"}
            )
            error = entry.get("error")
            status = error.get("http_status") if isinstance(error, dict) else None
            if "__locatan_error__" in indexed[index] and not entry.get("ok") and isinstance(status, int):
                if error.get("code") == "coord_out_of_bounds":
                    indexed[index] = {"fields": {field: {"status": "out_of_coverage"} for field in fields}}
                else:
                    indexed[index] = {"__locatan_error__": f"fetch_error_http_{status}"}
        return [indexed.get(index, {"__locatan_error__": "fetch_error_missing_result"}) for index in range(len(points))]

    groups = [samples[start : start + batch_size] for start in range(0, len(samples), batch_size)]
    if not groups:
        return []
    tasks = [asyncio.create_task(batch(index, group)) for index, group in enumerate(groups)]
    try:
        done, _ = await asyncio.wait(tasks, timeout=deadline, return_when=asyncio.FIRST_EXCEPTION)
        responses = []
        for index, (task, group) in enumerate(zip(tasks, groups, strict=True)):
            if task not in done:
                reason = pending_reason.get(index, "fetch_error_not_sent")
                responses.extend({"__locatan_error__": reason} for _ in group)
            else:
                responses.extend(task.result())
        failures = Counter(
            response["__locatan_error__"] for response in responses
            if response is not None and "__locatan_error__" in response
        )
        if failures:
            log.warning(
                "Locatan fetch_batch lotes=%d puntos=%d duración=%.1fs fallos_por_punto=%s",
                len(groups), len(samples), monotonic() - start, dict(failures),
            )
        return responses
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def point_reading(
    response: dict[str, Any] | None,
    mapping: PointMapping,
    metric: MetricDefinition,
    as_of: date,
) -> tuple[FetchReading, str]:
    failure = FetchReading("failed", None, None, None, None, None, None, None)
    if response is None:
        return failure, "fetch_error"
    fetch_error = response.get("__locatan_error__")
    if isinstance(fetch_error, str):
        return failure, fetch_error
    try:
        reading = read_fetch(
            response, mapping.field, mapping.input_unit, built_up_class=mapping.transformation == "built_up_class",
        )
    except LocatanError:
        return failure, "invalid_response"
    if mapping.field in {"flood_depth_100y_jrc_m", "flood_depth_500y_jrc_m"}:
        # Locatan documents an absent own cell as dry in these two modeled scenarios.
        # This is a binary input for the exposed-area share, never a depth measurement.
        if reading.status == "absent" and reading.source and reading.source_url and reading.dataset_vintage:
            reading = replace(reading, status="ok", value=0.0)
        elif reading.status == "ok" and reading.value is not None and reading.value >= 0:
            reading = replace(reading, value=float(reading.value > 0))
    if reading.status != "ok":
        return reading, reading.status
    vintage = reading.dataset_vintage
    if vintage is None and not mapping.allow_undated:
        return failure, "missing_vintage"
    if vintage is not None:
        if mapping.field == "wind_capacity_factor_pct" and vintage == "GWA v4":
            # Global Wind Atlas 4.0 was published in June 2025.
            vintage = "2025-06"
        if tile := COPERNICUS_VINTAGE.fullmatch(vintage):
            vintage = tile[1]
        if mapping.field == "temp_avg_c" and (
            period := CLIMATE_PERIOD.fullmatch(vintage)
        ):
            if period[1] > period[2]:
                return failure, "invalid_vintage"
            vintage = period[2]
        if quarter := QUARTER_VINTAGE.fullmatch(vintage):
            vintage = f"{quarter[1]}-{(int(quarter[2]) - 1) * 3 + 1:02d}-01"
        try:
            if vintage and len(vintage) > 10:
                vintage = datetime.fromisoformat(vintage).date().isoformat()
            if vintage and len(vintage) == 7:
                vintage = date.fromisoformat(vintage + "-01").isoformat()
            dated = date.fromisoformat(vintage + "-01-01" if vintage and len(vintage) == 4 else vintage or "")
        except ValueError:
            return failure, "invalid_vintage"
        if dated > as_of:
            return failure, "future_dated"
        if as_of.year - dated.year > metric.max_age_years:
            return failure, "stale"
    if not reading.source:
        return failure, "missing_source"
    if not reading.source_url:
        return failure, "missing_source_url"
    if not reading.fetched_at:
        return failure, "missing_fetched_at"
    if (
        reading.value is None
        or reading.value < mapping.point_min
        or (mapping.point_max is not None and reading.value > mapping.point_max)
    ):
        return failure, "invalid_value"
    return replace(reading, dataset_vintage=vintage), "ok"


def aggregate_metric(
    region_id: str,
    samples: list[Sample],
    responses: list[dict[str, Any] | None],
    mapping: PointMapping,
    metric: MetricDefinition,
    as_of: date,
    *,
    allow_partial: bool = False,
) -> tuple[Observation, dict[str, int]]:
    pairs = [point_reading(response, mapping, metric, as_of) for response in responses]
    reasons = Counter(reason for _, reason in pairs)
    readings = [reading for reading, _ in pairs]
    if not samples:
        return Observation(
            region_id=region_id,
            metric_id=metric.id,
            value=None,
            unit=metric.unit,
            status="out_of_coverage",
            provider="locatan",
            source=mapping.field,
            spatial_coverage=0.0,
            quality_flags=["no_samples"],
            method_version="1.0.0",
        ), dict(reasons)
    accepted = [(reading, response) for reading, response in zip(readings, responses, strict=True)
                if reading.status == "ok"]
    comparable_vintages = {
        "slope_deg", "nearest_airport_distance_m", "nearest_substation_distance_m",
        "nearest_major_road_distance_m", "nearest_rail_line_distance_m", "nearest_port_distance_m",
        "flood_depth_100y_jrc_m", "flood_depth_500y_jrc_m",
    }
    if mapping.field in comparable_vintages and accepted and len({reading.source for reading, _ in accepted}) == 1:
        vintages = [reading.dataset_vintage for reading, _ in accepted if reading.dataset_vintage]
        oldest = min(vintages) if len(vintages) == len(accepted) else None
        readings = [
            replace(reading, dataset_vintage=oldest) if reading.status == "ok" else reading
            for reading in readings
        ]
    evidence = {
        (reading.source, reading.dataset_vintage)
        for reading in readings
        if reading.status == "ok"
    }
    mixed_slope = (
        allow_partial and mapping.field == "slope_deg" and len(evidence) > 1
        and {source for source, _ in evidence} <= COMPARABLE_SLOPE_SOURCES
    )
    if len(evidence) > 1 and not mixed_slope:
        reasons["mixed_sources_or_periods"] = reasons.pop("ok")
        return Observation(
            region_id=region_id,
            metric_id=metric.id,
            value=None,
            unit=metric.unit,
            status="insufficient_coverage",
            provider="locatan",
            source=mapping.field,
            spatial_coverage=0.0,
            quality_flags=sorted(key for key in reasons if key != "ok"),
            method_version="1.0.0",
        ), dict(reasons)
    urls = {reading.source_url for reading in readings if reading.status == "ok" and reading.source_url}
    if len(urls) > 1 and not mixed_slope:
        # A single dataset can link to a different feature at each point. The report retains all links.
        representative = min(urls)
        readings = [
            replace(reading, source_url=representative) if reading.status == "ok" else reading
            for reading in readings
        ]
    row = aggregate_points(
        region_id, metric.id, mapping, list(zip(samples, readings, strict=True)),
        allow_partial=allow_partial and metric.min_spatial_coverage == mapping.min_spatial_coverage,
        allow_mixed_sources=mixed_slope,
    )
    if len(urls) > 1:
        row.quality_flags.append("multiple_source_links")
    if mixed_slope:
        row.quality_flags.append("mixed_elevation_models")
    if row.status == "ok" and not row.dataset_vintage:
        row.quality_flags.append("undated_static_source")
    if row.status == "ok" and not observation_is_valid(row, metric, as_of):
        row = row.model_copy(update={"status": "failed", "value": None})
        reasons["invalid"] += reasons.pop("ok")
    if set(reasons) == {"stale"}:
        row = row.model_copy(update={"status": "stale"})
    if set(reasons) == {"out_of_coverage", "licence_restricted"}:
        row = row.model_copy(update={"status": "licence_restricted"})
    if row.status == "out_of_coverage" and set(reasons) == {"out_of_coverage"}:
        row.quality_flags.append("outside_sample_coverage")
    row.quality_flags.extend(sorted(reason for reason in reasons if reason != "ok"))
    return row, dict(reasons)


def pilot_coverage(
    registry: Registry,
    regions: tuple[Region, ...],
    observations: list[Observation],
    profiles: tuple[str, ...],
    as_of: date,
) -> dict[str, Any]:
    return {
        profile_id: [
            {
                "region_id": result.region_id,
                "data_coverage": result.data_coverage,
                "eligible": result.score is not None,
                "missing_metrics": [
                    {
                        "metric_id": metric.metric_id,
                        "status": metric.status,
                        "quality_flags": metric.quality_flags,
                    }
                    for metric in result.metrics
                    if metric.metric_id in result.missing_metrics
                ],
            }
            for result in evaluate(
                regions, observations, registry.profiles[profile_id], registry.metrics, as_of=as_of
            )
        ]
        for profile_id in profiles
    }
