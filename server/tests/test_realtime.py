import asyncio
import json
import time

import pytest
from websockets.asyncio.client import connect


class Client:
    def __init__(self, socket):
        self.socket = socket

    async def send(self, **message):
        await self.socket.send(json.dumps(message))

    async def next(self):
        data = await asyncio.wait_for(self.socket.recv(), 10)
        return data if isinstance(data, bytes) else json.loads(data)

    async def until(self, kind):
        """Collect audio until a message of this type arrives."""
        audio = b""
        while True:
            item = await self.next()
            if isinstance(item, bytes):
                audio += item
            elif item["type"] == kind:
                return item, audio
            elif item["type"] == "error":
                raise AssertionError(item)


async def session(server, **start):
    socket = await connect(server.ws)
    client = Client(socket)
    await client.send(type="start", **start)
    assert (await client.next())["type"] == "ready"
    return client


async def test_word_by_word(server):
    client = await session(server, voice="af_heart", speed=1.04)
    for word in "Hello, how can I help you today? I am here.".split(" "):
        await client.send(type="text", utterance_id="u1", text=word + " ")
    await client.send(type="flush", utterance_id="u1")
    start, _ = await client.until("audio_start")
    end, audio = await client.until("audio_end")
    assert start["utterance_id"] == end["utterance_id"] == "u1"
    assert end["duration"] == pytest.approx(len(audio) / 48_000, abs=0.01)
    assert end["duration"] > 1.5
    await client.socket.close()


async def test_finished_sentence_is_spoken_without_flush(server):
    client = await session(server)
    await client.send(type="text", text="One moment please.")
    started = time.perf_counter()
    await client.until("audio_start")
    assert time.perf_counter() - started < 1
    await client.socket.close()


async def test_cancel_stops_audio_at_once(server):
    client = await session(server)
    for name in ("a", "b"):
        await client.send(type="text", utterance_id=name, text="SLOW sentence here. " * 10)
    await client.until("audio_start")
    started = time.perf_counter()
    await client.send(type="cancel")
    await client.until("cancelled")
    await client.until("cancelled")
    assert time.perf_counter() - started < 0.2
    # The next message must be about the new utterance, with no leftover audio.
    await client.send(type="text", utterance_id="c", text="Sure, go ahead.")
    await client.send(type="flush")
    assert await client.next() == {"type": "audio_start", "utterance_id": "c"}
    await client.until("audio_end")
    await client.socket.close()


async def test_utterances_play_in_order_and_ids_can_be_reused(server):
    client = await session(server)
    for name in ("a", "b", "a"):
        await client.send(type="text", utterance_id=name, text=f"This is {name}.")
        await client.send(type="flush", utterance_id=name)
    assert [(await client.until("audio_end"))[0]["utterance_id"] for _ in range(3)] == [
        "a", "b", "a",
    ]  # fmt: skip
    await client.socket.close()


@pytest.mark.parametrize(
    ("start", "bytes_per_second"),
    [
        ({"format": "mulaw", "sample_rate": 8000}, 8000),
        ({"format": "alaw", "sample_rate": 8000}, 8000),
        ({"format": "mulaw"}, 8000),
        ({"sample_rate": 16_000}, 32_000),
    ],
)
async def test_phone_formats(server, start, bytes_per_second):
    client = await session(server, **start)
    await client.send(type="text", text="Twenty characters ok")
    await client.send(type="flush")
    _, audio = await client.until("audio_end")
    # 20 characters at 50 ms, kept silence, and the pause after a sentence.
    assert len(audio) / bytes_per_second == pytest.approx(1.3, abs=0.03)
    await client.socket.close()


async def test_bad_messages(server):
    async with connect(server.ws) as socket:
        await socket.send(json.dumps({"type": "text", "text": "x"}))
        assert json.loads(await socket.recv())["code"] == "start_required"
    async with connect(server.ws) as socket:
        await socket.send(json.dumps({"type": "start", "voice": "nope"}))
        assert json.loads(await socket.recv())["code"] == "voice_not_found"
    client = await session(server)
    await client.socket.send("not json")
    assert (await client.next())["code"] == "invalid_message"
    await client.send(type="text", text="x" * 30_000)
    assert (await client.next())["code"] == "text_buffer_full"
    await client.send(type="ping")
    assert (await client.next())["type"] == "pong"
    await client.send(type="text", utterance_id="e", text="BROKEN. ")
    assert (await client.next())["code"] == "synthesis_failed"
    await client.send(type="text", utterance_id="f", text="Still works.")
    await client.send(type="flush")
    await client.until("audio_end")
    await client.socket.close()


async def test_disconnect_frees_the_session(server):
    client = await session(server)
    await client.send(type="text", text="SLOW sentence here. " * 20)
    await client.until("audio_start")
    await client.socket.close()
    for _ in range(100):
        if server.state.realtime_sessions == 0:
            break
        await asyncio.sleep(0.05)
    assert server.state.realtime_sessions == 0
    await asyncio.sleep(0.5)
    assert server.state.scheduler.waiting() == 0


async def test_session_limit(make_server):
    server = make_server(max_realtime_sessions=1)
    client = await session(server)
    async with connect(server.ws) as socket:
        assert json.loads(await socket.recv())["code"] == "too_many_sessions"
    await client.socket.close()
