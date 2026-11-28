"""Genera la demostración reproducible de UE-27 + Noruega (NUTS 2 y NUTS 3) con límites esquemáticos.

Los insumos están en `scripts/assets` (ver `scripts/fixture_assets.py`): semillas oficiales NUTS 2 y NUTS 3
y contornos de país de Natural Earth. Primero se reparte cada país entre sus regiones NUTS 2 mediante Voronoi y,
a continuación, cada polígono NUTS 2 se subdivide exactamente entre sus provincias/subregiones hijas NUTS 3.
"""

import csv
import hashlib
import json
from pathlib import Path

from app.domain.profiles import load_registry
from shapely import set_precision, voronoi_polygons
from shapely.geometry import (
    MultiPoint,
    MultiPolygon,
    Point,
    Polygon,
    box,
    mapping,
    shape,
)
from shapely.geometry.base import BaseGeometry
from shapely.ops import nearest_points

PROJECT_DIR = Path(__file__).resolve().parents[1]
OUTPUT = PROJECT_DIR / "contracts/fixtures"
ASSETS = PROJECT_DIR / "scripts/assets"
GEOGRAPHY_VERSION = "2024"
PRECISION_DEG = 0.001
COAST_SNAP_DEG = 0.05
POINT_RADIUS_DEG = {2: 0.08, 3: 0.04}

MISSING = {
    "ES11": {"tourism_nights_year"},
    "ES111": {"tourism_nights_year"},
    "ES43": {"tertiary_education_pct"},
    "ES431": {"tertiary_education_pct"},
    "ES63": {"flood_exposure_pct", "substation_distance_km"},
    "ES630": {"flood_exposure_pct", "substation_distance_km"},
    "ES64": {"population_0_19"},
    "ES640": {"population_0_19"},
    "ES70": {"broadband_coverage_pct"},
    "ES709": {"broadband_coverage_pct"},
    "FI20": {"tourism_nights_year"},
    "FI200": {"tourism_nights_year"},
    "FRY3": {"broadband_coverage_pct", "substation_distance_km"},
    "FRY30": {"broadband_coverage_pct", "substation_distance_km"},
    "PT20": {"road_access_distance_km"},
    "PT200": {"road_access_distance_km"},
}
UNMEASURED = {"NO0B", "NO0B1", "NO0B2"}


def write_json(path: Path, content: object, *, compact: bool = False) -> None:
    lines = json.dumps(
        content,
        ensure_ascii=False,
        indent=None if compact else 2,
        separators=(",", ":") if compact else None,
    )
    path.write_text(lines + "\n", encoding="utf-8")


def read_seeds() -> list[dict]:
    with (ASSETS / "nuts_2024_seeds.csv").open(encoding="utf-8", newline="") as handle:
        return [
            {
                **row,
                "level": int(row["level"]),
                "point": Point(float(row["longitude"]), float(row["latitude"])),
            }
            for row in csv.DictReader(handle)
        ]


def read_outlines() -> dict[str, BaseGeometry]:
    document = json.loads((ASSETS / "country_outlines.geojson").read_text(encoding="utf-8"))
    return {item["properties"]["country_code"]: shape(item["geometry"]) for item in document["features"]}


def polygons(geom: BaseGeometry) -> list[Polygon]:
    if isinstance(geom, Polygon):
        return [] if geom.is_empty else [geom]
    return [part for item in getattr(geom, "geoms", []) for part in polygons(item)]


def anchor_inside(part: Polygon, target: Point, used: list[Point]) -> Point:
    candidate = target
    if not part.covers(candidate):
        eroded = part.buffer(-0.004)
        surface = eroded if not eroded.is_empty else part
        snapped = nearest_points(surface, target)[0]
        inner = part.representative_point()
        candidate = Point(snapped.x * 0.92 + inner.x * 0.08, snapped.y * 0.92 + inner.y * 0.08)
        if not part.covers(candidate):
            candidate = inner
    offset = 0
    while any(candidate.distance(other) < 1e-4 for other in used):
        offset += 1
        angle = offset * 2.39996
        candidate = Point(candidate.x + 0.0004 * (offset % 5 + 1) * (1 if offset % 2 else -1), candidate.y + 0.0003 * (angle % 3 - 1))
        if not part.covers(candidate):
            candidate = part.representative_point()
            break
    used.append(candidate)
    return candidate


