import contextlib
import socket
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn

from voicee.config import Settings
from voicee.main import create_app

ENGINES = Path(__file__).parent / "engines"


class Server:
    """A real server on a real port, so streaming and WebSockets behave as they do in use."""

    def __init__(self, data_dir: Path, **options) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        options = {"engines_dir": ENGINES, "min_free_disk_mb": 0, "restart_delay": 0.1} | options
        self.app = create_app(Settings(_env_file=None, data_dir=data_dir, port=port, **options))
        config = uvicorn.Config(
            self.app, port=port, log_level="warning", timeout_graceful_shutdown=1
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.url = f"http://127.0.0.1:{port}"
        self.ws = f"ws://127.0.0.1:{port}/v1/realtime/speech"
        self.http = httpx.Client(base_url=self.url, timeout=30)

    @property
    def state(self):
        return self.app.state

    def start(self) -> "Server":
        self.thread.start()
        self.wait(lambda: self.http.get("/health/ready").status_code == 200)
        return self

    def stop(self) -> None:
        self.http.close()
        self.server.should_exit = True
        self.thread.join(15)

    @staticmethod
    def wait(check, timeout: float = 20) -> None:
        end = time.time() + timeout
        while time.time() < end:
            with contextlib.suppress(httpx.TransportError):
                if check():
                    return
            time.sleep(0.03)
        raise AssertionError("Timed out waiting")

    def job(self, job_id: str) -> dict:
        return self.http.get(f"/v1/jobs/{job_id}").json()

    def finish(self, job_id: str) -> dict:
        self.wait(lambda: self.job(job_id)["status"] not in ("queued", "running"))
        return self.job(job_id)


@pytest.fixture
def make_server(tmp_path):
    servers = []

    def make(**options) -> Server:
        server = Server(tmp_path / "data", **options)
        servers.append(server)
        return server.start()

    yield make
    for server in servers:
        if server.thread.is_alive():
            server.stop()


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    server = Server(tmp_path_factory.mktemp("data")).start()
    yield server
    server.stop()
