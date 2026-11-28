"""Genera una demostración reproducible con límites esquemáticos e indicadores ficticios."""

import hashlib
import json
from pathlib import Path

from app.domain.profiles import load_registry
from shapely import voronoi_polygons
from shapely.geometry import MultiPoint, MultiPolygon, Point, Polygon, mapping

PROJECT_DIR = Path(__file__).resolve().parents[1]
OUTPUT = PROJECT_DIR / "contracts/fixtures"

# Puntos y contorno hechos para la demo. Los polígonos generados son esquemáticos.
REGIONS = {
    "ES11": ("Galicia", (-8.2, 42.9)),
    "ES12": ("Principado de Asturias", (-5.9, 43.3)),
    "ES13": ("Cantabria", (-4.0, 43.1)),
    "ES21": ("País Vasco", (-2.6, 43.1)),
    "ES22": ("Comunidad Foral de Navarra", (-1.5, 42.8)),
    "ES23": ("La Rioja", (-2.4, 42.2)),
    "ES24": ("Aragón", (-0.8, 41.3)),
    "ES30": ("Comunidad de Madrid", (-3.7, 40.4)),
    "ES41": ("Castilla y León", (-4.8, 41.7)),
    "ES42": ("Castilla-La Mancha", (-2.9, 39.5)),
    "ES43": ("Extremadura", (-6.2, 39.2)),
    "ES51": ("Cataluña", (1.7, 41.7)),
    "ES52": ("Comunitat Valenciana", (-0.4, 39.5)),
    "ES53": ("Illes Balears", (2.9, 39.7)),
    "ES61": ("Andalucía", (-4.6, 37.5)),
    "ES62": ("Región de Murcia", (-1.2, 38.0)),
    "ES63": ("Ceuta", (-5.3, 35.9)),
    "ES64": ("Melilla", (-2.9, 35.3)),
    "ES70": ("Canarias", (-16.2, 28.4)),
}

PENINSULA = Polygon(
    [
        (-9.2, 42.9),
        (-8.8, 43.4),
        (-7.8, 43.8),
        (-6.0, 43.6),
        (-3.8, 43.5),
        (-2.0, 43.4),
        (-1.6, 43.2),
        (-0.7, 42.9),
        (0.7, 42.7),
        (1.3, 42.7),
        (2.0, 42.4),
        (3.2, 42.5),
        (3.2, 41.9),
        (2.2, 41.4),
        (0.9, 41.0),
        (0.6, 40.5),
        (0.0, 39.8),
        (-0.1, 39.1),
        (0.0, 38.7),
        (-0.5, 38.2),
        (-0.7, 37.6),
        (-1.8, 37.3),
        (-2.2, 36.7),
        (-3.8, 36.7),
        (-4.7, 36.4),
        (-5.6, 36.0),
        (-6.3, 36.5),
        (-6.5, 36.9),
        (-7.4, 37.2),
        (-7.2, 38.2),
        (-7.0, 39.0),
        (-7.5, 39.7),
        (-6.9, 40.0),
        (-6.8, 41.0),
        (-6.1, 41.7),
        (-7.1, 42.0),
        (-8.3, 41.9),
        (-8.8, 42.1),
    ]
)

ISLAND_POINTS = {
    "ES53": [(1.4, 38.9), (2.9, 39.7), (4.1, 39.9)],
    "ES63": [(-5.3, 35.9)],
    "ES64": [(-2.9, 35.3)],
    "ES70": [
        (-18.0, 27.7),
        (-17.8, 28.7),
        (-17.2, 28.1),
        (-16.5, 28.3),
        (-15.6, 28.1),
        (-14.0, 28.4),
        (-13.6, 29.0),
    ],
}

MISSING = {
    "ES11": {"tourism_nights_year"},
    "ES43": {"tertiary_education_pct"},
    "ES63": {"flood_exposure_pct", "substation_distance_km"},
    "ES64": {"population_0_19"},
    "ES70": {"broadband_coverage_pct"},
}


def write_json(path: Path, content: object, *, compact: bool = False) -> None:
    lines = json.dumps(
        content,
        ensure_ascii=False,
        indent=None if compact else 2,
        separators=(",", ":") if compact else None,
    )
    path.write_text(lines + "\n", encoding="utf-8")


def geometries() -> dict:
    peninsula_points = {
        key: Point(location)
        for key, (_, location) in REGIONS.items()
        if key not in ISLAND_POINTS
    }
    cells = voronoi_polygons(
        MultiPoint(list(peninsula_points.values())), extend_to=PENINSULA
    )
    shapes = {
        region_id: next(
            cell.intersection(PENINSULA) for cell in cells.geoms if cell.covers(point)
        )
        for region_id, point in peninsula_points.items()
    }
    for region_id, points in ISLAND_POINTS.items():
        radii = (
            [0.09]
            if len(points) == 1
            else [0.13 + 0.04 * (i % 3) for i in range(len(points))]
        )
        pieces = [
            Point(x, y).buffer(radius, quad_segs=2)
            for (x, y), radius in zip(points, radii, strict=True)
        ]
        shapes[region_id] = pieces[0] if len(pieces) == 1 else MultiPolygon(pieces)
    for polygon in shapes.values():
        assert polygon.is_valid and not polygon.is_empty
    return shapes


def main() -> None:
    shapes = geometries()
    registry = load_registry(PROJECT_DIR / "config")
    features = []
    regions = []
    observations = []
    for region_id, (name, _) in REGIONS.items():
        regions.append(
            {
                "id": region_id,
                "name": name,
                "country_code": "ES",
                "level": 2,
                "parent_id": region_id[:-1],
                "geography_version": "2024",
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
                    "country_code": "ES",
                },
                "geometry": mapping(shapes[region_id]),
            }
        )
        for metric_id, metric in registry.metrics.items():
            if metric.scope == "site":
                continue
            digest = hashlib.sha256(
                f"siteoptima-v1:{region_id}:{metric_id}".encode()
            ).digest()
            fraction = 0.04 + 0.92 * (int.from_bytes(digest[:4]) / (2**32 - 1))
            unknown = metric_id in MISSING.get(region_id, set())
            value = (
                None
                if unknown
                else round(
                    metric.utility_min
                    + fraction * (metric.utility_max - metric.utility_min),
                    3,
                )
            )
            observations.append(
                {
                    "region_id": region_id,
                    "metric_id": metric_id,
                    "value": value,
                    "unit": metric.unit,
                    "status": "absent" if unknown else "ok",
                    "provider": "fixture",
                    "source": "Datos sintéticos de SiteOptima",
                    "source_url": None,
                    "licence": None,
                    "dataset_vintage": None,
                    "fetched_at": None,
                    "spatial_coverage": None if unknown else 0.95,
                    "quality_flags": ["synthetic"],
                    "method_version": "1.0.0",
                }
            )
    write_json(
        OUTPUT / "regions.geojson",
        {
            "type": "FeatureCollection",
            "features": features,
            "geography_version": "2024",
            "attribution": "Límites esquemáticos de demostración",
            "geography_source": "synthetic_fixture",
        },
        compact=True,
    )
    write_json(OUTPUT / "regions.json", regions)
    write_json(OUTPUT / "observations.json", observations, compact=True)


if __name__ == "__main__":
    main()