def partition_geometry(
    container: BaseGeometry,
    seeds: list[dict],
    level: int,
    *,
    snap_all_to_land: bool = False,
) -> dict[str, BaseGeometry]:
    """Reparte cada polígono de `container` entre sus semillas asignadas."""
    if len(seeds) == 1 and snap_all_to_land:
        return {seeds[0]["region_id"]: container}
    land = polygons(container)
    home: dict[str, int] = {}
    for seed in seeds:
        distances = [part.distance(seed["point"]) for part in land]
        nearest = min(range(len(land)), key=distances.__getitem__)
        if snap_all_to_land or distances[nearest] <= COAST_SNAP_DEG:
            home[seed["region_id"]] = nearest
    on_land = [seed for seed in seeds if seed["region_id"] in home]
    pieces: dict[str, list[Polygon]] = {seed["region_id"]: [] for seed in seeds}
    for index, part in enumerate(land):
        inside = [seed for seed in on_land if home[seed["region_id"]] == index]
        if not inside:
            if on_land:
                owner = min(on_land, key=lambda seed: part.distance(seed["point"]))
                pieces[owner["region_id"]].append(part)
            continue
        if len(inside) == 1:
            pieces[inside[0]["region_id"]].append(part)
            continue
        used: list[Point] = []
        anchors = {
            seed["region_id"]: anchor_inside(part, seed["point"], used) if snap_all_to_land else seed["point"]
            for seed in inside
        }
        points = list(anchors.values())
        frame = box(*MultiPoint(points).union(part).bounds).buffer(1)
        cells = voronoi_polygons(MultiPoint(points), extend_to=frame)
        for seed in inside:
            anchor = anchors[seed["region_id"]]
            cell = next(
                (candidate for candidate in cells.geoms if candidate.covers(anchor)),
                min(cells.geoms, key=lambda candidate: candidate.distance(anchor)),
            )
            pieces[seed["region_id"]].extend(polygons(cell.intersection(part)))
    radius = POINT_RADIUS_DEG[level]
    shapes = {}
    for seed in seeds:
        fallback = seed["point"].buffer(radius, quad_segs=2)
        parts = pieces[seed["region_id"]] or [fallback]
        geom = set_precision(MultiPolygon(parts) if len(parts) > 1 else parts[0], PRECISION_DEG)
        valid = polygons(geom) or polygons(set_precision(fallback, PRECISION_DEG))
        geom = MultiPolygon(valid) if len(valid) > 1 else valid[0]
        if geom.is_empty or not geom.is_valid:
            raise ValueError(f"Geometría esquemática inválida para {seed['region_id']}.")
        shapes[seed["region_id"]] = geom
    return shapes


def geometries(seeds: list[dict]) -> dict[str, BaseGeometry]:
    outlines = read_outlines()
    shapes: dict[str, BaseGeometry] = {}
    seeds_l2 = [seed for seed in seeds if seed["level"] == 2]
    seeds_l3 = [seed for seed in seeds if seed["level"] == 3]
    for country, outline in sorted(outlines.items()):
        country_l2 = [seed for seed in seeds_l2 if seed["country_code"] == country]
        l2_shapes = partition_geometry(outline, country_l2, 2)
        shapes.update(l2_shapes)
        for parent in country_l2:
            parent_id = parent["region_id"]
            children = [seed for seed in seeds_l3 if seed["region_id"][:4] == parent_id]
            shapes.update(partition_geometry(l2_shapes[parent_id], children, 3, snap_all_to_land=True))
    if shapes.keys() != {seed["region_id"] for seed in seeds}:
        raise ValueError("Las semillas y los contornos de país no coinciden.")
    return shapes


def main() -> None:
    seeds = read_seeds()
    shapes = geometries(seeds)
    registry = load_registry(PROJECT_DIR / "config")
    features = []
    regions = []
    observations = []
    for seed in seeds:
        region_id = seed["region_id"]
        name = seed["name"]
        country = seed["country_code"]
        level = seed["level"]
        regions.append(
            {
                "id": region_id,
                "name": name,
                "country_code": country,
                "level": level,
                "parent_id": region_id[:-1],
                "geography_version": GEOGRAPHY_VERSION,
                "area_km2": None,
                "geometry_ref": region_id,
            }
        )
        features.append(
            {
                "type": "Feature",
                "id": region_id,
                "properties": {
                    "region_id": region_id,
                    "name": name,
                    "country_code": country,
                    "level": level,
                },
                "geometry": mapping(shapes[region_id]),
            }
        )
        for metric_id, metric in registry.metrics.items():
            if metric.scope == "site":
                continue
            digest = hashlib.sha256(f"siteoptima-v1:{region_id}:{metric_id}".encode()).digest()
            fraction = 0.04 + 0.92 * (int.from_bytes(digest[:4]) / (2**32 - 1))
            unknown = region_id in UNMEASURED or metric_id in MISSING.get(region_id, set())
            value = (
                None
                if unknown
                else round(metric.utility_min + fraction * (metric.utility_max - metric.utility_min), 3)
            )
            observation = {
                "region_id": region_id,
                "metric_id": metric_id,
                "value": value,
                "unit": metric.unit,
                "status": "absent" if unknown else "ok",
                "provider": "fixture",
                "source": "Datos sintéticos de SiteOptima",
                "quality_flags": ["synthetic"],
                "method_version": "1.0.0",
            }
            if not unknown:
                observation["spatial_coverage"] = 0.95
            observations.append(observation)
    write_json(
        OUTPUT / "regions.geojson",
        {
            "type": "FeatureCollection",
            "features": features,
            "geography_version": GEOGRAPHY_VERSION,
            "attribution": "Límites esquemáticos de demostración · Contornos: Natural Earth",
            "geography_source": "synthetic_fixture",
        },
        compact=True,
    )
    write_json(OUTPUT / "regions.json", regions)
    write_json(OUTPUT / "observations.json", observations, compact=True)


if __name__ == "__main__":
    main()
