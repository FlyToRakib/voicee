"""Resolves voices, prepares text and turns chunks into audio."""

from __future__ import annotations

import difflib
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass

import numpy as np
from prometheus_client import Counter, Histogram

from .audio import silence, trim_silence
from .engines import Engine, Registry
from .errors import VoiceeError
from .scheduler import DIRECT, JOB, REALTIME, Scheduler
from .storage import Storage
from .text import Chunk, apply_dictionary, chunk_text, has_speech, normalize

LABELS = {REALTIME: "realtime", DIRECT: "direct", JOB: "job"}
FIRST_AUDIO = Histogram(
    "voicee_first_audio_seconds", "Time from request to first audio", ["kind"],
    buckets=(0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 1, 2, 5, 10, 30),
)  # fmt: skip
SYNTH_SECONDS = Counter("voicee_synthesis_seconds_total", "Time spent generating", ["kind"])
AUDIO_SECONDS = Counter("voicee_audio_seconds_total", "Audio generated", ["kind"])
ERRORS = Counter("voicee_synthesis_errors_total", "Failed chunks", ["kind"])

BLEND_PART = re.compile(r"^\s*([\w-]+)\s*(?:\(\s*(\d+(?:\.\d+)?)\s*\))?\s*$")
MAX_BLEND = 4


@dataclass(frozen=True, slots=True)
class VoiceSpec:
    engine: Engine
    name: str
    parts: tuple[tuple[str, float], ...]
    language: str
    speed: float

    @property
    def rules(self) -> dict:
        return self.engine.manifest["languages"][self.language]


class SpeechService:
    def __init__(self, registry: Registry, scheduler: Scheduler, storage: Storage) -> None:
        self.registry = registry
        self.scheduler = scheduler
        self.storage = storage

    def resolve(self, model: str | None, voice: str | None, speed: float = 1.0) -> VoiceSpec:
        engine = self.registry.get(model)
        limits = engine.manifest["capabilities"]
        if not limits["speed_min"] <= speed <= limits["speed_max"]:
            raise VoiceeError(
                400, "invalid_speed",
                f"Speed must be between {limits['speed_min']} and {limits['speed_max']}.", "speed",
            )  # fmt: skip
        voice = voice or engine.manifest["default_voice"]
        sections = voice.split("+")
        if len(sections) > MAX_BLEND:
            raise VoiceeError(
                400, "invalid_blend", f"A blend can use up to {MAX_BLEND} voices.", "voice"
            )
        parts = []
        for section in sections:
            match = BLEND_PART.match(section)
            name = match.group(1) if match else section.strip()
            name = engine.manifest.get("voice_aliases", {}).get(name, name)
            if name not in engine.voices:
                close = difflib.get_close_matches(name, engine.voices, 1)
                hint = f" Did you mean '{close[0]}'?" if close else ""
                raise VoiceeError(
                    404, "voice_not_found", f"Voice '{name}' does not exist.{hint}", "voice"
                )
            weight = float(match.group(2)) if match and match.group(2) else 1.0
            if weight > 0:
                parts.append((name, weight))
        if not parts:
            raise VoiceeError(400, "invalid_blend", "A blend needs a weight above 0.", "voice")
        if len(parts) > 1 and not limits["blending"]:
            raise VoiceeError(400, "invalid_blend", "This model cannot blend voices.", "voice")
        # The strongest voice decides the language and accent.
        main = max(parts, key=lambda part: part[1])[0]
        name = parts[0][0] if len(parts) == 1 else voice.replace(" ", "")
        return VoiceSpec(engine, name, tuple(parts), engine.voices[main]["language"], speed)

    def clean(self, text: str, spec: VoiceSpec) -> str:
        """Normalize text and apply the user's pronunciation dictionary."""
        entries = self.storage.rows("SELECT term, pronunciation FROM dictionary")
        phonemes = spec.language in spec.engine.manifest["capabilities"]["phonemes"]
        words = {item["term"]: item["pronunciation"] for item in entries}
        return apply_dictionary(normalize(text), words, phonemes)

    def plan(self, text: str, spec: VoiceSpec, paragraph_pause: float) -> list[Chunk]:
        if not has_speech(text):
            raise VoiceeError(400, "empty_input", "There is nothing to read aloud.", "input")
        rules = spec.rules
        cleaned = self.clean(text, spec)
        return chunk_text(cleaned, rules["target_chars"], rules["max_chars"], paragraph_pause)

    async def chunk(self, text: str, spec: VoiceSpec, priority: int) -> np.ndarray:
        """Generate one chunk with the model's own surrounding silence removed."""
        engine = spec.engine
        code = spec.rules["code"]
        kind = LABELS[priority]

        async def work() -> np.ndarray:
            started = time.perf_counter()
            samples = await engine.synthesize(text, list(spec.parts), spec.speed, code)
            SYNTH_SECONDS.labels(kind).inc(time.perf_counter() - started)
            AUDIO_SECONDS.labels(kind).inc(len(samples) / engine.sample_rate)
            return trim_silence(samples, engine.sample_rate)

        try:
            return await self.scheduler.submit(work, priority)
        except VoiceeError as error:
            ERRORS.labels(kind).inc()
            middle = text.rfind(" ", 0, len(text) // 2 + 1)
            if error.code != "out_of_memory" or middle < 40:
                raise
            first = await self.chunk(text[:middle], spec, priority)
            second = await self.chunk(text[middle + 1 :], spec, priority)
            return np.concatenate([first, second])

    async def stream(
        self, chunks: list[Chunk], spec: VoiceSpec, priority: int
    ) -> AsyncIterator[np.ndarray]:
        started = time.perf_counter()
        for index, chunk in enumerate(chunks):
            samples = await self.chunk(chunk.text, spec, priority)
            if index == 0:
                FIRST_AUDIO.labels(LABELS[priority]).observe(time.perf_counter() - started)
            if chunk.pause:
                samples = np.concatenate([samples, silence(chunk.pause, spec.engine.sample_rate)])
            yield samples
