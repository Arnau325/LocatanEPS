import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException

from app.api import errors
from app.api.middleware import RequestLimits
from app.api.routes import router_for
from app.application.analysis import AnalysisService
from app.application.errors import UseCaseError
from app.application.live_analysis import LiveAnalysis
from app.domain.profiles import load_registry
from app.infrastructure.repositories import FixtureRepository, ParquetRepository
from app.ports.snapshots import SnapshotRepository, SnapshotUnavailable

PROJECT_DIR = Path(__file__).resolve().parents[2]


def allowed_origins() -> list[str]:
    raw = os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    origins = [item.strip() for item in raw.split(",") if item.strip()]
    for origin in origins:
        parsed = urlparse(origin)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.username
            or "*" in origin
        ):
            raise ValueError("CORS_ALLOWED_ORIGINS requiere orígenes HTTP(S) explícitos.")
    return origins


def create_app(
    *,
    data_mode: Literal["fixture", "real", "live"] | None = None,
    data_dir: Path | None = None,
    config_dir: Path | None = None,
) -> FastAPI:
    mode = data_mode or os.getenv("DATA_MODE", "fixture")
    config_dir = config_dir or PROJECT_DIR / "config"
    data_dir = data_dir or Path(os.getenv("DATA_DIR", str(PROJECT_DIR / "data/snapshots")))
    geography_path = data_dir / "geography" / "geometry.geojson"
    registry = load_registry(config_dir)
    repository: SnapshotRepository
    live = None
    if mode == "fixture":
        repository = FixtureRepository(PROJECT_DIR / "contracts/fixtures", geography_path, registry.version)
    elif mode == "real":
        repository = ParquetRepository(data_dir, geography_path, registry.version)
    elif mode == "live":
        live = LiveAnalysis(geography_path.parent, registry, config_dir, PROJECT_DIR / ".env")
        repository = live
    else:
        raise ValueError("DATA_MODE debe ser fixture, real o live.")

    app = FastAPI(title="SiteOptima", version="1.0.0")
    app.add_exception_handler(UseCaseError, errors.use_case_error)
    app.add_exception_handler(SnapshotUnavailable, errors.snapshot_error)
    app.add_exception_handler(RequestValidationError, errors.validation_error)
    app.add_exception_handler(HTTPException, errors.http_error)
    app.add_exception_handler(Exception, errors.unexpected_error)
    app.add_middleware(RequestLimits)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins(),
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.include_router(router_for(AnalysisService(registry, repository, live=live)))
    return app


app = create_app()
