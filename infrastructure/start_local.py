"""Start this workstation's existing development environment without changing its data."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / ".runtime"
UI_URL = "http://127.0.0.1:5173/dashboard"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def wait_for(check, label, timeout=60):
    deadline = time.monotonic() + timeout
    while True:
        if check():
            return
        if time.monotonic() >= deadline:
            raise RuntimeError(f"{label} did not become ready. See .runtime logs.")
        time.sleep(2)


def http_ok(url, service=None):
    try:
        with urllib.request.urlopen(url, timeout=3) as response:
            if service:
                return json.load(response).get("service") == service
            return response.status == 200
    except (OSError, ValueError, urllib.error.URLError):
        return False


def run_quiet(args, timeout=10):
    try:
        return (
            subprocess.run(
                args,
                cwd=ROOT,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                creationflags=HIDDEN,
                check=False,
            ).returncode
            == 0
        )
    except (OSError, subprocess.TimeoutExpired):
        return False


def start_background(args, name, env, cwd=ROOT):
    with (
        (RUNTIME / f"{name}.out.log").open("a") as out,
        (RUNTIME / f"{name}.err.log").open("a") as err,
    ):
        return subprocess.Popen(
            args,
            cwd=cwd,
            env=env,
            stdout=out,
            stderr=err,
            creationflags=HIDDEN,
        )


def local_environment():
    from dotenv import dotenv_values

    if not (ROOT / ".env").is_file():
        raise RuntimeError("Existing .env is missing. See DEVELOPMENT_SETUP.md.")
    env = os.environ.copy()
    env.update(
        {
            key: value
            for key, value in dotenv_values(ROOT / ".env").items()
            if value is not None
        }
    )
    # Reuse the native database already used by this workstation's API.
    # Never initialize a replacement database or switch to a Docker media volume.
    env.update(
        POSTGRES_HOST="127.0.0.1",
        POSTGRES_PORT="55432",
        POSTGRES_DB="mams_phase2",
        REDIS_HOST="127.0.0.1",
        REDIS_PORT="6379",
    )
    return env


def ensure_database(env):
    import psycopg

    def connected():
        try:
            with psycopg.connect(
                host=env["POSTGRES_HOST"],
                port=env["POSTGRES_PORT"],
                dbname=env["POSTGRES_DB"],
                user=env["POSTGRES_USER"],
                password=env["POSTGRES_PASSWORD"],
                connect_timeout=2,
            ) as connection:
                connection.execute("SELECT 1")
            return True
        except psycopg.Error:
            return False

    if not connected():
        base = RUNTIME / "postgresql-test"
        pg_ctl = base / "pgsql/bin/pg_ctl.exe"
        if not pg_ctl.is_file() or not (base / "data/PG_VERSION").is_file():
            raise RuntimeError(
                "Existing local PostgreSQL installation/data is missing."
            )
        if not run_quiet(
            [
                str(pg_ctl),
                "-D",
                str(base / "data"),
                "-l",
                str(base / "server.log"),
                "-o",
                "-h 127.0.0.1 -p 55432",
                "-w",
                "-t",
                "30",
                "start",
            ],
            timeout=35,
        ):
            raise RuntimeError(
                "PostgreSQL could not start. See .runtime/postgresql-test/server.log."
            )
        wait_for(connected, "PostgreSQL", 15)


def ensure_redis(env):
    from redis import Redis
    from redis.exceptions import RedisError

    def connected():
        try:
            with Redis(
                host="127.0.0.1",
                port=6379,
                password=env["REDIS_PASSWORD"],
                socket_connect_timeout=2,
                socket_timeout=2,
            ) as client:
                return client.ping()
        except RedisError:
            return False

    if connected():
        return
    docker = shutil.which("docker")
    if not docker:
        raise RuntimeError(
            "Docker Desktop is required for the existing local Redis setup."
        )

    def engine_ready():
        return run_quiet([docker, "info", "--format", "{{.ServerVersion}}"], timeout=5)

    if not engine_ready():
        candidates = [
            Path(os.environ.get("LOCALAPPDATA", ""))
            / "Programs/DockerDesktop/Docker Desktop.exe",
            Path(os.environ.get("ProgramFiles", ""))
            / "Docker/Docker/Docker Desktop.exe",
        ]
        desktop = next((path for path in candidates if path.is_file()), None)
        if not desktop:
            raise RuntimeError("Open Docker Desktop and run Start MAMS.cmd again.")
        start_background([str(desktop)], "docker-desktop", env)
        print(
            "Starting Docker Desktop (first start can take a few minutes)...",
            flush=True,
        )
        wait_for(engine_ready, "Docker Desktop", 180)
    compose = [
        docker,
        "compose",
        "--env-file",
        str(ROOT / ".env"),
        "-f",
        str(ROOT / "infrastructure/compose.yaml"),
        "up",
        "-d",
        "redis",
    ]
    with (RUNTIME / "redis-start.log").open("a") as log:
        result = subprocess.run(
            compose,
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=log,
            timeout=600,
            creationflags=HIDDEN,
            check=False,
        )
    if result.returncode:
        raise RuntimeError("Redis could not start. See .runtime/redis-start.log.")
    wait_for(connected, "Redis", 30)


def ensure_worker(env):
    os.environ.update(env)
    sys.path.insert(0, str(ROOT / "backend"))
    from config.celery import app

    def connected():
        return bool(app.control.inspect(timeout=2).ping())

    if not connected():
        start_background(
            [
                sys.executable,
                "-m",
                "celery",
                "-A",
                "config",
                "worker",
                "--pool=solo",
                "--concurrency=1",
                "--loglevel=info",
            ],
            "celery-worker",
            env,
            ROOT / "backend",
        )
        wait_for(connected, "Celery worker", 45)


def start(no_browser=False):
    RUNTIME.mkdir(exist_ok=True)
    env = local_environment()
    for name in ("ffmpeg", "ffprobe", "node"):
        if not shutil.which(name):
            raise RuntimeError(
                f"{name} is missing from PATH. See DEVELOPMENT_SETUP.md."
            )
    vite = ROOT / "frontend/node_modules/vite/bin/vite.js"
    if not vite.is_file():
        raise RuntimeError(
            "Existing frontend dependencies are missing. See DEVELOPMENT_SETUP.md."
        )
    print("Checking the existing PostgreSQL database...", flush=True)
    ensure_database(env)
    print("Checking Redis...", flush=True)
    ensure_redis(env)
    print("Checking the media worker...", flush=True)
    ensure_worker(env)
    print("Checking the API...", flush=True)
    live_url = "http://127.0.0.1:8000/api/health/live/"
    if not http_ok(live_url, "mams-api"):
        start_background(
            [
                sys.executable,
                "backend/manage.py",
                "runserver",
                "127.0.0.1:8000",
                "--noreload",
            ],
            "local-api",
            env,
        )
        wait_for(lambda: http_ok(live_url, "mams-api"), "MAMS API", 40)
    wait_for(
        lambda: http_ok("http://127.0.0.1:8000/api/health/ready/"),
        "API dependencies",
        15,
    )
    print("Checking the UI...", flush=True)
    if not http_ok(UI_URL):
        start_background(
            [shutil.which("node"), str(vite)], "local-ui", env, ROOT / "frontend"
        )
        wait_for(lambda: http_ok(UI_URL), "MAMS UI", 40)
    print(
        f"MAMS is ready: {UI_URL}\nKeep Docker Desktop running during use.", flush=True
    )
    if not no_browser:
        webbrowser.open(UI_URL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-browser", action="store_true", help="Check/start without opening a tab"
    )
    args = parser.parse_args()
    if os.name != "nt":
        print("This launcher is for the existing Windows development workstation.")
        return 1
    # Two double-clicks must not launch duplicate services concurrently.
    import msvcrt

    RUNTIME.mkdir(exist_ok=True)
    with (RUNTIME / "start-local.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            print("MAMS startup is already in progress. Please wait.")
            return 0
        try:
            start(args.no_browser)
            return 0
        except Exception as error:  # noqa: BLE001 -- launcher boundary must redact secrets
            # Do not print connection URLs or exception payloads that can contain secrets.
            message = (
                str(error) if type(error) is RuntimeError else type(error).__name__
            )
            print(f"MAMS startup failed: {message}")
            return 1
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


if __name__ == "__main__":
    raise SystemExit(main())
