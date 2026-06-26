#!/usr/bin/env python3
"""
One-command launcher for Deloitte.

What this does, in order:
  1. Creates a Python virtual environment at .venv (if it doesn't exist).
  2. Installs requirements.txt into that venv.
  3. Makes sure backend/.env exists (copies .env.example -> backend/.env if
     missing, so the app at least starts).
  4. Starts the FastAPI app with uvicorn, which also serves the frontend
     from frontend/dist/.

There is no frontend build step — frontend/dist/ is plain HTML/JS that
loads React, Tailwind, and Babel from a CDN at runtime, so nothing needs
to be compiled with npm/node.

Usage:
    python run.py
"""
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
BACKEND_DIR = ROOT / "backend"
ENV_FILE = BACKEND_DIR / ".env"
ENV_EXAMPLE = ROOT / ".env.example"


def step(msg: str) -> None:
    print(f"\n=== {msg} ===", flush=True)


def venv_python() -> Path:
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def ensure_venv() -> None:
    if venv_python().exists():
        step(f"Using existing virtual environment at {VENV_DIR}")
        return
    step(f"Creating virtual environment at {VENV_DIR}")
    venv.EnvBuilder(with_pip=True, clear=False).create(VENV_DIR)


TRUSTED_HOSTS = ["pypi.org", "files.pythonhosted.org", "pypi.python.org"]


def _pip_install(args: list[str]) -> None:
    """
    Run a pip install, falling back to --trusted-host on every known PyPI
    host if the plain install fails with an SSL verification error. This
    happens on a lot of Windows machines behind a corporate proxy or an
    antivirus product (Kaspersky, ESET, Avast, etc.) that does HTTPS
    inspection — pip can't validate the intercepted certificate chain
    against its bundled CA list. --trusted-host tells pip to skip cert
    verification for those specific hosts only; it does not weaken anything
    else on the machine.
    """
    base = [str(venv_python()), "-m", "pip", "install"]
    result = subprocess.run(base + args, capture_output=True, text=True)
    if result.returncode == 0:
        if result.stdout:
            print(result.stdout, end="")
        return

    combined = (result.stdout or "") + (result.stderr or "")
    if "CERTIFICATE_VERIFY_FAILED" in combined or "SSLError" in combined:
        step("SSL verification failed — retrying with --trusted-host (common on corporate/antivirus networks)")
        trusted_flags = []
        for host in TRUSTED_HOSTS:
            trusted_flags += ["--trusted-host", host]
        retry = subprocess.run(base + args + trusted_flags)
        if retry.returncode == 0:
            return
        raise subprocess.CalledProcessError(retry.returncode, base + args + trusted_flags)

    print(combined)
    raise subprocess.CalledProcessError(result.returncode, base + args)


def install_requirements() -> None:
    if not REQUIREMENTS.exists():
        step(f"WARNING: {REQUIREMENTS} not found — skipping dependency install")
        return
    step("Installing backend dependencies (first run can take a few minutes)")
    _pip_install(["--upgrade", "pip", "--quiet"])
    _pip_install(["-r", str(REQUIREMENTS)])


def ensure_env_file() -> None:
    if ENV_FILE.exists():
        step(f"Found existing {ENV_FILE}")
        return
    if ENV_EXAMPLE.exists():
        step(f"{ENV_FILE} not found — copying from .env.example")
        shutil.copy(ENV_EXAMPLE, ENV_FILE)
        print(
            f"!! Created {ENV_FILE} from the example template — "
            "open it and fill in GROQ_API_KEY before running again.",
            flush=True,
        )
    else:
        step(f"WARNING: {ENV_FILE} not found and no .env.example to copy from")


def run_server() -> None:
    port = os.environ.get("PORT", "8001")
    step(f"Starting Deloitte — open http://localhost:{port} in your browser")
    print(
        "IMPORTANT: open http://localhost:" + port + " (NOT http://0.0.0.0:" + port + " — "
        "that address is printed below by uvicorn because it's listening on "
        "every network interface, but it is not something a browser can "
        "open; your browser needs localhost or 127.0.0.1 instead).\n"
        "Tip: Redis is optional — if it isn't running, sessions fall back "
        "to in-memory storage automatically for this demo.\n"
        "Tip: INSTAFINANCIALS_API_KEY can stay blank — financials just come "
        "from what the founder reports during the chat instead.\n",
        flush=True,
    )
    try:
        subprocess.run(
            [
                str(venv_python()),
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "0.0.0.0",
                "--port",
                port,
            ],
            cwd=str(BACKEND_DIR),
            check=True,
        )
    except subprocess.CalledProcessError:
        print(
            f"\n!! uvicorn exited with an error. The most common cause is that "
            f"port {port} is already in use — usually another copy of this "
            f"app (run.py) still running in a different terminal window.\n"
            f"   - Close any other terminal that's running this app, then try again.\n"
            f"   - Or check what's using the port: open Command Prompt and run "
            f"`netstat -ano | findstr :{port}`, note the PID in the last "
            f"column, then `taskkill /PID <that number> /F`.\n"
            f"   - Or use a different port: `set PORT=8002` then `python run.py` "
            f"(cmd.exe), or `$env:PORT=8002; python run.py` (PowerShell).\n",
            flush=True,
        )
        sys.exit(1)


def main() -> None:
    ensure_venv()
    install_requirements()
    ensure_env_file()
    try:
        run_server()
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
