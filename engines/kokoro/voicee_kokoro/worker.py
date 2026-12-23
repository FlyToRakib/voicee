"""Runs Kokoro in its own process and talks to the Voicee server over stdin/stdout.

Frame format, both directions:
    uint32 header length | uint32 payload length | JSON header | raw payload

Audio payloads are mono float32 samples at 24 kHz.
"""

from __future__ import annotations

import json
import os
import queue
import struct
import sys
import threading
import time
import traceback
from pathlib import Path

REPO_ID = "hexgrad/Kokoro-82M"
# Pinned so an upstream change can never alter a working install.
REVISION = "f3ff3571791e39611d31c381e3a41a3af07b4987"
MODEL_FILE = "kokoro-v1_0.pth"
SAMPLE_RATE = 24_000
HEAD = struct.Struct("<II")


class Channel:
    """Owns the real stdin and stdout, so no library can read from or print to them.

    On Windows, a library that inspects stdin while it loads waits for any pending read on the
    same pipe. PyTorch does this, so stdin must point elsewhere before the reader starts.
    """

    def __init__(self) -> None:
        self._in = os.fdopen(os.dup(0), "rb", buffering=0)
        self._out = os.fdopen(os.dup(1), "wb", buffering=0)
        if os.name == "nt":
            import msvcrt

            msvcrt.setmode(self._in.fileno(), os.O_BINARY)
            msvcrt.setmode(self._out.fileno(), os.O_BINARY)
        nothing = os.open(os.devnull, os.O_RDONLY)
        os.dup2(nothing, 0)
        os.close(nothing)
        os.dup2(2, 1)
        sys.stdout = sys.stderr
        self._lock = threading.Lock()

    def send(self, header: dict, payload: bytes = b"") -> None:
        raw = json.dumps(header).encode()
        data = memoryview(HEAD.pack(len(raw), len(payload)) + raw + payload)
        with self._lock:
            while data:
                data = data[self._out.write(data) :]

    def _read_exact(self, size: int) -> bytes | None:
        parts = bytearray()
        while len(parts) < size:
            part = self._in.read(size - len(parts))
            if not part:
                return None
            parts += part
        return bytes(parts)

    def receive(self) -> dict | None:
        head = self._read_exact(HEAD.size)
        if head is None:
            return None
        header_len, payload_len = HEAD.unpack(head)
        raw = self._read_exact(header_len)
        if raw is None or (payload_len and self._read_exact(payload_len) is None):
            return None
        return json.loads(raw)


def ensure_model(model_dir: Path, channel: Channel) -> None:
    """Download the pinned model once. A marker file records a complete download."""
    marker = model_dir / f".complete-{REVISION[:12]}"
    if marker.exists() and (model_dir / MODEL_FILE).exists():
        return
    from huggingface_hub import HfApi, snapshot_download

    model_dir.mkdir(parents=True, exist_ok=True)
    channel.send({"event": "status", "stage": "downloading", "progress": 0.0})

    def wanted(name: str) -> bool:
        return name in ("config.json", MODEL_FILE) or (
            name.startswith("voices/") and name.endswith(".pt")
        )

    info = HfApi().model_info(REPO_ID, revision=REVISION, files_metadata=True)
    sizes = {s.rfilename: s.size or 0 for s in info.siblings if wanted(s.rfilename)}
    total = sum(sizes.values()) or 1
    stop = threading.Event()

    def report() -> None:
        while not stop.wait(0.5):
            done = sum(p.stat().st_size for p in model_dir.rglob("*") if p.is_file())
            channel.send(
                {"event": "status", "stage": "downloading", "progress": min(done / total, 0.99)}
            )

    thread = threading.Thread(target=report, daemon=True)
    thread.start()
    try:
        snapshot_download(
            REPO_ID,
            revision=REVISION,
            local_dir=model_dir,
            allow_patterns=["config.json", MODEL_FILE, "voices/*.pt"],
        )
    finally:
        stop.set()
        thread.join()
    for name, size in sizes.items():
        path = model_dir / name
        if not path.exists() or (size and path.stat().st_size != size):
            raise RuntimeError(f"Downloaded file is incomplete: {name}")
    marker.touch()


def prefer_speed() -> None:
    """Stop Windows from slowing this process down because it has no window."""
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes

    class PowerThrottling(ctypes.Structure):
        _fields_ = [
            ("version", wintypes.ULONG),
            ("control", wintypes.ULONG),
            ("state", wintypes.ULONG),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.SetProcessInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
    ]
    process = kernel.GetCurrentProcess()
    above_normal, power_throttling, execution_speed = 0x8000, 4, 1
    kernel.SetPriorityClass(process, above_normal)
    choice = PowerThrottling(1, execution_speed, 0)
    kernel.SetProcessInformation(
        process, power_throttling, ctypes.byref(choice), ctypes.sizeof(choice)
    )


