"""Run the December demo against a disposable local PostgreSQL container."""
import argparse
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import tempfile
import time

BACKEND = Path(__file__).resolve().parents[1]
DATABASE = "transporte_demo_test"


def port_number(value):
    try:
        port = int(value)
        if 1 <= port <= 65535:
            return port
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("port must be between 1 and 65535")


def terminated(signum, frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=port_number, default=8003, help="local API port (default: 8003)")
    args = parser.parse_args()
    python = BACKEND / ".venv/bin/python"
    if not python.is_file():
        print("Create backend/.venv and install the demo dependencies first; see README.md.", file=sys.stderr)
        return 1

    name = "transporte-demo-" + secrets.token_hex(12)
    password = secrets.token_hex(24)
    env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG", "SYSTEMROOT") if key in os.environ}
    env.update(POSTGRES_USER="demo", POSTGRES_PASSWORD=password, POSTGRES_DB=DATABASE)
    docker = ["docker", "--host", "unix:///var/run/docker.sock"]
    started = False
    status = 0
    step = "starting PostgreSQL with local Docker"
    previous = signal.signal(signal.SIGTERM, terminated)
    try:
        # A unique name lets cleanup target only this invocation, including a failed run.
        started = True
        subprocess.run([*docker, "run", "-d", "--rm", "--name", name,
                        "-e", "POSTGRES_USER", "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_DB",
                        "-p", "127.0.0.1::5432", "postgres:18-alpine"],
                       env=env, check=True, stdout=subprocess.DEVNULL, timeout=120)
        address = subprocess.run([*docker, "port", name, "5432/tcp"], check=True,
                                 capture_output=True, text=True, timeout=10, env=env).stdout.strip()
        prefix = "127.0.0.1:"
        if not address.startswith(prefix) or not address[len(prefix):].isdigit() or not 1 <= int(address[len(prefix):]) <= 65535:
            raise RuntimeError("Docker did not provide a single loopback PostgreSQL address")
        deadline = time.monotonic() + 60
        step = "waiting for PostgreSQL"
        while True:
            ready = subprocess.run([*docker, "exec", name, "pg_isready", "-h", "127.0.0.1",
                                    "-U", "demo", "-d", DATABASE],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, env=env)
            if ready.returncode == 0:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError("PostgreSQL readiness timed out")
            time.sleep(0.5)
        url = f"postgresql+asyncpg://demo:{password}@{address}/{DATABASE}"
        env.update(DATABASE_URL=url, ALEMBIC_DATABASE_URL=url, ENVIRONMENT="test",
                   DEBUG="false", SCHEDULER_ENABLED="false", JWT_SECRET=secrets.token_hex(32),
                   PYTHONPATH=str(BACKEND / "src"), PYTHONDONTWRITEBYTECODE="1")
        # Settings reads .env and ../.env relative to cwd: use a fresh nested directory.
        with tempfile.TemporaryDirectory(prefix="transporte-demo-") as temporary:
            work = Path(temporary) / "work"
            work.mkdir()
            commands = [
                [str(python), "-m", "alembic", "-c", str(BACKEND / "alembic.ini"), "upgrade", "head"],
                [str(python), str(BACKEND / "scripts/seed_dev.py"), "--diciembre-2026", "--confirmar-base", DATABASE],
                [str(python), "-m", "uvicorn", "main:app", "--app-dir", str(BACKEND / "src"), "--host", "127.0.0.1", "--port", str(args.port)],
            ]
            for step, command in zip(("applying migrations", "loading the seed"), commands[:2]):
                # Do not emit database URLs that may appear in exception traces.
                subprocess.run(command, cwd=work, env=env, check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            step = "running the API"
            api_env = env.copy()
            # Forward only the optional public OAuth client ID, and only to the API.
            google_client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
            if google_client_id:
                api_env["GOOGLE_CLIENT_ID"] = google_client_id
            print(f"December demo seed loaded. Starting API at http://127.0.0.1:{args.port}.", flush=True)
            subprocess.run(commands[2], cwd=work, env=api_env, check=True)
    except (OSError, subprocess.SubprocessError, RuntimeError) as error:
        print(f"Demo failed while {step}: {type(error).__name__}", file=sys.stderr)
        status = 1
    except KeyboardInterrupt:
        print("Stopping demo.", file=sys.stderr)
        status = 130
    finally:
        if started:
            try:
                subprocess.run([*docker, "stop", name], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=20, check=True, env=env)
            except (OSError, subprocess.SubprocessError):
                print(f"Could not stop demo container {name}; check Docker.", file=sys.stderr)
                status = 1
        signal.signal(signal.SIGTERM, previous)
    return status


if __name__ == "__main__":
    sys.exit(main())
