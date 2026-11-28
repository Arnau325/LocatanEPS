"""Run SiteOptima locally with root .env and isolate the frontend environment."""

import os
import signal
import subprocess
import sys
from pathlib import Path
from threading import Event

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
DEMO_SETTINGS = ("NEXT_PUBLIC_API_URL", "NEXT_PUBLIC_USE_MOCKS")
API_SETTINGS = ("DATA_MODE", "DATA_DIR", "CORS_ALLOWED_ORIGINS", "LOCATAN_CACHE_PATH", "GEMINI_API_KEY", "GEMINI_MODEL")


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in {"all", "api", "frontend"}:
        print("Uso: dev.py all|api|frontend", file=sys.stderr)
        return 2

    selected = sys.argv[1]
    local = dotenv_values(ROOT / ".env")
    base_env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("LOCATAN_", "GEMINI_"))
    }
    public_env = base_env | {
        key: os.environ.get(key, local.get(key) or default)
        for key, default in zip(DEMO_SETTINGS, ("http://localhost:8000/api/v1", "false"), strict=True)
    }
    api_env = base_env | {key: value for key, value in os.environ.items() if key.startswith("LOCATAN_")} | {
        key: os.environ.get(key, value)
        for key in API_SETTINGS
        if (value := local.get(key)) is not None or key in os.environ
    }

    commands = {
        "api": (
            [sys.executable, "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--port", "8000"],
            api_env,
        ),
        "frontend": (["npm", "--prefix", "frontend", "run", "dev"], public_env),
    }
    if selected != "all":
        command, environment = commands[selected]
        os.chdir(ROOT)
        os.execvpe(command[0], command, environment)
    stopped = Event()

    def stop(_signum, _frame):
        stopped.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    processes = []
    try:
        for command, environment in commands.values():
            processes.append(subprocess.Popen(command, cwd=ROOT, env=environment, start_new_session=True))
        while not stopped.wait(timeout=0.15):
            for process in processes:
                if (status := process.poll()) is not None:
                    return status
        return 0
    finally:
        for process in processes:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
