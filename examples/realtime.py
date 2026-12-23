"""Speak text while an AI model is still writing it. This is the pattern for an AI caller.

    pip install websockets
    python realtime.py            Saves reply.wav
    python realtime.py --phone    Uses 8 kHz mu-law, as phone systems do
"""

import asyncio
import json
import os
import sys
import time
import wave

from websockets.asyncio.client import connect

URL = os.environ.get("VOICEE_URL", "http://127.0.0.1:8880").replace("http", "ws", 1)
KEY = os.environ.get("VOICEE_API_KEY")
PHONE = "--phone" in sys.argv


async def model_reply():
    """Stands in for your AI model, which writes a word at a time."""
    for word in "Thanks for calling. I found your booking, and it is confirmed for Tuesday.".split():
        await asyncio.sleep(0.03)
        yield word + " "


async def main() -> None:
    headers = {"Authorization": f"Bearer {KEY}"} if KEY else {}
    async with connect(f"{URL}/v1/realtime/speech", additional_headers=headers) as socket:

        async def send(**message) -> None:
            await socket.send(json.dumps(message))

        sound = {"format": "mulaw", "sample_rate": 8000} if PHONE else {"sample_rate": 24_000}
        await send(type="start", voice="af_heart", speed=1.04, **sound)

        async def write() -> None:
            async for text in model_reply():
                await send(type="text", utterance_id="reply-1", text=text)
            await send(type="flush", utterance_id="reply-1")
            # When the caller interrupts:
            #   await send(type="cancel")
            # and clear any audio your app has not played yet.

        writer = None
        audio = bytearray()
        started = time.perf_counter()
        async for message in socket:
            if isinstance(message, bytes):
                if not audio:
                    print(f"First audio after {(time.perf_counter() - started) * 1000:.0f} ms")
                audio += message  # Play this, or forward it to the phone line.
                continue
            event = json.loads(message)
            if event["type"] == "ready":
                writer = asyncio.create_task(write())
            elif event["type"] == "error":
                sys.exit(event["message"])
            elif event["type"] == "audio_end":
                print(f"Received {event['duration']} s of speech")
                break
        await writer

    if PHONE:
        with open("reply.ulaw", "wb") as file:
            file.write(audio)
        print("Saved reply.ulaw")
    else:
        with wave.open("reply.wav", "wb") as file:
            file.setnchannels(1)
            file.setsampwidth(2)
            file.setframerate(24_000)
            file.writeframes(audio)
        print("Saved reply.wav")


asyncio.run(main())
