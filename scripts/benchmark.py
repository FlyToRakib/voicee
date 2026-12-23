"""Measures a running Voicee server.

    cd server && uv run python ../scripts/benchmark.py [http://127.0.0.1:8880]

Set VOICEE_API_KEY if the server needs a key.
"""

import asyncio
import json
import os
import statistics
import sys
import time

import httpx
from websockets.asyncio.client import connect

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8880"
KEY = os.environ.get("VOICEE_API_KEY")
HEADERS = {"Authorization": f"Bearer {KEY}"} if KEY else {}
PHRASES = [
    "Thanks for calling, how can I help you today?",
    "Sure, let me check that for you.",
    "Your appointment is on Tuesday at three.",
    "I am sorry, could you repeat that please?",
    "Great, that is all confirmed.",
]
PARAGRAPH = (
    "Good software feels calm. It answers quickly, explains itself plainly, and stays out of the "
    "way while you work. When something goes wrong, it tells you what happened and what to do "
    "next. That sounds simple, but it takes patience to get right. "
)


async def first_audio(socket, name: str, text: str) -> float:
    started = time.perf_counter()
    await socket.send(json.dumps({"type": "text", "utterance_id": name, "text": text}))
    await socket.send(json.dumps({"type": "flush", "utterance_id": name}))
    first = None
    while True:
        data = await socket.recv()
        if isinstance(data, bytes):
            first = first or time.perf_counter() - started
        elif json.loads(data)["type"] == "audio_end":
            return first


async def caller(number: int, rounds: int, gap: float) -> list[float]:
    url = BASE.replace("http", "ws", 1) + "/v1/realtime/speech"
    async with connect(url, additional_headers=HEADERS) as socket:
        await socket.send(json.dumps({"type": "start", "voice": "af_heart", "speed": 1.04}))
        await socket.recv()
        times = []
        for i in range(rounds):
            text = PHRASES[(i + number) % len(PHRASES)]
            times.append(await first_audio(socket, f"u{i}", text))
            await asyncio.sleep(gap)
        return times


async def cancel_time() -> float:
    url = BASE.replace("http", "ws", 1) + "/v1/realtime/speech"
    async with connect(url, additional_headers=HEADERS) as socket:
        await socket.send(json.dumps({"type": "start"}))
        await socket.recv()
        await socket.send(json.dumps({"type": "text", "text": PARAGRAPH * 8}))
        while not isinstance(await socket.recv(), bytes):
            pass
        started = time.perf_counter()
        await socket.send(json.dumps({"type": "cancel"}))
        while True:
            data = await socket.recv()
            if isinstance(data, str) and json.loads(data)["type"] == "cancelled":
                return time.perf_counter() - started


def line(label: str, times: list[float]) -> None:
    ms = sorted(t * 1000 for t in times)
    p95 = ms[min(len(ms) - 1, round(0.95 * (len(ms) - 1)))]
    print(f"{label:<34} median {statistics.median(ms):6.0f} ms   p95 {p95:6.0f} ms   n={len(ms)}", flush=True)


async def main() -> None:
    engine = httpx.get(f"{BASE}/v1/engines", headers=HEADERS).json()["data"][0]
    print(f"{engine['name']} on {engine['device_name']}\n", flush=True)
    slow = engine["device"] == "cpu"
    line("First audio, 1 caller", await caller(0, 10 if slow else 30, 0.1))
    for count in (4, 8):
        results = await asyncio.gather(*(caller(i, 3 if slow else 5, 0.5) for i in range(count)))
        line(f"First audio, {count} callers at once", [t for r in results for t in r])
    line("Stop after interruption", [await cancel_time() for _ in range(3 if slow else 10)])
    text = PARAGRAPH * (4 if slow else 16)
    started = time.perf_counter()
    body = {"input": text, "voice": "af_heart", "speed": 1.04, "response_format": "pcm"}
    response = httpx.post(f"{BASE}/v1/audio/speech", json=body, headers=HEADERS, timeout=300)
    elapsed = time.perf_counter() - started
    audio = len(response.raise_for_status().content) / 48_000
    print(f"\n{audio:.0f} s of speech in {elapsed:.1f} s, {audio / elapsed:.0f}x faster than playback")


asyncio.run(main())
