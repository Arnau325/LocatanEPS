"""SiteOptima offline data commands. Run from the project root."""

import argparse
import asyncio
import csv
import hashlib
import json
import logging
import os
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx
from app.domain.models import Observation, Region
from app.domain.profiles import load_registry
from app.etl.collect import (
    PointMapping,
    aggregate_points,
    catalog_keys,
    load_locatan_mapping,
    load_point_mapping,
    pilot,
    read_fetch,
)
from app.etl.locatan_pilot import (
    BATCH_SIZE,
    COLLECTION_PROFILES,
    MAX_POINTS,
    aggregate_metric,
    fetch_points,
    pilot_coverage,
)
from app.etl.snapshot import build_snapshot
from app.geo.nuts import (
    GEOGRAPHY_SOURCE,
    GISCO_TERMS,
    GISCO_URL,
    download_gisco,
    prepare_geography,
    sample_region,
    write_json,
)
from app.infrastructure.repositories import FixtureRepository, read_json
from app.providers.locatan import LocatanClient, LocatanError
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config"
FIXTURES = ROOT / "contracts" / "fixtures"
logger = logging.getLogger(__name__)


def options() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    geography = commands.add_parser(
        "prepare-geography", help="Preparar límites NUTS 2024 para uso local."
    )
    geography.add_argument(
        "--source", type=Path, help="Archivo GISCO local para una ejecución sin red."
    )
    geography.add_argument(
        "--source-url", default=GISCO_URL, help="URL de procedencia de --source."
    )
    geography.add_argument(
        "--accept-gisco-terms",
        action="store_true",
        help=f"Confirmar uso no comercial y atribución. {GISCO_TERMS}",
    )
    discover = commands.add_parser(
        "discover", help="Consultar catálogo y cobertura de Locatan sin coste."
    )
    discover.add_argument("--country", action="append", default=None)
    discover.add_argument("--dry-run", action="store_true")
    collect = commands.add_parser(
        "collect",
        help="Consultar elevación y distancias a aeropuertos/subestaciones en Barcelona.",
    )
    collect.add_argument("--dry-run", action="store_true")
    collect.add_argument("--country", choices=["ES"], help="Recopilar datos de los pilotos NUTS 2.")
    collect.add_argument("--profile", choices=COLLECTION_PROFILES, help="Limitar la recogida a un perfil.")
    collect.add_argument(
        "--proximity",
        action="store_true",
        help="Añadir proximidad geodésica a aeropuertos.",
    )
    collect.add_argument(
        "--region",
        action="append",
        default=[],
        help="Código NUTS 2 español del piloto regional.",
    )
    collect.add_argument("--step-km", type=float)
    collect.add_argument(
        "--metric",
        action="append",
        default=[],
        help="Indicador regional del mapping Locatan, repetible. Por defecto, terreno de baja pendiente.",
    )
    collect.add_argument(
        "--output", type=Path, help="Destino de observaciones regionales derivadas."
    )
    snapshot = commands.add_parser(
        "snapshot", help="Construir un snapshot Parquet y validar su cobertura."
    )
    snapshot.add_argument("--mode", choices=["fixture", "real"], default="fixture")
    snapshot.add_argument(
        "--observations",
        type=Path,
        help="JSON con observaciones regionales autorizadas.",
    )
    snapshot.add_argument(
        "--confirm-data-rights",
        action="store_true",
        help="Confirmar almacenamiento y reutilización de las observaciones y la geografía.",
    )
    snapshot.add_argument(
        "--publish",
        action="store_true",
        help="Actualizar el puntero activo tras validación.",
    )
    snapshot.add_argument("--diagnostic", action="store_true", help="Activar la primera cobertura real sin ranking.")
    return parser


