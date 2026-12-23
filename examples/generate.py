"""Make an audio file with the official OpenAI client.

    pip install openai
    python generate.py
"""

import os

from openai import OpenAI

client = OpenAI(
    base_url=os.environ.get("VOICEE_URL", "http://127.0.0.1:8880") + "/v1",
    api_key=os.environ.get("VOICEE_API_KEY", "local"),
)

with client.audio.speech.with_streaming_response.create(
    model="kokoro",
    voice="af_heart",
    input="Welcome to Voicee. This was made on my own computer.",
    speed=1.04,
) as response:
    response.stream_to_file("welcome.mp3")
print("Saved welcome.mp3")
