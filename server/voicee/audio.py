"""Silence trimming, resampling and encoding. Samples are mono float32 between -1 and 1."""

from __future__ import annotations

import io
import struct
from pathlib import Path

import av
import numpy as np
import soxr

FORMATS = {
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "flac": "audio/flac",
    "opus": "audio/ogg",
    "aac": "audio/aac",
    "pcm": "audio/pcm",
}
EXTENSIONS = {"opus": "ogg"}
# container, codec, sample format, bit rate
CODECS = {
    "mp3": ("mp3", "libmp3lame", "fltp", 128_000),
    "flac": ("flac", "flac", "s16", None),
    "opus": ("ogg", "libopus", "flt", 64_000),
    "aac": ("adts", "aac", "fltp", 128_000),
}


def trim_silence(samples: np.ndarray, rate: int, threshold: float = 0.004) -> np.ndarray:
    """Drop the model's own leading and trailing silence, so pauses are ours to control."""
    loud = np.flatnonzero(np.abs(samples) > threshold)
    if not loud.size:
        return samples[:0]
    start = max(0, loud[0] - int(rate * 0.02))
    end = min(len(samples), loud[-1] + int(rate * 0.06))
    return samples[start:end]


def silence(seconds: float, rate: int) -> np.ndarray:
    return np.zeros(int(seconds * rate), dtype=np.float32)


def to_int16(samples: np.ndarray) -> np.ndarray:
    return (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")


def peaks(samples: np.ndarray, count: int = 240) -> list[float]:
    """Loudest point in each slice, for drawing a waveform."""
    if not samples.size:
        return []
    edges = np.linspace(0, len(samples), min(count, len(samples)) + 1, dtype=int)[:-1]
    values = np.maximum.reduceat(np.abs(samples), edges)
    top = float(values.max()) or 1.0
    return [round(float(v) / top, 3) for v in values]


class Encoder:
    """Encodes audio piece by piece, either to a file or to bytes for streaming."""

    def __init__(self, fmt: str, rate: int, path: Path | None = None) -> None:
        self.fmt = fmt
        self.rate = rate
        self._path = path
        self._file = open(path, "wb+") if path else io.BytesIO()  # noqa: SIM115
        self._bytes = 0
        self._container = None
        if fmt == "wav":
            # A stream's length is unknown, so it claims the maximum. Files are corrected on close.
            self._file.write(self._wav_header(0xFFFFFFFF - 36))
        elif fmt != "pcm":
            container, codec, self._sample_format, bit_rate = CODECS[fmt]
            options = {"write_xing": "0"} if fmt == "mp3" and not path else {}
            self._container = av.open(
                _WriteOnly(self._file) if not path else self._file,
                "w",
                format=container,
                options=options,
            )
            # Opus only supports a few rates, and 48 kHz is the most widely compatible.
            self._stream_rate = 48_000 if fmt == "opus" else rate
            self._stream = self._container.add_stream(codec, rate=self._stream_rate)
            self._codec = self._stream.codec_context
            self._codec.layout = "mono"
            self._codec.format = self._sample_format
            if bit_rate:
                self._codec.bit_rate = bit_rate
            self._resampler = av.AudioResampler(self._sample_format, "mono", self._stream_rate)

    def _wav_header(self, size: int) -> bytes:
        return struct.pack(
            "<4sI4s4sIHHIIHH4sI",
            b"RIFF", (size + 36) & 0xFFFFFFFF, b"WAVE", b"fmt ", 16, 1, 1,
            self.rate, self.rate * 2, 2, 16, b"data", size,
        )  # fmt: skip

    def encode(self, samples: np.ndarray) -> bytes:
        if self._container is None:
            data = to_int16(samples).tobytes()
            self._bytes += len(data)
            self._file.write(data)
        elif samples.size:
            frame = av.AudioFrame.from_ndarray(
                samples.astype(np.float32, copy=False)[None, :], format="flt", layout="mono"
            )
            frame.sample_rate = self.rate
            for converted in self._resampler.resample(frame):
                self._container.mux(self._stream.encode(converted))
        return self._drain()

    def finish(self) -> bytes:
        if self._container is not None:
            for converted in self._resampler.resample(None):
                self._container.mux(self._stream.encode(converted))
            self._container.mux(self._stream.encode(None))
            self._container.close()
        elif self.fmt == "wav" and self._path:
            self._file.seek(0)
            self._file.write(self._wav_header(self._bytes))
        data = self._drain()
        self._file.close()
        return data

    def _drain(self) -> bytes:
        if self._path:
            return b""
        data = self._file.getvalue()
        self._file.seek(0)
        self._file.truncate()
        return data


class _WriteOnly:
    """Hides seek, so the container writes a layout that works when streamed."""

    def __init__(self, file: io.BytesIO) -> None:
        self._file = file

    def write(self, data: bytes) -> int:
        return self._file.write(data)


# Realtime output

REALTIME_FORMATS = ("pcm_s16le", "mulaw", "alaw")


def mulaw(pcm: np.ndarray) -> bytes:
    value = pcm.astype(np.int32) >> 2
    sign = np.where(value < 0, 0x7F, 0xFF)
    value = np.minimum(np.abs(value), 8159) + 33
    exponent = np.floor(np.log2(value)).astype(np.int32) - 5
    mantissa = (value >> (exponent + 1)) & 0x0F
    code = np.where(exponent >= 8, 0x7F, (exponent << 4) | mantissa)
    return (code ^ sign).astype(np.uint8).tobytes()


def alaw(pcm: np.ndarray) -> bytes:
    value = pcm.astype(np.int32) >> 3
    sign = np.where(value >= 0, 0xD5, 0x55)
    value = np.where(value >= 0, value, -value - 1)
    exponent = np.maximum(np.floor(np.log2(np.maximum(value, 1))).astype(np.int32) - 4, 0)
    mantissa = np.where(exponent < 2, value >> 1, value >> np.maximum(exponent, 1)) & 0x0F
    code = np.where(value > 0xFFF, 0x7F, (exponent << 4) | mantissa)
    return (code ^ sign).astype(np.uint8).tobytes()


class RealtimeEncoder:
    """Resamples a continuous stream and converts it to a raw or telephone format."""

    def __init__(self, fmt: str, source_rate: int, rate: int) -> None:
        self.fmt = fmt
        self.rate = rate
        self._resampler = (
            soxr.ResampleStream(source_rate, rate, 1, dtype="float32")
            if rate != source_rate
            else None
        )

    def encode(self, samples: np.ndarray, last: bool = False) -> bytes:
        if self._resampler:
            samples = self._resampler.resample_chunk(samples.astype(np.float32), last=last)
        pcm = to_int16(samples)
        if self.fmt == "mulaw":
            return mulaw(pcm)
        if self.fmt == "alaw":
            return alaw(pcm)
        return pcm.tobytes()
