import io
import json
import zipfile

import av
import pytest

from voicee import storage
from voicee.jobs import make_title


def create(server, **body) -> list[dict]:
    response = server.http.post("/v1/jobs", json=body)
    assert response.status_code == 202, response.text
    return response.json()["data"]


def test_job_to_history(server):
    text = "First paragraph is here.\n\nSecond paragraph is here."
    [job] = create(server, input=text, speed=1.04, format="wav", paragraph_pause=1)
    done = server.finish(job["id"])
    assert done["status"] == "completed" and done["progress"] == 1
    item = server.http.get(f"/v1/generations/{done['generation_id']}").json()
    assert item["title"] == "First paragraph is here. Second paragraph is here."
    assert 0 < item["generation_seconds"] <= done["finished"] - done["created"] + 0.05
    assert done["generation_seconds"] == item["generation_seconds"]
    assert item["settings"]["speed"] == 1.04 and item["text"] == text
    # 49 spoken characters at 50 ms each, the pause, and a little kept silence.
    assert item["duration"] == pytest.approx(49 * 0.05 / 1.04 + 1 + 0.16, abs=0.05)
    audio = f"/v1/generations/{item['id']}/audio"
    part = server.http.get(audio, headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.content) == 100
    download = server.http.get(audio + "?download=true").headers["content-disposition"]
    assert download.startswith("attachment") and ".wav" in download
    assert not (server.state.storage.jobs_dir / job["id"]).exists()

    found = server.http.get("/v1/generations?search=second").json()
    assert found["total"] == 1
    assert server.http.get("/v1/generations?search=%25").json()["total"] == 0
    renamed = server.http.patch(f"/v1/generations/{item['id']}", json={"title": 'A/B: "x"'})
    assert renamed.json()["title"] == 'A/B: "x"'
    assert server.http.delete(f"/v1/generations/{item['id']}").status_code == 204
    assert server.http.get(audio).status_code == 404


def test_batch_is_all_or_nothing(server):
    items = [{"text": "One.", "title": "A"}, {"text": "Two.", "voice": "am_puck", "speed": 2}]
    jobs = create(server, items=items)
    assert jobs[0]["batch_id"] == jobs[1]["batch_id"]
    results = [server.finish(j["id"]) for j in jobs]
    assert [r["settings"]["voice"] for r in results] == ["af_heart", "am_puck"]
    listed = server.http.get(f"/v1/jobs?batch_id={jobs[0]['batch_id']}").json()["data"]
    assert len(listed) == 2
    archive = server.http.get(f"/v1/batches/{jobs[0]['batch_id']}/download").content
    assert zipfile.ZipFile(io.BytesIO(archive)).namelist() == ["001 A.mp3", "002 Two.mp3"]
    assert not list(server.state.storage.jobs_dir.glob("*.zip"))
    before = len(server.http.get("/v1/jobs").json()["data"])
    bad = server.http.post("/v1/jobs", json={"items": [{"text": "Fine."}, {"text": "  "}]})
    assert bad.status_code == 400 and "Item 2" in bad.json()["error"]["message"]
    assert len(server.http.get("/v1/jobs").json()["data"]) == before


def test_generation_time_leaves_out_the_queue(server):
    slow, quick = create(
        server, items=[{"text": "\n".join(["SLOW line."] * 6)}, {"text": "Quick."}]
    )
    slow, quick = server.finish(slow["id"]), server.finish(quick["id"])
    waited = quick["finished"] - quick["created"]
    assert slow["generation_seconds"] > 0.5
    assert quick["generation_seconds"] < waited - 0.5


def test_play_and_follow_while_running(server):
    [job] = create(server, input="\n".join(["SLOW line of text."] * 5))
    with server.http.stream("GET", f"/v1/jobs/{job['id']}/audio") as response:
        stream = response.iter_raw()
        next(stream)
        assert server.job(job["id"])["status"] == "running"
        for _ in stream:
            pass
    events = server.http.get(f"/v1/jobs/{job['id']}/events").text
    assert json.loads(events.split("data: ")[-1])["status"] == "completed"


