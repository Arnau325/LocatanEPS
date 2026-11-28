"""Genera la demostración reproducible de UE-27 + Noruega con límites esquemáticos e indicadores ficticios.

Los insumos están en `scripts/assets` (ver `scripts/fixture_assets.py`): una semilla por región NUTS 2
y contornos de país de Natural Earth. Cada región se aproxima con la celda de Voronoi de su semilla
recortada al contorno del país, por lo que los límites son esquemáticos y no oficiales.
"""

import csv
import hashlib
import json
from pathlib import Path

from app.domain.profiles import load_registry
from shapely import set_precision, voronoi_polygons
from shapely.geometry import MultiPoint, MultiPolygon, Point, Polygon, box, mapping, shape
from shapely.geometry.base import BaseGeometry

PROJECT_DIR = Path(__file__).resolve().parents[1]
OUTPUT = PROJECT_DIR / "contracts/fixtures"
ASSETS = PROJECT_DIR / "scripts/assets"
GEOGRAPHY_VERSION = "2024"
PRECISION_DEG = 0.001
# Una semilla a menos de esta distancia de la costa simplificada se considera en tierra.
COAST_SNAP_DEG = 0.05
# Regiones diminutas o separadas del contorno simplificado (p. ej., Ceuta y Melilla).
POINT_RADIUS_DEG = 0.08

MISSING = {
    "ES11": {"tourism_nights_year"},
    "ES43": {"tertiary_education_pct"},
    "ES63": {"flood_exposure_pct", "substation_distance_km"},
    "ES64": {"population_0_19"},
    "ES70": {"broadband_coverage_pct"},
    "FI20": {"tourism_nights_year"},
    "FRY3": {"broadband_coverage_pct", "substation_distance_km"},
    "PT20": {"road_access_distance_km"},
}
# Regiones sin indicadores en la demo para mostrar el estado de datos insuficientes.
UNMEASURED = {"NO0B"}


def write_json(path: Path, content: object, *, compact: bool = False) -> None:
    lines = json.dumps(
        content,
        ensure_ascii=False,
        indent=None if compact else 2,
        separators=(",", ":") if compact else None,
    )
    path.write_text(lines + "\n", encoding="utf-8")


def read_seeds() -> list[dict]:
    with (ASSETS / "nuts2_2024_seeds.csv").open(encoding="utf-8", newline="") as handle:
        return [
            {**row, "point": Point(float(row["longitude"]), float(row["latitude"]))}
            for row in csv.DictReader(handle)
        ]


def read_outlines() -> dict[str, BaseGeometry]:
    document = json.loads((ASSETS / "country_outlines.geojson").read_text(encoding="utf-8"))
    return {item["properties"]["country_code"]: shape(item["geometry"]) for item in document["features"]}


def polygons(geom: BaseGeometry) -> list[Polygon]:
    if isinstance(geom, Polygon):
        return [] if geom.is_empty else [geom]
    return [part for item in getattr(geom, "geoms", []) for part in polygons(item)]


def country_regions(outline: BaseGeometry, seeds: list[dict]) -> dict[str, BaseGeometry]:
    """Reparte cada masa de tierra entre las semillas que contiene; las islas sin semilla van a la más cercana."""
    land = polygons(outline)
    home: dict[str, int] = {}
    for seed in seeds:
        distances = [part.distance(seed["point"]) for part in land]
        nearest = min(range(len(land)), key=distances.__getitem__)
        if distances[nearest] <= COAST_SNAP_DEG:
            home[seed["region_id"]] = nearest
    on_land = [seed for seed in seeds if seed["region_id"] in home]
    pieces: dict[str, list[Polygon]] = {seed["region_id"]: [] for seed in seeds}
    for index, part in enumerate(land):
        inside = [seed for seed in on_land if home[seed["region_id"]] == index]
        if not inside:
            owner = min(on_land, key=lambda seed: part.distance(seed["point"]))
            pieces[owner["region_id"]].append(part)
            continue
        if len(inside) == 1:
            pieces[inside[0]["region_id"]].append(part)
            continue
        points = [seed["point"] for seed in inside]
        frame = box(*MultiPoint(points).union(part).bounds).buffer(1)
        cells = voronoi_polygons(MultiPoint(points), extend_to=frame)
        for seed in inside:
            cell = next(cell for cell in cells.geoms if cell.covers(seed["point"]))
            pieces[seed["region_id"]].extend(polygons(cell.intersection(part)))
    shapes = {}
    for seed in seeds:
        parts = pieces[seed["region_id"]] or [seed["point"].buffer(POINT_RADIUS_DEG, quad_segs=2)]
        geom = set_precision(MultiPolygon(parts) if len(parts) > 1 else parts[0], PRECISION_DEG)
        geom = MultiPolygon(polygons(geom)) if len(polygons(geom)) > 1 else polygons(geom)[0]
        if geom.is_empty or not geom.is_valid:
            raise ValueError(f"Geometría esquemática inválida para {seed['region_id']}.")
        shapes[seed["region_id"]] = geom
    return shapes


def geometries(seeds: list[dict]) -> dict[str, BaseGeometry]:
    outlines = read_outlines()
    shapes: dict[str, BaseGeometry] = {}
    for country, outline in sorted(outlines.items()):
        shapes.update(country_regions(outline, [seed for seed in seeds if seed["country_code"] == country]))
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
        region_id, name, country = seed["region_id"], seed["name"], seed["country_code"]
        regions.append(
            {
                "id": region_id,
                "name": name,
                "country_code": country,
                "level": 2,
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
                "properties": {"region_id": region_id, "name": name, "country_code": country},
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
