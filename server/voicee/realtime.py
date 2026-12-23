"""Two-way speech for live conversation. Text comes in as it is written, audio goes out at once."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from dataclasses import dataclass, field

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .audio import REALTIME_FORMATS, RealtimeEncoder, silence
from .errors import VoiceeError
from .scheduler import REALTIME
from .speech import FIRST_AUDIO, SpeechService, VoiceSpec
from .text import Chunk, StreamChunker

log = logging.getLogger("voicee.realtime")
IDLE_FLUSH = 0.35  # Seconds to wait before speaking a finished sentence with nothing after it.
SEND_TIMEOUT = 20
FRAME_SECONDS = 0.1
MAX_BUFFERED_TEXT = 20_000


class StartMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: str = "start"
    model: str | None = None
    voice: str | None = None
    speed: float = 1.0
    format: str = "pcm_s16le"
    sample_rate: int = 24_000


class TextMessage(BaseModel):
    text: str
    utterance_id: str = Field("default", max_length=100)


@dataclass
class Utterance:
    id: str
    chunker: StreamChunker
    chunks: asyncio.Queue = field(default_factory=asyncio.Queue)  # Chunk, or None at the end.
    cancelled: bool = False
    flushed: bool = False
    waiting: int = 0
    first_text: float | None = None

    def put(self, chunks: list[Chunk]) -> None:
        for chunk in chunks:
            if self.first_text is None:
                self.first_text = time.perf_counter()
            self.waiting += len(chunk.text)
            self.chunks.put_nowait(chunk)


class RealtimeSession:
    def __init__(self, socket: WebSocket, speech: SpeechService) -> None:
        self.socket = socket
        self.speech = speech
        self.spec: VoiceSpec
        self.config: StartMessage
        self.queue: asyncio.Queue[Utterance] = asyncio.Queue()
        self.open: dict[str, Utterance] = {}
        self.current: Utterance | None = None
        self.task: asyncio.Task | None = None
        self.idle: asyncio.TimerHandle | None = None

    async def run(self) -> None:
        await self.configure(await self.receive())
        ready = {"type": "ready", "voice": self.spec.name, "model": self.spec.engine.id}
        sound = {"format": self.config.format, "sample_rate": self.config.sample_rate}
        await self.send(ready | sound)
        speaker = asyncio.create_task(self.speak_all())
        reader = asyncio.create_task(self.read_all())
        try:
            done, _ = await asyncio.wait({speaker, reader}, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            if self.idle:
                self.idle.cancel()
            tasks = [task for task in (speaker, reader, self.task) if task]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def configure(self, message: dict) -> None:
        if message.get("type") != "start":
            raise VoiceeError(400, "start_required", "The first message must be 'start'.")
        try:
            config = StartMessage(**message)
        except ValidationError as error:
            detail = error.errors()[0]
            raise VoiceeError(
                400, "invalid_message", f"{'.'.join(map(str, detail['loc']))}: {detail['msg']}"
            ) from None
        if config.format not in REALTIME_FORMATS:
            raise VoiceeError(
                400, "invalid_format", f"Format must be one of: {', '.join(REALTIME_FORMATS)}."
            )
        rates = (8000,) if config.format in ("mulaw", "alaw") else (8000, 16_000, 24_000)
        if config.sample_rate not in rates:
            if "sample_rate" in config.model_fields_set or len(rates) > 1:
                raise VoiceeError(
                    400, "invalid_sample_rate",
                    f"Sample rate for {config.format} must be: {', '.join(map(str, rates))}.",
                )  # fmt: skip
            config.sample_rate = rates[0]
        self.spec = self.speech.resolve(config.model, config.voice, config.speed)
        self.spec.engine.check_ready()
        self.config = config

    async def receive(self) -> dict:
        try:
            message = json.loads(await self.socket.receive_text())
            if not isinstance(message, dict):
                raise ValueError
        except (ValueError, KeyError):
            raise VoiceeError(400, "invalid_message", "Messages must be JSON objects.") from None
        return message

    async def send(self, message: dict | bytes) -> None:
        # A client that stops reading must not hold memory forever.
        async with asyncio.timeout(SEND_TIMEOUT):
            if isinstance(message, bytes):
                await self.socket.send_bytes(message)
            else:
                await self.socket.send_text(json.dumps(message))

    async def read_all(self) -> None:
        while True:
            try:
                message = await self.receive()
                if not await self.handle(message):
                    return
            except VoiceeError as error:
                await self.send_error(error)

    async def send_error(self, error: VoiceeError, utterance_id: str | None = None) -> None:
        await self.send({"type": "error", "code": error.code, "message": error.message,
                         "utterance_id": utterance_id})  # fmt: skip

    async def handle(self, message: dict) -> bool:
        kind = message.get("type")
        if kind == "text":
            try:
                item = TextMessage(
                    **{k: message[k] for k in ("text", "utterance_id") if k in message}
                )
            except ValidationError:
                raise VoiceeError(400, "invalid_message", "'text' must be a string.") from None
            self.add_text(item)
        elif kind == "flush":
            self.flush(message.get("utterance_id"))
        elif kind == "cancel":
            await self.cancel(message.get("utterance_id"))
        elif kind == "ping":
            await self.send({"type": "pong"})
        elif kind == "close":
            return False
        else:
            raise VoiceeError(400, "invalid_message", f"Unknown message type: {kind}.")
        return True

    def add_text(self, item: TextMessage) -> None:
        waiting = sum(u.waiting for u in self.open.values())
        if waiting + len(item.text) > MAX_BUFFERED_TEXT:
            raise VoiceeError(429, "text_buffer_full", "Too much text is waiting to be spoken.")
        utterance = self.open.get(item.utterance_id)
        if not utterance or utterance.flushed:
            # Starting a new utterance finishes the previous one.
            self.flush(None)
            utterance = Utterance(item.utterance_id, StreamChunker(self.spec.rules["max_chars"]))
            self.open[item.utterance_id] = utterance
            self.queue.put_nowait(utterance)
        utterance.put(utterance.chunker.feed(item.text))
        if self.idle:
            self.idle.cancel()
        if utterance.chunker.looks_finished():
            loop = asyncio.get_running_loop()
            self.idle = loop.call_later(
                IDLE_FLUSH, lambda: utterance.put(utterance.chunker.flush())
            )

    def flush(self, utterance_id: str | None) -> None:
        for utterance in list(self.open.values()):
            if utterance_id in (None, utterance.id) and not utterance.flushed:
                utterance.put(utterance.chunker.flush())
                utterance.flushed = True
                utterance.chunks.put_nowait(None)

    async def cancel(self, utterance_id: str | None) -> None:
        for utterance in list(self.open.values()):
            if utterance_id not in (None, utterance.id):
                continue
            utterance.cancelled = True
            utterance.flushed = True
            utterance.chunks.put_nowait(None)
            self.open.pop(utterance.id, None)
            if utterance is self.current and self.task:
                # Wait for the speaker to stop, so no audio can follow the confirmation.
                self.task.cancel()
                await asyncio.gather(self.task, return_exceptions=True)
            await self.send({"type": "cancelled", "utterance_id": utterance.id})

    async def speak_all(self) -> None:
        while True:
            utterance = await self.queue.get()
            if utterance.cancelled:
                continue
            self.current = utterance
            self.task = asyncio.create_task(self.speak(utterance))
            await asyncio.wait({self.task})
            self.current = None
            if self.open.get(utterance.id) is utterance:
                self.open.pop(utterance.id)
            if self.task.cancelled():
                continue
            error = self.task.exception()
            if isinstance(error, VoiceeError):
                utterance.cancelled = utterance.flushed = True
                await self.send_error(error, utterance.id)
            elif error:
                raise error

    async def speak(self, utterance: Utterance) -> None:
        source_rate = self.spec.engine.sample_rate
        encoder = RealtimeEncoder(self.config.format, source_rate, self.config.sample_rate)
        width = 1 if self.config.format != "pcm_s16le" else 2
        size = int(self.config.sample_rate * FRAME_SECONDS) * width
        # One finished chunk waits here while the previous one is sent, which prevents gaps.
        ready: asyncio.Queue = asyncio.Queue(maxsize=2)

        async def generate() -> None:
            while chunk := await utterance.chunks.get():
                text = self.speech.clean(chunk.text, self.spec)
                samples = await self.speech.chunk(text, self.spec, REALTIME)
                utterance.waiting -= len(chunk.text)
                await ready.put((samples, chunk.pause))
            await ready.put(None)

        async def deliver() -> None:
            started = False
            sent = 0
            while item := await ready.get():
                samples, pause = item
                if not started:
                    started = True
                    FIRST_AUDIO.labels("realtime").observe(
                        time.perf_counter() - utterance.first_text
                    )
                    await self.send({"type": "audio_start", "utterance_id": utterance.id})
                for part in (samples, silence(pause, source_rate)):
                    data = encoder.encode(part)
                    for at in range(0, len(data), size):
                        await self.send(data[at : at + size])
                    sent += len(data)
            if not started:
                await self.send({"type": "audio_start", "utterance_id": utterance.id})
            if tail := encoder.encode(silence(0, source_rate), last=True):
                await self.send(tail)
                sent += len(tail)
            await self.send(
                {"type": "audio_end", "utterance_id": utterance.id,
                 "duration": round(sent / width / self.config.sample_rate, 3)}
            )  # fmt: skip

        try:
            async with asyncio.TaskGroup() as group:
                group.create_task(generate())
                group.create_task(deliver())
        except* VoiceeError as errors:
            raise errors.exceptions[0] from None


async def serve(socket: WebSocket, speech: SpeechService, minutes: int) -> None:
    session = RealtimeSession(socket, speech)
    try:
        async with asyncio.timeout(minutes * 60):
            await session.run()
        await socket.close()
    except (WebSocketDisconnect, RuntimeError):
        pass  # The client left.
    except VoiceeError as error:
        with contextlib.suppress(Exception):
            await session.send_error(error)
            await socket.close(1008, error.code)
    except (TimeoutError, ExceptionGroup) as error:
        log.info("realtime session ended: %s", type(error).__name__)
        with contextlib.suppress(Exception):
            await socket.close(1001)
