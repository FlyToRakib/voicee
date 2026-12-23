"""Finds installed engines and keeps each engine's process running."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import struct
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np

from .config import Settings
from .errors import VoiceeError

log = logging.getLogger("voicee.engine")
HEAD = struct.Struct("<II")
MAX_FAILURES = 5


class EngineCrashed(VoiceeError):
    def __init__(
        self, message: str = "The speech engine stopped and is restarting. Try again."
    ) -> None:
        super().__init__(503, "engine_restarting", message, retry_after=5)


class Engine:
    """One model in its own process. Handles one request at a time."""

    def __init__(self, folder: Path, settings: Settings) -> None:
        self.folder = folder
        self.manifest = json.loads((folder / "engine.json").read_text(encoding="utf-8"))
        self.id: str = self.manifest["id"]
        self.sample_rate: int = self.manifest["sample_rate"]
        self.voices: dict[str, dict] = {v["id"]: v for v in self.manifest["voices"]}
        self.settings = settings
        self.device_choice: str = settings.device
        self.state = "stopped"
        self.progress: float | None = None
        self.error: str | None = None
        self.warning: str | None = None
        self.device: str | None = None
        self.device_name: str | None = None
        self.restarts = 0
        self.ready = asyncio.Event()
        self._failures = 0
        self._process: asyncio.subprocess.Process | None = None
        self._supervisor: asyncio.Task | None = None
        self._pending: dict[int, asyncio.Queue] = {}
        self._next_id = 0
        self._write_lock = asyncio.Lock()

    def _python(self) -> Path:
        if self.manifest.get("python") == "server":
            return Path(sys.executable)
        local = "Scripts/python.exe" if os.name == "nt" else "bin/python"
        return self.folder / ".venv" / local

    async def start(self) -> None:
        self._failures = 0
        self.error = None
        self.state = "starting"
        self._supervisor = asyncio.create_task(self._supervise())

    async def stop(self) -> None:
        if self._supervisor:
            self._supervisor.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._supervisor
            self._supervisor = None
        self.state = "stopped"

    async def restart(self, device: str | None = None) -> None:
        await self.stop()
        if device:
            self.device_choice = device
        await self.start()

    async def _supervise(self) -> None:
        while True:
            try:
                await self._run_process()
            except asyncio.CancelledError:
                raise
            except Exception as error:
                log.exception("engine %s could not start", self.id)
                self.error = str(error)
            self._failures += 1
            self.restarts += 1
            if self._failures >= MAX_FAILURES or self.error_is_permanent:
                self.state = "failed"
                log.error("engine %s failed: %s", self.id, self.error)
                return
            self.state = "restarting"
            await asyncio.sleep(min(self.settings.restart_delay * 2 ** (self._failures - 1), 30))

    @property
    def error_is_permanent(self) -> bool:
        return not self._python().exists()

    async def _run_process(self) -> None:
        python = self._python()
        if not python.exists():
            self.error = "This engine is not installed yet. Run the start script to install it."
            return
        model_dir = self.settings.data_dir / "models" / self.id
        model_dir.mkdir(parents=True, exist_ok=True)
        env = os.environ | {
            "VOICEE_MODEL_DIR": str(model_dir.resolve()),
            "VOICEE_DEVICE": self.device_choice,
            "PYTHONUTF8": "1",
            "PYTHONUNBUFFERED": "1",
            "HF_HUB_DISABLE_TELEMETRY": "1",
            "HF_HUB_DISABLE_SYMLINKS_WARNING": "1",
        }
        env.pop("VIRTUAL_ENV", None)
        self.state = "starting"
        process = await asyncio.create_subprocess_exec(
            str(python), "-m", self.manifest["module"],
            cwd=self.folder, env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )  # fmt: skip
        self._process = process
        tail: deque[str] = deque(maxlen=30)
        stderr = asyncio.create_task(self._read_stderr(process, tail))
        self._fatal: str | None = None
        try:
            await self._read_frames(process)
        finally:
            self._not_ready()
            self._process = None
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
            await process.wait()
            stderr.cancel()
            for queue in self._pending.values():
                queue.put_nowait(EngineCrashed())
            self._pending.clear()
        reason = tail[-1] if tail else f"exit code {process.returncode}"
        self.error = self._fatal or f"The speech engine stopped unexpectedly ({reason})."
        log.warning("engine %s stopped: %s", self.id, self.error)

    async def _read_stderr(self, process: asyncio.subprocess.Process, tail: deque) -> None:
        folder = self.settings.data_dir / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / f"{self.id}.log", "wb") as file:  # noqa: ASYNC230
            while line := await process.stderr.read(4096):
                file.write(line)
                file.flush()
                text = line.decode("utf-8", "replace").strip()
                tail.extend(part for part in text.splitlines() if part.strip())

    async def _read_frames(self, process: asyncio.subprocess.Process) -> None:
        reader = process.stdout
        while True:
            try:
                header_len, payload_len = HEAD.unpack(await reader.readexactly(HEAD.size))
                header = json.loads(await reader.readexactly(header_len))
                payload = await reader.readexactly(payload_len) if payload_len else b""
            except (asyncio.IncompleteReadError, ConnectionError):
                return
            event = header["event"]
            if event == "status":
                self.state = header["stage"]
                self.progress = header.get("progress")
            elif event == "ready":
                self.state = "ready"
                self.progress = None
                self.error = None
                self.device = header["device"]
                self.device_name = header["device_name"]
                self.warning = header.get("warning")
                self.ready.set()
                log.info("engine %s ready on %s", self.id, self.device_name)
            elif event == "fatal":
                self._fatal = header["message"]
            elif queue := self._pending.get(header.get("id")):
                queue.put_nowait((header, payload))

    def _not_ready(self) -> None:
        self.ready.clear()
        self.state = "restarting"

    def check_ready(self) -> None:
        if self.state == "ready":
            return
        if self.state in ("failed", "stopped"):
            raise VoiceeError(
                503, "engine_unavailable", self.error or "The speech engine is not running."
            )
        words = {"downloading": "is still downloading", "restarting": "is restarting"}
        raise VoiceeError(
            503,
            "engine_loading",
            f"The speech model {words.get(self.state, 'is still loading')}. Try again in a moment.",
            retry_after=5,
        )

    async def synthesize(self, text: str, voice: list, speed: float, lang: str) -> np.ndarray:
        """Generate one chunk. The scheduler guarantees calls do not overlap."""
        self.check_ready()
        self._next_id += 1
        request_id = self._next_id
        queue: asyncio.Queue = asyncio.Queue()
        self._pending[request_id] = queue
        header = json.dumps(
            {"op": "synthesize", "id": request_id, "text": text, "voice": voice,
             "speed": speed, "lang": lang}
        ).encode()  # fmt: skip
        parts: list[np.ndarray] = []
        process = self._process
        try:
            async with asyncio.timeout(self.settings.synthesis_timeout):
                try:
                    process.stdin.write(HEAD.pack(len(header), 0) + header)
                    await process.stdin.drain()
                except (ConnectionError, AttributeError, RuntimeError) as error:
                    raise EngineCrashed() from error
                while True:
                    item = await queue.get()
                    if isinstance(item, Exception):
                        raise item
                    event, payload = item
                    if event["event"] == "audio":
                        parts.append(np.frombuffer(payload, dtype=np.float32))
                    elif event["event"] == "done":
                        self._failures = 0
                        break
                    else:
                        raise VoiceeError(500, event["code"], event["message"])
        except TimeoutError:
            log.error("engine %s took too long, restarting it", self.id)
            self._not_ready()
            if process and process.returncode is None:
                process.kill()
            raise EngineCrashed("The speech engine took too long and is restarting.") from None
        finally:
            self._pending.pop(request_id, None)
        return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)


class Registry:
    def __init__(self, settings: Settings) -> None:
        folders = sorted(p.parent for p in settings.engines_dir.glob("*/engine.json"))
        self.engines = {e.id: e for e in (Engine(folder, settings) for folder in folders)}
        if not self.engines:
            raise RuntimeError(f"No speech engines were found in {settings.engines_dir}")
        self.default = next(iter(self.engines.values()))
        self.started = time.time()

    def get(self, name: str | None) -> Engine:
        if not name:
            return self.default
        for engine in self.engines.values():
            if name == engine.id or name in engine.manifest.get("aliases", []):
                return engine
        raise VoiceeError(
            404,
            "model_not_found",
            f"Model '{name}' does not exist. Available: {', '.join(self.engines)}.",
            "model",
        )
