import base64
import json
import threading
import time

import pytest
from openai import NotFoundError, OpenAI

SAY = {"input": "Hello from the test.", "voice": "af_heart"}


def test_openai_client_makes_a_file_and_streams(server, tmp_path):
    client = OpenAI(base_url=f"{server.url}/v1", api_key="local")
    path = tmp_path / "out.mp3"
    with client.audio.speech.with_streaming_response.create(
        model="kokoro", voice="af_heart", input="Welcome to Voicee.", speed=1.04
    ) as response:
        response.stream_to_file(path)
    assert path.stat().st_size > 5000
    assert client.audio.speech.create(model="tts-1", voice="alloy", input="Hi.").content
    assert [m.id for m in client.models.list()] == ["kokoro"]
    with pytest.raises(NotFoundError, match="Did you mean 'af_heart'"):
        client.audio.speech.create(model="kokoro", voice="af_hart", input="Hi.")


@pytest.mark.parametrize("fmt", ["mp3", "wav", "flac", "opus", "aac", "pcm"])
def test_every_format(server, fmt):
    response = server.http.post("/v1/audio/speech", json=SAY | {"response_format": fmt})
    assert response.status_code == 200 and len(response.content) > 1000


def test_audio_arrives_before_generation_ends(server):
    text = "\n".join(["SLOW line of text."] * 5)
    started = time.perf_counter()
    body = {"input": text, "response_format": "pcm"}
    with server.http.stream("POST", "/v1/audio/speech", json=body) as response:
        stream = response.iter_raw()
        next(stream)
        first = time.perf_counter() - started
        for _ in stream:
            pass
    assert first < (time.perf_counter() - started) / 2


def test_sse(server):
    response = server.http.post("/v1/audio/speech", json=SAY | {"stream_format": "sse"})
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line]
    assert base64.b64decode(events[0]["audio"])
    assert events[-1]["type"] == "speech.audio.done"


@pytest.mark.parametrize(
    ("change", "status", "code"),
    [
        ({"input": ""}, 400, "empty_input"),
        ({"input": " ... "}, 400, "empty_input"),
        ({"input": "a" * 5000}, 413, "input_too_long"),
        ({"model": "nope"}, 404, "model_not_found"),
        ({"voice": "nope"}, 404, "voice_not_found"),
        ({"voice": "../../etc"}, 404, "voice_not_found"),
        ({"voice": "af_heart(0)"}, 400, "invalid_blend"),
        ({"speed": 9}, 400, "invalid_speed"),
        ({"instructions": "whisper"}, 400, "unsupported_option"),
        ({"response_format": "ogg"}, 422, "invalid_request"),
        ({"sped": 2}, 422, "invalid_request"),
        ({"input": "BROKEN"}, 500, "synthesis_failed"),
    ],
)
def test_errors(server, change, status, code):
    response = server.http.post("/v1/audio/speech", json=SAY | change)
    assert (response.status_code, response.json()["error"]["code"]) == (status, code)
    assert response.json()["error"]["request_id"]


def test_blend_and_voice_filters(server):
    voice = "af_heart(60)+af_bella(40)"
    assert server.http.post("/v1/audio/speech", json=SAY | {"voice": voice}).status_code == 200
    assert len(server.http.get("/v1/voices").json()["data"]) == 54
    found = server.http.get("/v1/voices?language=en-GB&gender=male").json()["data"]
    assert len(found) == 4
    assert server.http.get("/v1/voices/jf_alpha/preview").headers["content-type"] == "audio/mpeg"


def test_out_of_memory_splits_the_text(server):
    text = "MEMORY " + "word " * 20
    assert server.http.post("/v1/audio/speech", json={"input": text}).status_code == 200


def test_live_requests_go_before_jobs(server):
    text = "\n".join(["SLOW line."] * 12)
    job = server.http.post("/v1/jobs", json={"input": text}).json()["data"][0]
    server.wait(lambda: server.job(job["id"])["status"] == "running")
    assert server.http.post("/v1/audio/speech", json=SAY).status_code == 200
    assert server.job(job["id"])["status"] == "running"
    server.http.post(f"/v1/jobs/{job['id']}/cancel")


def test_disconnect_drops_remaining_work(server):
    text = "\n".join(["SLOW line."] * 30)
    with server.http.stream("POST", "/v1/audio/speech", json={"input": text}) as response:
        next(response.iter_raw())
    started = time.perf_counter()
    assert server.http.post("/v1/audio/speech", json=SAY).status_code == 200
    assert time.perf_counter() - started < 3


def test_busy_server_says_so(make_server):
    server = make_server(max_waiting_requests=2)
    codes = []

    def call():
        codes.append(server.http.post("/v1/audio/speech", json={"input": "SLOW one."}).status_code)

    threads = [threading.Thread(target=call) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert 429 in codes and 200 in codes and set(codes) == {200, 429}


def test_presets_dictionary_and_settings(server):
    http = server.http
    preset = {"name": "Promo", "settings": {"voice": "am_puck", "speed": 1.2}}
    saved = http.post("/v1/presets", json=preset).json()
    http.post("/v1/presets", json=preset | {"name": "promo"})
    presets = http.get("/v1/presets").json()["data"]
    assert [p["name"] for p in presets] == ["promo"] and presets[0]["id"] != saved["id"]
    assert http.delete(f"/v1/presets/{presets[0]['id']}").status_code == 204

    word = {"term": "GIF", "pronunciation": "jif"}
    http.post("/v1/dictionary", json=word)
    http.post("/v1/dictionary", json=word | {"term": "gif"})
    words = http.get("/v1/dictionary").json()["data"]
    assert len(words) == 1
    assert http.post("/v1/dictionary", json=word | {"term": "a](b"}).status_code == 422
    assert http.delete(f"/v1/dictionary/{words[0]['id']}").status_code == 204

    assert (
        http.patch("/v1/settings", json={"history_days": 7}).json()["settings"]["history_days"] == 7
    )
    assert "voicee_first_audio_seconds" in http.get("/metrics").text


def test_unknown_address_and_docs(server):
    assert server.http.get("/v1/nothing").json()["error"]["code"] == "not_found"
    paths = server.http.get("/openapi.json").json()["paths"]
    assert "/v1/audio/speech" in paths
