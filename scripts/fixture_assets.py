"""Prepara los insumos de la demo europea (NUTS 2 y NUTS 3) y contornos de país de dominio público.

Uso (requiere red, solo cuando cambie la versión NUTS o la cobertura de países):

    env PYTHONPATH=backend backend/.venv/bin/python scripts/fixture_assets.py
"""

import csv
import json
from pathlib import Path

import httpx
from app.application.territories import SUPPORTED_COUNTRIES
from shapely import set_precision
from shapely.geometry import MultiPolygon, Point, mapping, shape
from shapely.ops import unary_union

ASSETS = Path(__file__).resolve().parent / "assets"
SEEDS = ASSETS / "nuts_2024_seeds.csv"
OUTLINES = ASSETS / "country_outlines.geojson"
GISCO_LABELS = {
    2: "https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/NUTS_LB_2024_4326_LEVL_2.geojson",
    3: "https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/NUTS_LB_2024_4326_LEVL_3.geojson",
}
NATURAL_EARTH = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
    "ne_10m_admin_0_countries.geojson"
)
# Natural Earth separa Åland y el norte de Chipre; NUTS los integra en FI y CY.
NE_TO_NUTS = {"ALD": "FI", "CYN": "CY", "GRC": "EL"}
TOLERANCE_DEG = 0.02
MIN_PART_DEG2 = 0.003
SEED_REACH_DEG = 4.0


def download(url: str) -> dict:
    with httpx.Client(timeout=httpx.Timeout(60, connect=10), follow_redirects=True) as client:
        response = client.get(url)
        response.raise_for_status()
        return response.json()


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    seeds: list[tuple[int, str, str, str, float, float]] = []
    for level, url in sorted(GISCO_LABELS.items()):
        labels = download(url)
        level_seeds = sorted(
            (
                level,
                item["properties"]["NUTS_ID"],
                item["properties"]["CNTR_CODE"],
                (item["properties"].get("NAME_LATN") or item["properties"]["NUTS_NAME"]).strip(),
                round(item["properties"]["LON"], 4),
                round(item["properties"]["LAT"], 4),
            )
            for item in labels["features"]
            if item["properties"]["CNTR_CODE"] in SUPPORTED_COUNTRIES
            and item["properties"]["LEVL_CODE"] == level
        )
        if {row[2] for row in level_seeds} != set(SUPPORTED_COUNTRIES):
            raise ValueError(f"Las etiquetas GISCO nivel {level} no cubren todos los países soportados.")
        seeds.extend(level_seeds)

    with SEEDS.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["level", "region_id", "country_code", "name", "longitude", "latitude"])
        writer.writerows(seeds)

    countries = download(NATURAL_EARTH)
    parts: dict[str, list] = {}
    for item in countries["features"]:
        a3 = item["properties"]["ADM0_A3"]
        code = NE_TO_NUTS.get(a3) or item["properties"]["ISO_A2_EH"]
        if code in SUPPORTED_COUNTRIES:
            parts.setdefault(code, []).append(shape(item["geometry"]))

    features = []
    for code in sorted(SUPPORTED_COUNTRIES):
        anchors = [Point(lon, lat) for _, _, country, _, lon, lat in seeds if country == code]
        land = unary_union(parts[code]).simplify(TOLERANCE_DEG, preserve_topology=True)
        polygons = [
            polygon
            for polygon in getattr(land, "geoms", [land])
            if polygon.area >= MIN_PART_DEG2 and min(polygon.distance(p) for p in anchors) <= SEED_REACH_DEG
        ]
        outline = set_precision(MultiPolygon(polygons), 0.001)
        features.append(
            {"type": "Feature", "properties": {"country_code": code}, "geometry": mapping(outline)}
        )
    OUTLINES.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "source": "Natural Earth 1:10m Admin 0 Countries (dominio público), simplificado",
                "source_url": NATURAL_EARTH,
                "features": features,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "nuts2_seeds": sum(row[0] == 2 for row in seeds),
                "nuts3_seeds": sum(row[0] == 3 for row in seeds),
                "countries": len(features),
            }
        )
    )


if __name__ == "__main__":
    main()
