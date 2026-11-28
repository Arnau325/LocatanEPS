"""Prepare local GISCO NUTS 2024 polygons for display and offline sampling."""

import json
from dataclasses import dataclass
from math import ceil, floor
from pathlib import Path
from typing import Any

import geopandas as gpd
import httpx
from pyproj import Transformer
from shapely import make_valid, transform
from shapely.geometry import MultiPolygon, Polygon, box, mapping, shape
from shapely.geometry.base import BaseGeometry

from app.application.territories import SUPPORTED_COUNTRIES
from app.domain.models import Region

GEOGRAPHY_VERSION = "2024"
GEOGRAPHY_SOURCE = "GISCO NUTS 2024"
GISCO_URL = "https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/NUTS_RG_01M_2024_4326.geojson"
GISCO_TERMS = "https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units"
GISCO_ATTRIBUTION = "© EuroGeographics por los límites administrativos · Eurostat/GISCO"
# Equal-area CRS with full coverage of EU-27 outermost regions and Norway.
PROJECT = Transformer.from_crs(4326, 6933, always_xy=True)
UNPROJECT = Transformer.from_crs(6933, 4326, always_xy=True)


@dataclass(frozen=True)
class Sample:
    latitude: float
    longitude: float
    area_km2: float


def to_equal_area(geom: BaseGeometry) -> BaseGeometry:
    return transform(geom, PROJECT.transform, interleaved=False)


def polygon_parts(geom: BaseGeometry) -> list[Polygon]:
    if isinstance(geom, Polygon):
        return [geom] if not geom.is_empty else []
    if hasattr(geom, "geoms"):
        return [part for item in geom.geoms for part in polygon_parts(item)]
    return []


def polygonal(geom: BaseGeometry) -> Polygon | MultiPolygon:
    parts = polygon_parts(geom if geom.is_valid else make_valid(geom))
    if not parts:
        raise ValueError("Se esperaba una geometría poligonal con superficie.")
    result = parts[0] if len(parts) == 1 else MultiPolygon(parts)
    if not result.is_valid:
        raise ValueError("No se pudo reparar la geometría poligonal.")
    return result


def feature(region: Region, geometry: BaseGeometry) -> dict[str, Any]:
    return {
        "type": "Feature",
        "id": region.id,
        "properties": {
            "region_id": region.id,
            "name": region.name,
            "country_code": region.country_code,
            "level": region.level,
        },
        "geometry": mapping(geometry),
    }


def write_json(path: Path, document: Any) -> None:
    path.write_text(
        json.dumps(document, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def prepare_geography(source: Path, output: Path, *, source_url: str = GISCO_URL) -> int:
    frame = gpd.read_file(source).to_crs(epsg=4326)
    display_features: list[dict[str, Any]] = []
    sample_features: list[dict[str, Any]] = []
    regions: list[Region] = []
    for row in frame.sort_values(["LEVL_CODE", "NUTS_ID"]).itertuples(index=False):
        if row.CNTR_CODE not in SUPPORTED_COUNTRIES or row.LEVL_CODE not in {2, 3}:
            continue
        # Extra-regio statistical entities have no land area and cannot be sampled.
        if row.NUTS_ID.endswith("Z") and (row.geometry is None or row.geometry.is_empty):
            continue
        geom = polygonal(row.geometry)
        projected = to_equal_area(geom)
        simplified = projected.simplify(1_000, preserve_topology=True)
        deviation = abs(simplified.area - projected.area) / projected.area
        if deviation <= 0.01 and len(polygon_parts(simplified)) == len(polygon_parts(projected)):
            candidate = transform(simplified, UNPROJECT.transform, interleaved=False)
            display = candidate if candidate.is_valid else geom
        else:
            display = geom
        region = Region(
            id=row.NUTS_ID,
            name=(row.NAME_LATN or row.NUTS_NAME).strip(),
            country_code=row.CNTR_CODE,
            level=int(row.LEVL_CODE),
            parent_id=row.NUTS_ID[:-1],
            geography_version=GEOGRAPHY_VERSION,
            area_km2=projected.area / 1_000_000,
            geometry_ref=f"geometry.geojson#{row.NUTS_ID}",
        )
        if region.id[:2] != region.country_code:
            raise ValueError("La región no coincide con su país NUTS.")
        regions.append(region)
        display_features.append(feature(region, display))
        sample_features.append(feature(region, geom))

    if len({region.id for region in regions}) != len(regions):
        raise ValueError("El catálogo NUTS contiene IDs duplicados.")
    if {region.country_code for region in regions} != set(SUPPORTED_COUNTRIES):
        raise ValueError("La geometría descargada no contiene todos los países de UE-27 + Noruega.")
    metadata = {
        "type": "FeatureCollection",
        "geography_version": GEOGRAPHY_VERSION,
        "geography_source": GEOGRAPHY_SOURCE,
        "attribution": GISCO_ATTRIBUTION,
        "source_url": source_url,
        "licence_url": GISCO_TERMS,
    }
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "regions.json", [region.model_dump(mode="json") for region in regions])
    write_json(output / "sampling.geojson", {**metadata, "features": sample_features})
    write_json(output / "geometry.geojson", {**metadata, "features": display_features})
    return len(regions)


def download_gisco(path: Path) -> None:
    with httpx.Client(timeout=httpx.Timeout(40, connect=8), follow_redirects=False) as client:
        response = client.get(GISCO_URL)
        response.raise_for_status()
    path.write_bytes(response.content)


def sample_region(geometry: dict[str, Any], step_km: float = 60.0) -> list[Sample]:
    """Use a fixed grid, clip land components and allocate each clipped cell's area."""
    if not 20 <= step_km <= 200:
        raise ValueError("El paso de muestreo piloto debe estar entre 20 y 200 km.")
    step = step_km * 1_000
    geom = polygonal(shape(geometry))
    cells: dict[tuple[int, int], list[Polygon]] = {}
    for part in polygon_parts(to_equal_area(geom)):
        min_x, min_y, max_x, max_y = part.bounds
        for i in range(floor(min_x / step), ceil(max_x / step)):
            for j in range(floor(min_y / step), ceil(max_y / step)):
                clipped = part.intersection(box(i * step, j * step, (i + 1) * step, (j + 1) * step))
                parts = polygon_parts(clipped)
                if parts:
                    cells.setdefault((i, j), []).extend(parts)
    samples = []
    for _, parts in sorted(cells.items()):
        # Keep separate island/coast components, including when they share a grid cell.
        for part in parts:
            point = part.representative_point()
            lon, lat = UNPROJECT.transform(point.x, point.y)
            samples.append(Sample(latitude=lat, longitude=lon, area_km2=part.area / 1_000_000))
    return samples