async def discover(
    client: LocatanClient, directory: Path, countries: list[str]
) -> dict[str, Any]:
    if any(
        len(country) != 2 or not country.isascii() or not country.isalpha()
        for country in countries
    ):
        raise ValueError("Indica países con códigos ISO alpha-2.")
    public = await client.public_fields()
    coverage = {country: await client.coverage(country) for country in countries}
    if client.dry_run:
        return {
            "dry_run": True,
            "catalogue": public,
            "coverage": coverage,
            "cost_cap_eur_cents": 0,
        }
    public_keys = catalog_keys(public)
    fields: dict[str, Any] = {"fetch_public": public["fields"]}
    sets = None
    collections = public.get("collections")
    if client.key:
        for operation in ("fetch", "search", "enrich"):
            fields[operation] = await client.catalog_fields(operation)
        sets = await client.proximity_sets()
        collections = await client.catalog_collections()
    directory.mkdir(parents=True, exist_ok=True)
    write_json(directory / "public-fields.json", public)
    write_json(directory / "coverage.json", coverage)
    if sets is not None:
        write_json(directory / "proximity-sets.json", sets)
    if collections is not None:
        write_json(directory / "collections.json", collections)
    with (directory / "field_inventory.csv").open(
        "w", encoding="utf-8", newline=""
    ) as file:
        names = [
            "operation",
            "key",
            "description",
            "unit",
            "grain",
            "source",
            "licence",
            "status",
        ]
        writer = csv.DictWriter(file, fieldnames=names)
        writer.writeheader()
        for operation, entries in fields.items():
            for field in entries:
                if isinstance(field, dict):
                    row = {
                        name: field.get(name)
                        for name in names
                        if name not in {"operation", "status"}
                    }
                    writer.writerow(
                        {
                            "operation": operation,
                            "status": "discovered_unvalidated",
                            **row,
                        }
                    )

    external_contract = None
    try:
        openapi = await client.openapi()
        if not isinstance(openapi.get("paths"), dict) or not isinstance(
            openapi.get("openapi"), str
        ):
            raise LocatanError(
                "El OpenAPI público de Locatan devolvió un objeto incompatible."
            )
        write_json(directory / "locatan-openapi.json", openapi)
        contract = json.dumps(openapi, sort_keys=True, separators=(",", ":")).encode()
        external_contract = {
            "version": openapi["openapi"],
            "api_version": (openapi.get("info") or {}).get("version"),
            "sha256_canonical": hashlib.sha256(contract).hexdigest(),
        }
    except LocatanError as exc:
        logger.warning("%s", exc)
    return {
        "directory": str(directory),
        "countries": countries,
        "public_field_count": len(public_keys),
        "authenticated_catalogues": bool(client.key),
        "openapi": external_contract,
        "cost_cap_eur_cents": 0,
    }


async def collect_regions(
    client: LocatanClient,
    data_dir: Path,
    args: argparse.Namespace,
    mapping: dict[str, PointMapping],
) -> dict[str, Any]:
    if not 1 <= len(args.region) <= 3 or len(set(args.region)) != len(args.region):
        raise ValueError("Indica entre una y tres regiones piloto distintas.")
    geometry = read_json(data_dir / "geography" / "sampling.geojson")
    selected = {
        item["properties"]["region_id"]: item["geometry"]
        for item in geometry["features"]
        if item["properties"]["country_code"] == "ES"
        and item["properties"]["region_id"] in args.region
    }
    if selected.keys() != set(args.region):
        raise ValueError(
            "El piloto regional requiere que todos los códigos pertenezcan a España."
        )
    plan = {
        region: sample_region(polygon, args.step_km if args.step_km is not None else 100)
        for region, polygon in selected.items()
    }
    count = sum(map(len, plan.values()))
    if count > 60:
        raise ValueError(
            f"El piloto supera 60 consultas ({count}). Aumenta el paso o reduce las regiones."
        )
    metric_ids = list(dict.fromkeys(args.metric or ["flat_land_share_pct"]))
    if any(metric not in mapping for metric in metric_ids):
        raise ValueError(
            "Solo se puede recopilar un indicador con mapping puntual verificado en catálogo."
        )
    fields = [mapping[metric].field for metric in metric_ids]
    summary: dict[str, Any] = {
        "metric_ids": metric_ids,
        "point_requests": count,
        "cost_cap_eur_cents": 0,
        "regions": {region: len(samples) for region, samples in plan.items()},
    }
    if client.dry_run:
        return {"dry_run": True, **summary}
    if not args.output:
        raise ValueError("Indica --output para guardar las observaciones recopiladas.")
    if args.output.exists():
        raise ValueError(
            "El archivo de salida ya existe. Indica otro destino para el piloto."
        )
    if args.proximity:
        raise ValueError("--proximity solo está disponible en el piloto puntual.")
    if not set(fields) <= catalog_keys(await client.public_fields()):
        raise LocatanError(
            "Algún campo del piloto regional no figura en el catálogo público."
        )
    coverage = await client.coverage("ES")
    if not set(fields) <= set(coverage.get("fetch_fields") or {}):
        raise LocatanError(
            "Locatan no declara cobertura en España para todos los campos del piloto regional."
        )

    observations = []
    for region, samples in plan.items():
        responses = await asyncio.gather(
            *(
                client.fetch(sample.latitude, sample.longitude, fields)
                for sample in samples
            ),
        )
        for metric_id in metric_ids:
            entry = mapping[metric_id]
            readings = [
                read_fetch(response, entry.field, entry.input_unit)
                for response in responses
            ]
            observations.append(
                aggregate_points(
                    region,
                    metric_id,
                    entry,
                    tuple(zip(samples, readings, strict=True)),
                )
            )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.output, [row.model_dump(mode="json") for row in observations])
    return {
        **summary,
        "output": str(args.output),
        "quality": [
            {
                "region_id": row.region_id,
                "metric_id": row.metric_id,
                "status": row.status,
                "spatial_coverage": row.spatial_coverage,
            }
            for row in observations
        ],
    }


