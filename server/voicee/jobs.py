"""Long voiceovers. Every finished chunk is saved, so a job survives a restart."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import shutil
import time
from collections import Counter
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import numpy as np

from .audio import EXTENSIONS, Encoder, peaks, silence, to_int16
from .config import Settings
from .engines import EngineCrashed
from .errors import VoiceeError, not_found
from .scheduler import JOB
from .speech import SpeechService, VoiceSpec
from .storage import Storage, new_id

log = logging.getLogger("voicee.jobs")
ACTIVE = ("queued", "running")
CHUNK_ATTEMPTS = 3


def make_title(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= 60 else line[:57].rsplit(" ", 1)[0] + "..."


class JobRunner:
    def __init__(self, settings: Settings, storage: Storage, speech: SpeechService) -> None:
        self.settings = settings
        self.storage = storage
        self.speech = speech
        self._wake = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._current: tuple[str, asyncio.Task] | None = None
        self._changed: asyncio.Event = asyncio.Event()
        self._readers: Counter[str] = Counter()

    # Lifecycle

    def start(self) -> None:
        self.storage.run("UPDATE jobs SET status = 'queued' WHERE status = 'running'")
        self._remove_leftovers()
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        for task in (self._current[1] if self._current else None, self._task):
            if task:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task

    def _remove_leftovers(self) -> None:
        """Delete working audio of finished jobs, and job records older than 30 days."""
        self.storage.run(
            "DELETE FROM jobs WHERE status NOT IN ('queued', 'running') AND finished < ?",
            time.time() - 30 * 86_400,
        )
        keep = {
            row["id"]
            for row in self.storage.rows("SELECT id FROM jobs WHERE status IN ('queued', 'failed')")
        }
        for folder in self.storage.jobs_dir.iterdir():
            if folder.is_dir() and folder.name.startswith("job_") and folder.name not in keep:
                shutil.rmtree(folder, ignore_errors=True)
        for archive in self.storage.jobs_dir.glob("*.zip"):
            archive.unlink(missing_ok=True)
        for partial in self.storage.audio_dir.glob("*.partial"):
            partial.unlink(missing_ok=True)

    # Creating and changing jobs

    def check_disk(self) -> None:
        free = shutil.disk_usage(self.storage.data_dir).free / 1_048_576
        if free < self.settings.min_free_disk_mb:
            raise VoiceeError(
                507, "disk_full", "The disk is almost full. Free some space and try again."
            )

    def create(self, items: list[dict], batch: bool) -> list[dict]:
        """Validate everything first, so a batch is accepted whole or not at all."""
        self.check_disk()
        batch_id = new_id("batch") if batch else None
        prepared = []
        for number, item in enumerate(items, 1):
            text = item["text"]
            try:
                if len(text) > self.settings.max_job_chars:
                    raise VoiceeError(
                        413, "input_too_long",
                        f"The text can have up to {self.settings.max_job_chars:,} characters.",
                        "input",
                    )  # fmt: skip
                spec = self.speech.resolve(item["model"], item["voice"], item["speed"])
                chunks = self.speech.plan(text, spec, item["paragraph_pause"])
            except VoiceeError as error:
                if batch:
                    error.message = f"Item {number}: {error.message}"
                raise
            prepared.append((item, spec, chunks))
        seq = (self.storage.row("SELECT MAX(seq) AS top FROM jobs")["top"] or 0) + 1
        ids = []
        for offset, (item, spec, chunks) in enumerate(prepared):
            job_id = new_id("job")
            options = {
                "model": spec.engine.id,
                "voice": spec.name,
                "speed": item["speed"],
                "format": item["format"],
                "paragraph_pause": item["paragraph_pause"],
            }
            self.storage.insert(
                "jobs", id=job_id, batch_id=batch_id, text=item["text"],
                title=item["title"] or make_title(item["text"]), settings=json.dumps(options),
                status="queued", chunks_total=len(chunks), created=time.time(), seq=seq + offset,
            )  # fmt: skip
            self.storage.insert_many(
                "job_chunks",
                [
                    {"job_id": job_id, "position": i, "text": c.text, "pause": c.pause}
                    for i, c in enumerate(chunks)
                ],
            )
            ids.append(job_id)
        self._wake.set()
        return [self.get(job_id) for job_id in ids]

    def get(self, job_id: str) -> dict:
        job = self.storage.row("SELECT * FROM jobs WHERE id = ?", job_id)
        if not job:
            raise not_found("job")
        return job

    def cancel(self, job_id: str) -> dict:
        job = self.get(job_id)
        if job["status"] in ACTIVE:
            self._finish(job_id, "cancelled")
            if self._current and self._current[0] == job_id:
                self._current[1].cancel()
            self._clean(job_id)
        return self.get(job_id)

    def retry(self, job_id: str) -> dict:
        job = self.get(job_id)
        if job["status"] not in ("failed", "cancelled"):
            raise VoiceeError(409, "job_not_retryable", "Only a stopped job can be retried.")
        folder = self._folder(job_id)
        for row in self.storage.rows(
            "SELECT position FROM job_chunks WHERE job_id = ? AND done = 1", job_id
        ):
            if not (folder / f"{row['position']:06}.pcm").exists():
                self.storage.run(
                    "UPDATE job_chunks SET done = 0 WHERE job_id = ? AND position = ?",
                    job_id, row["position"],
                )  # fmt: skip
        self.storage.run(
            "UPDATE jobs SET status = 'queued', error = NULL, finished = NULL, chunks_done = "
            "(SELECT COUNT(*) FROM job_chunks WHERE job_id = ? AND done = 1) WHERE id = ?",
            job_id, job_id,
        )  # fmt: skip
        self._wake.set()
        self._notify()
        return self.get(job_id)

    def _finish(self, job_id: str, status: str, error: str | None = None) -> None:
        self.storage.run(
            "UPDATE jobs SET status = ?, error = ?, finished = ? WHERE id = ?",
            status, error, time.time(), job_id,
        )  # fmt: skip
        self._notify()

    # Following progress

    def _notify(self) -> None:
        self._changed.set()
        self._changed = asyncio.Event()

    async def events(self, job_id: str) -> AsyncIterator[dict]:
        """Yield the job after every change until it stops."""
        while True:
            changed = self._changed
            job = self.get(job_id)
            yield job
            if job["status"] not in ACTIVE:
                return
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(changed.wait(), 15)

    async def follow_audio(self, job_id: str) -> AsyncIterator[np.ndarray]:
        """Yield audio while the job is still running, starting from the beginning."""
        self._readers[job_id] += 1
        try:
            for row in self.storage.rows(
                "SELECT position, pause FROM job_chunks WHERE job_id = ? ORDER BY position", job_id
            ):
                while True:
                    changed = self._changed
                    path = self._folder(job_id) / f"{row['position']:06}.pcm"
                    if path.exists():
                        break
                    if self.get(job_id)["status"] not in ACTIVE:
                        return
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(changed.wait(), 15)
                yield self._load(path, row["pause"], self.speech.registry.default.sample_rate)
        finally:
            self._readers[job_id] -= 1
            job = self.storage.row("SELECT status FROM jobs WHERE id = ?", job_id)
            if not job or job["status"] in ("completed", "cancelled"):
                self._clean(job_id)

    # Running

    def _folder(self, job_id: str) -> Path:
        return self.storage.jobs_dir / job_id

    def _clean(self, job_id: str) -> None:
        if self._readers[job_id] <= 0:
            self._readers.pop(job_id, None)
            shutil.rmtree(self._folder(job_id), ignore_errors=True)

    @staticmethod
    def _load(path: Path, pause: float, rate: int) -> np.ndarray:
        samples = np.fromfile(path, dtype="<i2").astype(np.float32) / 32767
        return np.concatenate([samples, silence(pause, rate)]) if pause else samples

    async def _run(self) -> None:
        while True:
            self._wake.clear()
            job = self.storage.row(
                "SELECT * FROM jobs WHERE status = 'queued' ORDER BY seq LIMIT 1"
            )
            if not job:
                await self._wake.wait()
                continue
            task = asyncio.create_task(self._process(job))
            self._current = (job["id"], task)
            try:
                await asyncio.wait({task})
                stopped = self.get(job["id"])["status"] not in ACTIVE
                if not task.cancelled() and (error := task.exception()) and not stopped:
                    if not isinstance(error, VoiceeError):
                        log.error("job %s failed", job["id"], exc_info=error)
                    message = (
                        error.message
                        if isinstance(error, VoiceeError)
                        else "Something went wrong while making this voiceover."
                    )
                    self._finish(job["id"], "failed", message)
            finally:
                self._current = None

    async def _process(self, job: dict) -> None:
        job_id = job["id"]
        options = json.loads(job["settings"])
        spec = self.speech.resolve(options["model"], options["voice"], options["speed"])
        folder = self._folder(job_id)
        folder.mkdir(exist_ok=True)
        # Loading the model is waiting, not generating, so the clock starts after it.
        await self._wait_for_engine(spec)
        started = time.perf_counter()

        def spent() -> float:
            """Generation time so far, including work done before a restart or retry."""
            return job["generation_seconds"] + time.perf_counter() - started

        self.storage.run("UPDATE jobs SET status = 'running' WHERE id = ?", job_id)
        self._notify()
        for row in self.storage.rows(
            "SELECT * FROM job_chunks WHERE job_id = ? AND done = 0 ORDER BY position", job_id
        ):
            if row["position"] % 50 == 0:
                self.check_disk()
            samples = await self._chunk(row["text"], spec)
            path = folder / f"{row['position']:06}.pcm"
            partial = path.with_suffix(".partial")
            partial.write_bytes(to_int16(samples).tobytes())
            partial.replace(path)
            self.storage.run(
                "UPDATE job_chunks SET done = 1 WHERE job_id = ? AND position = ?",
                job_id, row["position"],
            )  # fmt: skip
            self.storage.run(
                "UPDATE jobs SET generation_seconds = ?, chunks_done = "
                "(SELECT COUNT(*) FROM job_chunks WHERE job_id = ? AND done = 1) WHERE id = ?",
                spent(), job_id, job_id,
            )  # fmt: skip
            self._notify()
        await self._assemble(job, options, spec, spent)

    async def _chunk(self, text: str, spec: VoiceSpec) -> np.ndarray:
        for attempt in range(1, CHUNK_ATTEMPTS + 1):
            await self._wait_for_engine(spec)
            try:
                return await self.speech.chunk(text, spec, JOB)
            except EngineCrashed:
                if attempt == CHUNK_ATTEMPTS:
                    raise VoiceeError(
                        500, "engine_crashed", "The speech engine kept stopping on this text."
                    ) from None
                await asyncio.sleep(0.2)
            except VoiceeError as error:
                if error.code != "engine_loading":
                    raise
        raise VoiceeError(503, "engine_unavailable", "The speech engine did not become ready.")

    @staticmethod
    async def _wait_for_engine(spec: VoiceSpec) -> None:
        while not spec.engine.ready.is_set():
            if spec.engine.state == "failed":
                spec.engine.check_ready()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(spec.engine.ready.wait(), 1)

    async def _assemble(
        self, job: dict, options: dict, spec: VoiceSpec, spent: Callable[[], float]
    ) -> None:
        generation_id = new_id("gen")
        fmt = options["format"]
        name = f"{generation_id}.{EXTENSIONS.get(fmt, fmt)}"
        final = self.storage.audio_dir / name
        partial = final.with_name(name + ".partial")
        rate = spec.engine.sample_rate
        rows = self.storage.rows(
            "SELECT position, pause FROM job_chunks WHERE job_id = ? ORDER BY position", job["id"]
        )
        folder = self._folder(job["id"])

        def build() -> tuple[float, list[float]]:
            encoder = Encoder(fmt, rate, partial)
            total, levels = 0, []
            for row in rows:
                samples = self._load(folder / f"{row['position']:06}.pcm", row["pause"], rate)
                total += len(samples)
                # A coarse outline keeps memory flat for very long scripts.
                step = rate // 50
                padded = np.pad(np.abs(samples), (0, -len(samples) % step))
                levels.append(padded.reshape(-1, step).max(axis=1))
                encoder.encode(samples)
            encoder.finish()
            return total / rate, peaks(np.concatenate(levels))

        try:
            duration, outline = await asyncio.to_thread(build)
        except BaseException:
            # On cancel the file can still be open. Startup removes any leftovers.
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)
            raise
        partial.replace(final)
        seconds = spent()
        self.storage.insert(
            "generations", id=generation_id, title=job["title"], text=job["text"],
            engine=spec.engine.id, voice=options["voice"], settings=job["settings"], format=fmt,
            duration=duration, size=final.stat().st_size, peaks=json.dumps(outline), file=name,
            created=time.time(), generation_seconds=seconds,
        )  # fmt: skip
        self.storage.run(
            "UPDATE jobs SET generation_id = ?, generation_seconds = ? WHERE id = ?",
            generation_id, seconds, job["id"],
        )  # fmt: skip
        self._finish(job["id"], "completed")
        self._clean(job["id"])
