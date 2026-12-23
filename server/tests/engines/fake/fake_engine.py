"""Makes tones instead of speech. Special words trigger failures, for testing recovery."""

import os
import queue
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "engines" / "kokoro"))
from voicee_kokoro.worker import Channel  # noqa: E402  The real protocol code.

RATE = 24_000


def main() -> None:
    channel = Channel()
    print("Noise on stdout must not break the protocol.")
    inbox: queue.Queue = queue.Queue()

    def read() -> None:
        while (message := channel.receive()) is not None:
            inbox.put(message)
        os._exit(0)

    threading.Thread(target=read, daemon=True).start()
    channel.send({"event": "status", "stage": "loading"})
    channel.send({"event": "ready", "device": "cpu", "device_name": "Test", "sample_rate": RATE})
    crash_file = Path(os.environ["VOICEE_MODEL_DIR"]) / "crashed"
    while True:
        message = inbox.get()
        text, request_id = message["text"], message["id"]
        if "CRASHONCE" in text and not crash_file.exists():
            crash_file.touch()
            os._exit(3)
        if "CRASHALWAYS" in text:
            os._exit(3)
        if "SLOW" in text:
            time.sleep(0.4)
        if "HANG" in text:
            time.sleep(60)
        if "BROKEN" in text:
            channel.send(
                {"event": "error", "id": request_id, "code": "synthesis_failed", "message": "Bad"}
            )
            continue
        if "MEMORY" in text and len(text) > 60:
            channel.send(
                {"event": "error", "id": request_id, "code": "out_of_memory", "message": "Full"}
            )
            continue
        # 50 ms per character, with silence around it like a real model.
        count = int(RATE * 0.05 * len(text) / message["speed"])
        tone = 0.5 * np.sin(np.arange(count) * 2 * np.pi * 220 / RATE)
        pad = np.zeros(RATE // 4)
        audio = np.concatenate([pad, tone, pad]).astype(np.float32)
        half = len(audio) // 2
        channel.send({"event": "audio", "id": request_id}, audio[:half].tobytes())
        channel.send({"event": "audio", "id": request_id}, audio[half:].tobytes())
        channel.send({"event": "done", "id": request_id, "seconds": 0.0})


if __name__ == "__main__":
    main()
