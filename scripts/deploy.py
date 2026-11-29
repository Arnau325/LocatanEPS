"""Portable Docker Compose deployment helper for Plug&Place."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"
EXAMPLE_ENV = ROOT / ".env.example"
COMPOSE_FILE = ROOT / "compose.yaml"


class DeployError(RuntimeError):
    pass


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, separator, value = line.partition("=")
        if not separator:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key.strip()] = value
    return values


def ensure_env_file() -> None:
    if ENV_FILE.exists():
        return
    shutil.copyfile(EXAMPLE_ENV, ENV_FILE)
    if os.name != "nt":
        ENV_FILE.chmod(0o600)
    print("Creado .env desde .env.example. Añade la clave de Locatan antes de desplegar.")


def settings() -> dict[str, str]:
    values = read_env_file(ENV_FILE)
    values.update({key: value for key, value in os.environ.items() if value is not None})
    return values


def require_docker() -> str:
    docker = shutil.which("docker")
    if not docker:
        raise DeployError("No encuentro Docker. Instala Docker Engine/Desktop y vuelve a ejecutar el script.")
    compose = subprocess.run(
        [docker, "compose", "version"], cwd=ROOT, capture_output=True, text=True, check=False,
    )
    if compose.returncode:
        raise DeployError("Docker Compose no está disponible. Instala el plugin Docker Compose v2.")
    daemon = subprocess.run(
        [docker, "info", "--format", "{{.ServerVersion}}"], cwd=ROOT, capture_output=True, text=True,
        check=False,
    )
    if daemon.returncode:
        detail = daemon.stderr.strip() or daemon.stdout.strip()
        raise DeployError(
            "No puedo acceder al servicio Docker. Inicia Docker Desktop/Engine y revisa los permisos "
            f"del usuario. Detalle: {detail}"
        )
    return docker


def compose_command(docker: str, *arguments: str) -> list[str]:
    return [
        docker,
        "compose",
        "--env-file",
        str(ENV_FILE),
        "--project-directory",
        str(ROOT),
        "-f",
        str(COMPOSE_FILE),
        *arguments,
    ]


def validate_deployment_config(values: dict[str, str]) -> tuple[int, int]:
    mode = values.get("DATA_MODE", "live")
    if mode not in {"real", "live"}:
        raise DeployError("Configura DATA_MODE=live para usar Locatan o DATA_MODE=real para usar un snapshot publicado.")
    if values.get("NEXT_PUBLIC_USE_MOCKS") == "true":
        raise DeployError("Configura NEXT_PUBLIC_USE_MOCKS=false para desplegar la aplicación.")
    if mode == "live" and not values.get("LOCATAN_API_KEY", "").strip():
        raise DeployError("DATA_MODE=live requiere LOCATAN_API_KEY en .env.")

    data_dir = Path(values.get("DATA_DIR", "./data/snapshots")).expanduser()
    if not data_dir.is_absolute():
        data_dir = ROOT / data_dir
    if mode == "live":
        required = ["geography/geometry.geojson", "geography/regions.json", "geography/sampling.geojson"]
        missing = [str(data_dir / relative) for relative in required if not (data_dir / relative).is_file()]
        if missing:
            raise DeployError("Prepara la geografía antes del modo live. Faltan: " + ", ".join(missing))
    if mode == "real" and not (data_dir / "current.json").is_file():
        raise DeployError("DATA_MODE=real requiere un snapshot publicado en DATA_DIR/current.json.")

    try:
        api_port = int(values.get("API_PORT", "8000"))
        web_port = int(values.get("WEB_PORT", "3000"))
    except ValueError as exc:
        raise DeployError("API_PORT y WEB_PORT deben ser números de puerto.") from exc
    if any(port < 1 or port > 65535 for port in (api_port, web_port)) or api_port == web_port:
        raise DeployError("API_PORT y WEB_PORT deben ser distintos y estar entre 1 y 65535.")
    return api_port, web_port


def wait_for_http(url: str, label: str, timeout: int) -> None:
    deadline = time.monotonic() + timeout
    last_error = "sin respuesta"
    while time.monotonic() < deadline:
        try:
            with urlopen(url, timeout=4) as response:
                if 200 <= response.status < 400:
                    print(f"{label}: listo")
                    return
                last_error = f"HTTP {response.status}"
        except HTTPError as exc:
            last_error = f"HTTP {exc.code}"
        except (TimeoutError, URLError, OSError) as exc:
            last_error = str(exc)
        time.sleep(2)
    raise DeployError(f"{label} no quedó disponible en {timeout}s ({last_error}). Revisa: python scripts/deploy.py logs")


def main() -> int:
    parser = argparse.ArgumentParser(description="Despliega Plug&Place mediante Docker Compose en Windows, macOS o Linux.")
    parser.add_argument("action", choices=("deploy", "stop", "status", "logs"), nargs="?", default="deploy")
    parser.add_argument("--timeout", type=int, default=120, help="Segundos máximos para esperar la aplicación (default: 120).")
    args = parser.parse_args()

    try:
        if args.timeout < 1:
            raise DeployError("--timeout debe ser mayor que cero.")
        ensure_env_file()
        if args.action == "deploy":
            api_port, web_port = validate_deployment_config(settings())
        docker = require_docker()
        command = compose_command(docker)

        if args.action == "stop":
            return subprocess.run([*command, "down"], cwd=ROOT, check=False).returncode
        if args.action == "status":
            return subprocess.run([*command, "ps"], cwd=ROOT, check=False).returncode
        if args.action == "logs":
            return subprocess.run([*command, "logs", "--follow"], cwd=ROOT, check=False).returncode

        print("Construyendo y desplegando Plug&Place…")
        result = subprocess.run(
            [*command, "up", "--detach", "--build", "--remove-orphans"], cwd=ROOT, check=False,
        )
        if result.returncode:
            return result.returncode

        wait_for_http(f"http://127.0.0.1:{api_port}/api/v1/health", "API", args.timeout)
        wait_for_http(f"http://127.0.0.1:{web_port}/", "Web", args.timeout)
        print(f"Aplicación disponible en http://localhost:{web_port}")
        print(f"API disponible en http://localhost:{api_port}/docs")
        return 0
    except DeployError as exc:
        print(f"Error de despliegue: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Despliegue interrumpido.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
