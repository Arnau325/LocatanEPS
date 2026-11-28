"""Exporta los contratos publicados y una respuesta reproducible de la API fixture."""

import json
from pathlib import Path

from app.domain.models import Observation
from app.main import create_app
from app.ports.snapshots import SnapshotManifest
from fastapi.testclient import TestClient

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts"


def write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main() -> None:
    app = create_app(data_mode="fixture")
    request = json.loads(
        (CONTRACTS / "fixtures/analysis-request.json").read_text(encoding="utf-8")
    )
    with TestClient(app) as client:
        response = client.post("/api/v1/analyses", json=request)
        response.raise_for_status()
        analysis = response.json()
        analysis["analysis_id"] = "fixture-example"

    write_json(CONTRACTS / "openapi.json", app.openapi())
    write_json(CONTRACTS / "observation.schema.json", Observation.model_json_schema())
    write_json(CONTRACTS / "snapshot.schema.json", SnapshotManifest.model_json_schema())
    write_json(CONTRACTS / "fixtures/analysis-response.json", analysis)


if __name__ == "__main__":
    main()
