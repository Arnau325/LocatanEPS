import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from fastapi.testclient import TestClient

from app.infrastructure.repositories import CHECKED_FILES, file_digest, read_json
from app.main import PROJECT_DIR, create_app

PREFIX = "/api/v1"


def write_json(path: Path, content: object) -> None:
    path.write_text(json.dumps(content), encoding="utf-8")


def publish_test_snapshot(data_dir: Path, *, include_locatan: bool) -> None:
    # Provenance examples restricted to the isolated test directory.
    fixture = PROJECT_DIR / "contracts/fixtures"
    geometry = read_json(fixture / "regions.geojson")
    regions = read_json(fixture / "regions.json")
    observations = read_json(fixture / "observations.json")
    snapshot = data_dir / "test-v1"
    snapshot.mkdir()
    for observation in observations:
        has_material_source = (
            include_locatan
            and observation["metric_id"] == "airport_distance_km"
            and observation["status"] == "ok"
        )
        observation.update(
            provider="locatan" if has_material_source else "test",
            source="isolated_test_data",
            source_url="https://example.invalid/metric",
            licence="only_for_this_test",
            dataset_vintage="2025",
            quality_flags=[],
        )
    pq.write_table(pa.Table.from_pylist(regions), snapshot / "regions.parquet")
    pq.write_table(pa.Table.from_pylist(observations), snapshot / "observations.parquet")
    write_json(snapshot / "geometry.geojson", geometry)
    write_json(snapshot / "qa_report.json", {"passed": True})
    write_json(snapshot / "coverage_report.json", {})
    with TestClient(create_app(data_mode="fixture", data_dir=data_dir)) as client:
        registry_version = client.get(PREFIX + "/snapshots/current").json()["metric_registry_version"]
    write_json(
        snapshot / "manifest.json",
        {
            "snapshot_id": snapshot.name,
            "created_at": "2026-01-01T00:00:00Z",
            "geography_version": geometry["geography_version"],
            "metric_registry_version": registry_version,
            "region_count": len(regions),
            "attribution": geometry["attribution"],
            "geography_source": geometry["geography_source"],
            "data_mode": "real",
            "providers": ["locatan", "test"] if include_locatan else ["test"],
            "checksums": {name: file_digest(snapshot / name) for name in CHECKED_FILES},
        },
    )
    write_json(data_dir / "current.json", {"snapshot_id": snapshot.name})


def test_real_parquet_gates_profiles_by_material_provider(tmp_path: Path) -> None:
    publish_test_snapshot(tmp_path, include_locatan=True)
    with TestClient(create_app(data_mode="real", data_dir=tmp_path)) as client:
        coverage = client.get(f"{PREFIX}/coverage?profile_id=data_center&country=ES").json()
        assert not coverage["enabled"]
        assert any("Locatan" in message for message in coverage["warnings"])
        coverage = client.get(f"{PREFIX}/coverage?profile_id=factory&country=ES").json()
        assert coverage["enabled"]
        response = client.post(
            PREFIX + "/analyses",
            json={"profile_id": "factory", "territory": {"countries": ["ES"]}},
        )
        assert response.status_code == 200, response.text
        assert response.json()["data_mode"] == "real"
        assert response.json()["snapshot_id"] == "test-v1"


def test_bad_snapshot_checksum_cannot_activate(tmp_path: Path) -> None:
    publish_test_snapshot(tmp_path, include_locatan=False)
    write_json(tmp_path / "test-v1/qa_report.json", {"passed": False})
    with TestClient(create_app(data_mode="real", data_dir=tmp_path)) as client:
        response = client.get(PREFIX + "/health")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "SNAPSHOT_UNAVAILABLE"