def test_cancel_and_retry(server):
    [job] = create(server, input="\n".join(["SLOW line."] * 10))
    server.wait(lambda: server.job(job["id"])["chunks_done"] >= 1)
    assert server.http.post(f"/v1/jobs/{job['id']}/cancel").json()["status"] == "cancelled"
    [other] = create(server, input="Quick.")
    assert server.finish(other["id"])["status"] == "completed"
    assert server.job(job["id"])["status"] == "cancelled"
    assert server.http.post(f"/v1/jobs/{job['id']}/retry").json()["status"] == "queued"
    assert server.finish(job["id"])["status"] == "completed"


def test_failed_job_explains_and_queue_continues(server):
    jobs = create(server, items=[{"text": "BROKEN"}, {"text": "Fine."}])
    failed, fine = (server.finish(j["id"]) for j in jobs)
    assert failed["status"] == "failed" and failed["error"]
    assert fine["status"] == "completed"


def test_worker_crash_is_recovered(make_server):
    server = make_server()
    [job] = create(server, input="Before it.\nCRASHONCE now.\nAfter it.")
    assert server.finish(job["id"])["status"] == "completed"
    assert server.state.registry.default.restarts == 1


def test_text_that_always_crashes_fails_only_that_job(make_server):
    server = make_server()
    jobs = create(server, items=[{"text": "CRASHALWAYS"}, {"text": "Fine."}])
    assert server.finish(jobs[0]["id"])["status"] == "failed"
    assert server.finish(jobs[1]["id"])["status"] == "completed"


def test_hanging_worker_is_restarted(make_server):
    server = make_server(synthesis_timeout=1)
    response = server.http.post("/v1/audio/speech", json={"input": "HANG"})
    assert response.status_code == 503
    server.wait(lambda: server.http.get("/health/ready").status_code == 200)
    assert server.http.post("/v1/audio/speech", json={"input": "Ok."}).status_code == 200


def test_job_continues_after_app_restart(make_server):
    server = make_server()
    [job] = create(server, input="\n".join(["SLOW line."] * 8), format="wav")
    server.wait(lambda: server.job(job["id"])["chunks_done"] >= 3)
    server.stop()
    again = make_server()
    before = again.job(job["id"])
    assert before["chunks_done"] >= 3 and before["generation_seconds"] > 0
    done = again.finish(job["id"])
    assert done["generation_seconds"] > before["generation_seconds"]
    assert done["status"] == "completed"
    [item] = again.http.get("/v1/generations").json()["data"]
    path = again.state.storage.audio_dir / f"{item['id']}.wav"
    with av.open(str(path)) as audio:
        assert audio.duration / 1e6 == pytest.approx(8 * 0.58 + 7 * 0.6, abs=0.1)


def test_full_disk_is_refused(make_server):
    server = make_server(min_free_disk_mb=10**9)
    response = server.http.post("/v1/jobs", json={"input": "Hello."})
    assert response.status_code == 507


def test_older_history_gets_its_total_time(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "MIGRATIONS", storage.MIGRATIONS[:1])
    old = storage.Storage(tmp_path)
    for name, batch in (("single", None), ("batched", "batch_1")):
        old.insert(
            "generations", id=name, title="", text="", engine="", voice="", settings="{}",
            format="mp3", duration=1, size=1, peaks="[]", file=name, created=112,
        )  # fmt: skip
        old.insert(
            "jobs", id=name, batch_id=batch, title="", text="", settings="{}", seq=1,
            status="completed", generation_id=name, created=100, finished=112.5,
        )  # fmt: skip
    old.close()
    monkeypatch.undo()
    new = storage.Storage(tmp_path)
    rows = new.rows("SELECT id, generation_seconds FROM generations")
    new.close()
    assert {r["id"]: r["generation_seconds"] for r in rows} == {"single": 12.5, "batched": None}


def test_title():
    assert make_title("a " * 100).endswith("...") and len(make_title("a " * 100)) <= 60