class Kokoro:
    def __init__(self, model_dir: Path, device: str) -> None:
        import torch
        from kokoro import KModel

        self.torch = torch
        self.model_dir = model_dir
        self.warning: str | None = None
        cuda = torch.cuda.is_available()
        if device == "cuda" and not cuda:
            self.warning = "No usable NVIDIA GPU was found, so Voicee is using the CPU."
        self.device = "cuda" if cuda and device in ("auto", "cuda") else "cpu"
        self.device_name = torch.cuda.get_device_name(0) if self.device == "cuda" else "CPU"
        self.model = (
            KModel(
                repo_id=REPO_ID,
                config=str(model_dir / "config.json"),
                model=str(model_dir / MODEL_FILE),
            )
            .to(self.device)
            .eval()
        )
        self._speed_up()
        self.pipelines: dict = {}
        self.packs: dict = {}

    def _speed_up(self) -> None:
        """Weight normalization only matters for training. Fixing the result avoids repeating it."""
        from torch.nn.utils import remove_weight_norm

        for module in self.model.modules():
            try:
                remove_weight_norm(module)
            except ValueError:
                pass  # This layer does not use it.
        if self.device == "cuda":
            # The GPU does the work. Extra CPU threads only add waiting.
            self.torch.set_num_threads(1)

    def pipeline(self, lang: str):
        if lang not in self.pipelines:
            from kokoro import KPipeline

            self.pipelines[lang] = KPipeline(lang_code=lang, repo_id=REPO_ID, model=self.model)
        return self.pipelines[lang]

    def voice(self, parts: list):
        """Load one voice, or a weighted blend of several."""
        total = sum(weight for _, weight in parts)
        blend = None
        for name, weight in parts:
            if name not in self.packs:
                path = self.model_dir / "voices" / f"{name}.pt"
                self.packs[name] = self.torch.load(path, map_location="cpu", weights_only=True)
            pack = self.packs[name] * (weight / total)
            blend = pack if blend is None else blend + pack
        return blend

    def synthesize(self, text: str, voice: list, speed: float, lang: str):
        pack = self.voice(voice)
        with self.torch.inference_mode():
            for result in self.pipeline(lang)(text, voice=pack, speed=speed, split_pattern=None):
                if result.audio is not None:
                    yield result.audio.cpu().numpy().astype("float32")


def main() -> None:
    channel = Channel()
    model_dir = Path(os.environ["VOICEE_MODEL_DIR"])
    device = os.environ.get("VOICEE_DEVICE", "auto")
    inbox: queue.Queue = queue.Queue()

    def read() -> None:
        while (message := channel.receive()) is not None:
            inbox.put(message)
        # The server is gone. Exit at once, even in the middle of inference.
        os._exit(0)

    threading.Thread(target=read, daemon=True).start()

    prefer_speed()
    try:
        ensure_model(model_dir, channel)
        channel.send({"event": "status", "stage": "loading"})
        engine = Kokoro(model_dir, device)
        channel.send({"event": "status", "stage": "warming"})
        for text in ("Hello.", "Voicee is warming up, so the first request is fast."):
            for _ in engine.synthesize(text, [["af_heart", 1.0]], 1.0, "a"):
                pass
    except Exception as error:
        traceback.print_exc()
        channel.send({"event": "fatal", "message": f"{type(error).__name__}: {error}"})
        sys.exit(1)

    channel.send(
        {
            "event": "ready",
            "device": engine.device,
            "device_name": engine.device_name,
            "warning": engine.warning,
            "sample_rate": SAMPLE_RATE,
        }
    )

    while True:
        message = inbox.get()
        if message["op"] != "synthesize":
            continue
        request_id = message["id"]
        started = time.perf_counter()
        for attempt in (1, 2):
            sent = False
            try:
                for audio in engine.synthesize(
                    message["text"], message["voice"], message["speed"], message["lang"]
                ):
                    sent = True
                    channel.send({"event": "audio", "id": request_id}, audio.tobytes())
                elapsed = time.perf_counter() - started
                channel.send({"event": "done", "id": request_id, "seconds": elapsed})
            except engine.torch.cuda.OutOfMemoryError:
                engine.torch.cuda.empty_cache()
                if attempt == 1 and not sent:
                    continue
                channel.send(
                    {
                        "event": "error",
                        "id": request_id,
                        "code": "out_of_memory",
                        "message": "The GPU ran out of memory.",
                    }
                )
            except Exception as error:
                traceback.print_exc()
                channel.send(
                    {
                        "event": "error",
                        "id": request_id,
                        "code": "synthesis_failed",
                        "message": f"{type(error).__name__}: {error}",
                    }
                )
            break
