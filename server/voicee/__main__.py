"""Command line: `voicee` starts the server, `voicee create-key` makes an API key."""

from __future__ import annotations

import argparse
import logging
import mimetypes
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from .auth import ROLES, Auth
from .config import Settings
from .main import create_app
from .storage import Storage


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="voicee", description="Local text-to-speech studio and API"
    )
    commands = parser.add_subparsers(dest="command")
    parser.add_argument("--open", action="store_true", help="open the web app in a browser")
    key = commands.add_parser("create-key", help="create an API key")
    key.add_argument("name")
    key.add_argument("--role", choices=ROLES, default="speech")
    args = parser.parse_args()
    settings = Settings()
    if args.command == "create-key":
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        print(Auth(settings, Storage(settings.data_dir)).create_key(args.name, args.role)[1])
        return
    serve(settings, args.open)


def serve(settings: Settings, open_browser: bool) -> None:
    logging.basicConfig(
        level=settings.log_level.upper(), format="%(asctime)s %(levelname)-7s %(name)s  %(message)s"
    )
    # Windows can map .js to text/plain in its registry, which browsers then refuse to run.
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("font/woff2", ".woff2")
    shown = "127.0.0.1" if settings.host in ("0.0.0.0", "::") else settings.host
    address = f"http://{shown}:{settings.port}"
    with socket.socket() as probe:
        probe.settimeout(1)
        if probe.connect_ex((shown, settings.port)) == 0:
            sys.exit(
                f"Port {settings.port} is already in use. Voicee may already be running at "
                f"{address}. To use another port, set VOICEE_PORT."
            )
    print(f"\n  Voicee is starting at {address}\n  Press Ctrl+C to stop.\n", flush=True)
    if open_browser:
        threading.Thread(target=_open_when_ready, args=(address,), daemon=True).start()
    uvicorn.run(
        create_app(settings), host=settings.host, port=settings.port,
        log_level="warning", access_log=False, timeout_graceful_shutdown=3,
        ws_max_size=1_048_576,
    )  # fmt: skip


def _open_when_ready(address: str) -> None:
    for _ in range(60):
        try:
            with urllib.request.urlopen(f"{address}/health/live", timeout=1):
                webbrowser.open(address)
                return
        except OSError:
            time.sleep(0.5)


if __name__ == "__main__":
    main()
