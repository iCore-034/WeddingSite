from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = ROOT / "deploy_config.json"
COMPOSE_PATH = ROOT / "docker-compose.deploy.yml"
CADDYFILE_PATH = ROOT / "Caddyfile"


def run(command: list[str]) -> None:
    print("+", " ".join(command))
    subprocess.run(command, check=True, cwd=ROOT)


def docker_compose_command() -> list[str]:
    if shutil.which("docker") is not None:
        probe = subprocess.run(
            ["docker", "compose", "version"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        if probe.returncode == 0:
            return ["docker", "compose"]

    if shutil.which("docker-compose") is not None:
        probe = subprocess.run(
            ["docker-compose", "version"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        if probe.returncode == 0:
            return ["docker-compose"]

    raise SystemExit(
        "Docker Compose was not found. Install Docker Desktop or Docker Engine with Compose."
    )


def ensure_docker_engine_running() -> None:
    if shutil.which("docker") is None:
        raise SystemExit("Docker was not found. Install Docker Desktop or Docker Engine first.")

    probe = subprocess.run(
        ["docker", "info"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if probe.returncode == 0:
        return

    system = platform.system()
    if system == "Windows":
        raise SystemExit(
            "Docker is installed, but the Docker Desktop engine is not running.\n"
            "Start Docker Desktop, wait until it shows that Docker is running, and then run:\n"
            "python deploy.py start"
        )

    raise SystemExit(
        "Docker is installed, but the Docker daemon is not running.\n"
        "Start Docker and then run the command again."
    )


def load_config(config_path: Path) -> dict[str, str]:
    if not config_path.exists():
        raise SystemExit(
            f"Config file {config_path.name} was not found. "
            "Create it from deploy_config.example.json."
        )

    try:
        raw_config = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid JSON in {config_path.name}: {exc}") from exc

    if not isinstance(raw_config, dict):
        raise SystemExit(f"{config_path.name} must contain a JSON object.")

    domain = str(raw_config.get("domain", "")).strip().lower()
    email = str(raw_config.get("email", "")).strip().lower()

    if not domain or "." not in domain or "://" in domain or "/" in domain:
        raise SystemExit("Set a real domain name in deploy_config.json, for example wedding.example.com")

    if not email or "@" not in email:
        raise SystemExit("Set a valid email in deploy_config.json")

    return {"domain": domain, "email": email}


def caddyfile_text(config: dict[str, str]) -> str:
    domain = config["domain"]
    email = config["email"]

    return f"""{{
    email {email}
}}

https://{domain} {{
    encode gzip
    reverse_proxy app:8000
}}
"""


def compose_text() -> str:
    return """services:
  app:
    build:
      context: .
    container_name: wedding-site-app
    restart: unless-stopped
    expose:
      - "8000"
    volumes:
      - ./guest_submissions.json:/app/guest_submissions.json
      - ./photo_uploads:/app/photo_uploads

  caddy:
    image: caddy:2
    container_name: wedding-site-caddy
    restart: unless-stopped
    depends_on:
      - app
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - caddy_data:/data
      - caddy_config:/config

volumes:
  caddy_data:
  caddy_config:
"""


def ensure_guest_data_file() -> None:
    data_file = ROOT / "guest_submissions.json"
    if not data_file.exists():
        data_file.write_text("[]\n", encoding="utf-8")


def ensure_photo_upload_dir() -> None:
    (ROOT / "photo_uploads").mkdir(parents=True, exist_ok=True)


def prepare(config_path: Path) -> None:
    config = load_config(config_path)
    ensure_guest_data_file()
    ensure_photo_upload_dir()
    CADDYFILE_PATH.write_text(caddyfile_text(config), encoding="utf-8")
    COMPOSE_PATH.write_text(compose_text(), encoding="utf-8")
    print("Prepared Caddyfile and docker-compose.deploy.yml")


def start(config_path: Path) -> None:
    prepare(config_path)
    ensure_docker_engine_running()
    compose = docker_compose_command()
    run([*compose, "-f", str(COMPOSE_PATH.name), "up", "-d", "--build"])


def restart(config_path: Path) -> None:
    prepare(config_path)
    ensure_docker_engine_running()
    compose = docker_compose_command()
    run([*compose, "-f", str(COMPOSE_PATH.name), "restart"])


def stop() -> None:
    ensure_docker_engine_running()
    compose = docker_compose_command()
    run([*compose, "-f", str(COMPOSE_PATH.name), "down"])


def status() -> None:
    ensure_docker_engine_running()
    compose = docker_compose_command()
    run([*compose, "-f", str(COMPOSE_PATH.name), "ps"])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Prepare and run the wedding site with Docker, Caddy and automatic HTTPS."
    )
    parser.add_argument(
        "command",
        choices=["prepare", "start", "restart", "stop", "status"],
        help="Action to run.",
    )
    parser.add_argument(
        "--config",
        default=str(DEFAULT_CONFIG_PATH.name),
        help="Path to deploy_config.json",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config_path = ROOT / args.config

    if args.command == "prepare":
        prepare(config_path)
    elif args.command == "start":
        start(config_path)
    elif args.command == "restart":
        restart(config_path)
    elif args.command == "stop":
        stop()
    elif args.command == "status":
        status()


if __name__ == "__main__":
    main()