async def collect_country(
    client: LocatanClient, data_dir: Path, args: argparse.Namespace, mapping: dict[str, PointMapping]
) -> dict[str, Any]:
    if args.proximity:
        raise ValueError("La recogida por país selecciona los indicadores de proximidad mediante --metric.")
    registry = load_registry(CONFIG)
    profiles = (args.profile,) if args.profile else COLLECTION_PROFILES
    metric_ids = sorted({
        criterion.metric_id for profile in profiles for criterion in registry.profiles[profile].criteria
    })
    if args.metric:
        if not set(args.metric).issubset(metric_ids):
            raise ValueError("Selecciona indicadores que formen parte de los perfiles elegidos.")
        metric_ids = sorted(set(args.metric))
    fields = list(dict.fromkeys(mapping[metric].field for metric in metric_ids))
    geography = data_dir / "geography"
    regions = tuple(
        Region.model_validate(item) for item in read_json(geography / "regions.json")
        if item["country_code"] == args.country and (not args.region or item["id"] in args.region)
    )
    if not regions or (args.region and {r.id for r in regions} != set(args.region)):
        raise ValueError("Indica regiones NUTS 2 españolas disponibles en la geografía preparada.")
    sampling = read_json(geography / "sampling.geojson")
    if sampling.get("geography_source") != GEOGRAPHY_SOURCE:
        raise ValueError("Prepara primero la geografía oficial NUTS 2 con make geography.")
    polygons = {
        item["properties"]["region_id"]: item["geometry"]
        for item in sampling["features"]
    }
    step = args.step_km if args.step_km is not None else 25
    by_region = {
        region.id: sample_region(polygons[region.id], step) if region.id in polygons else []
        for region in regions
    }
    samples = [sample for points in by_region.values() for sample in points]
    points_by_location = {(sample.latitude, sample.longitude): sample for sample in samples}
    count = len(points_by_location)
    if count > MAX_POINTS:
        raise ValueError(f"El plan supera {MAX_POINTS} puntos ({count}). Aumenta --step-km.")
    summary = {
        "country": args.country, "profiles": profiles, "metric_ids": metric_ids, "fields": fields,
        "step_km": step, "point_requests": count, "batches": (count + BATCH_SIZE - 1) // BATCH_SIZE,
        "regions": {region: len(points) for region, points in by_region.items()}, "cost_cap_eur_cents": 0,
    }
    if client.dry_run:
        return {"dry_run": True, **summary}
    if not args.output:
        raise ValueError("Indica --output para guardar las observaciones y su informe de cobertura.")
    report_path = args.output.with_name(args.output.name + ".coverage.json")
    if args.output.exists() or report_path.exists():
        raise ValueError("El destino de la recogida ya existe. Indica otro --output.")
    responses = dict(zip(
        points_by_location, await fetch_points(client, list(points_by_location.values()), fields), strict=True,
    ))
    as_of = datetime.now(UTC).date()
    observations = []
    quality = {}
    for region, points in by_region.items():
        local_responses = [responses[point.latitude, point.longitude] for point in points]
        quality[region] = {}
        for metric_id in metric_ids:
            entry = mapping[metric_id]
            row, reasons = aggregate_metric(
                region, points, local_responses, entry, registry.metrics[metric_id],
                as_of,
            )
            observations.append(row)
            sources: Counter[tuple[str, str, str, str]] = Counter()
            for response in local_responses:
                fields_at_point = response.get("fields") if response else None
                field = fields_at_point.get(entry.field) if isinstance(fields_at_point, dict) else None
                if isinstance(field, dict) and field.get("status") == "ok":
                    metadata = tuple(
                        field[key] if isinstance(field.get(key), str) else ""
                        for key in ("source", "source_url", "licence", "dataset_vintage")
                    )
                    sources[metadata] += 1
            quality[region][metric_id] = {
                "status": row.status, "spatial_coverage": row.spatial_coverage, "points": reasons,
                "sources": [
                    {"source": source, "source_url": url, "licence": licence, "dataset_vintage": vintage, "points": count}
                    for (source, url, licence, vintage), count in sorted(sources.items())
                ],
            }
    report = {**summary, "quality": quality, "coverage": pilot_coverage(registry, regions, observations, profiles, as_of)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as staging:
        temporary = Path(staging)
        write_json(temporary / "observations", [row.model_dump(mode="json") for row in observations])
        write_json(temporary / "report", report)
        os.link(temporary / "report", report_path)
        try:
            os.link(temporary / "observations", args.output)
        except OSError:
            report_path.unlink()
            raise
    return {**summary, "output": str(args.output), "coverage_report": str(report_path)}


def snapshot(data_dir: Path, args: argparse.Namespace) -> dict[str, Any]:
    geography = data_dir / "geography"
    registry = load_registry(CONFIG)
    if args.mode == "fixture":
        repo = FixtureRepository(
            FIXTURES, geography / "geometry.geojson", registry.version
        )
        fixture = repo.load()
        regions, observations = fixture.regions, fixture.observations
        geometry = fixture.geometry
        if (geography / "geometry.geojson").is_file():
            prepared = repo.geography(fixture)
            fixture_countries = {region.country_code for region in regions}
            geometry = {
                **prepared,
                "features": [
                    item
                    for item in prepared["features"]
                    if item["properties"]["country_code"] in fixture_countries
                ],
            }
            if (geography / "regions.json").is_file():
                regions = tuple(
                    Region.model_validate(item)
                    for item in read_json(geography / "regions.json")
                    if item["country_code"] in fixture_countries
                )
    else:
        if not args.confirm_data_rights or not args.observations:
            raise ValueError(
                "El modo real requiere --observations y --confirm-data-rights."
            )
        geometry = read_json(geography / "geometry.geojson")
        observations = tuple(
            Observation.model_validate(item) for item in read_json(args.observations)
        )
        region_ids = {row.region_id for row in observations}
        countries = {region_id[:2] for region_id in region_ids}
        regions = tuple(
            Region.model_validate(item)
            for item in read_json(geography / "regions.json")
            if item["country_code"] in countries
        )
        geometry["features"] = [
            item
            for item in geometry["features"]
            if item["properties"]["country_code"] in countries
        ]
    if args.diagnostic and (args.mode != "real" or not args.publish):
        raise ValueError("--diagnostic requiere --mode real y --publish.")
    manifest = build_snapshot(
        data_dir=data_dir,
        geometry=geometry,
        regions=regions,
        observations=observations,
        registry=registry,
        mode=args.mode,
        publish=args.publish,
        diagnostic=args.diagnostic,
    )
    pointer = data_dir / ("current.json" if args.mode == "real" else "fixture-current.json")
    active = pointer.is_file() and read_json(pointer).get("snapshot_id") == manifest.snapshot_id
    return {**manifest.model_dump(mode="json"), "published": args.publish and active}


async def run_command(args: argparse.Namespace, data_dir: Path) -> dict[str, Any]:
    if args.command == "prepare-geography":
        if not args.accept_gisco_terms:
            raise ValueError(
                f"Revisa {GISCO_TERMS} y confirma con --accept-gisco-terms."
            )
        destination = data_dir / "geography"
        if args.source:
            count = prepare_geography(
                args.source, destination, source_url=args.source_url
            )
        else:
            with TemporaryDirectory(prefix="siteoptima-gisco-") as staging:
                source = Path(staging) / "nuts.geojson"
                download_gisco(source)
                count = prepare_geography(source, destination)
        return {
            "regions": count,
            "directory": str(destination),
            "use": "non_commercial",
        }
    if args.command == "snapshot":
        return snapshot(data_dir, args)
    async with LocatanClient(env_path=ROOT / ".env", dry_run=args.dry_run) as client:
        if args.command == "discover":
            countries = list(
                dict.fromkeys(country.upper() for country in (args.country or ["ES"]))
            )
            return await discover(
                client, data_dir.parent / "raw" / "locatan-catalogue", countries
            )
        if args.country:
            return await collect_country(client, data_dir, args, load_locatan_mapping(CONFIG / "mappings"))
        mapping = load_point_mapping(CONFIG / "mappings" / "locatan.yaml")
        if args.profile:
            raise ValueError("--profile requiere --country ES.")
        if args.region:
            return await collect_regions(client, data_dir, args, mapping)
        if args.metric or args.output:
            raise ValueError(
                "Usa --region para seleccionar indicadores o guardar agregaciones autorizadas."
            )
        return await pilot(client, mapping, proximity=args.proximity)


def main() -> int:
    load_dotenv(ROOT / ".env", override=False)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    args = options().parse_args()
    data_dir = Path(os.environ.get("DATA_DIR", "data/snapshots"))
    if not data_dir.is_absolute():
        data_dir = ROOT / data_dir
    try:
        result = asyncio.run(run_command(args, data_dir))
    except (httpx.HTTPError, LocatanError, OSError, ValueError) as exc:
        logger.error("%s", exc)
        return 1
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
