"""Turn a long text file into a voiceover, with progress.

    pip install httpx
    python long_script.py script.txt
"""

import json
import os
import sys
from pathlib import Path

import httpx

key = os.environ.get("VOICEE_API_KEY")
http = httpx.Client(
    base_url=os.environ.get("VOICEE_URL", "http://127.0.0.1:8880"),
    headers={"Authorization": f"Bearer {key}"} if key else {},
    timeout=60,
)

source = Path(sys.argv[1])
body = {"input": source.read_text(encoding="utf-8"), "voice": "af_heart", "speed": 1.04}
response = http.post("/v1/jobs", json=body)
if response.is_error:
    sys.exit(response.json()["error"]["message"])
job = response.json()["data"][0]

with http.stream("GET", f"/v1/jobs/{job['id']}/events") as events:
    for line in events.iter_lines():
        if line.startswith("data: "):
            job = json.loads(line[6:])
            print(f"\r{job['status']} {job['progress']:.0%}   ", end="", flush=True)
print()
if job["status"] != "completed":
    sys.exit(job["error"] or job["status"])

target = source.with_suffix(".mp3")
target.write_bytes(http.get(f"/v1/generations/{job['generation_id']}/audio").content)
print(f"Saved {target}")
