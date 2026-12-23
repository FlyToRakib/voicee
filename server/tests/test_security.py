import json

import httpx
import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from voicee.config import Settings


def bearer(key):
    return {"Authorization": f"Bearer {key}"}


@pytest.fixture
def locked(make_server, capsys):
    server = make_server(require_api_key=True)
    printed = capsys.readouterr().out
    key = next(word for word in printed.split() if word.startswith("vk_"))
    return server, key


def test_keys_are_forced_on_a_network_address():
    make = lambda **o: Settings(_env_file=None, **o)  # noqa: E731
    assert make(host="0.0.0.0").keys_required
    assert make(host="192.168.1.5", require_api_key=False).keys_required
    assert not make(host="127.0.0.1").keys_required
    assert not make(host="::1").keys_required


def test_keys_and_roles(locked):
    server, admin = locked
    http = server.http
    say = {"input": "Hi."}
    assert http.post("/v1/audio/speech", json=say).status_code == 401
    assert http.get("/v1/system", headers=bearer("vk_wrong")).status_code == 401
    assert http.get("/v1/system", headers=bearer(admin)).status_code == 200
    made = http.post("/v1/keys", json={"name": "Caller"}, headers=bearer(admin)).json()
    speech = bearer(made["key"])
    assert http.post("/v1/audio/speech", json=say, headers=speech).status_code == 200
    for path in ("/v1/system", "/v1/keys", "/v1/generations", "/v1/jobs", "/metrics"):
        assert http.get(path, headers=speech).status_code == 403, path
    listed = http.get("/v1/keys", headers=bearer(admin)).json()["data"]
    assert made["key"] not in json.dumps(listed) and "hash" not in listed[0]
    stored = server.state.storage.rows("SELECT * FROM api_keys")
    assert made["key"] not in json.dumps(stored)
    first = next(k for k in listed if k["role"] == "admin")
    assert http.delete(f"/v1/keys/{first['id']}", headers=bearer(admin)).status_code == 409
    assert http.delete(f"/v1/keys/{made['id']}", headers=bearer(admin)).status_code == 204
    assert http.post("/v1/audio/speech", json=say, headers=speech).status_code == 401


async def test_tokens(locked):
    server, admin = locked
    http = server.http

    def token(scope):
        body = {"scope": scope}
        return http.post("/v1/realtime/tokens", json=body, headers=bearer(admin)).json()["token"]

    media, live = token("media"), token("realtime")
    assert http.get(f"/v1/voices/af_heart/preview?token={media}").status_code == 200
    assert http.get(f"/v1/voices/af_heart/preview?token={live}").status_code == 401
    assert http.get(f"/v1/voices/af_heart/preview?token={media}x").status_code == 401
    assert http.get("/v1/voices/af_heart/preview?token=é.1.2").status_code == 401
    assert http.get(f"/v1/system?token={media}").status_code == 401
    start = json.dumps({"type": "start"})
    async with connect(f"{server.ws}?token={live}") as socket:
        await socket.send(start)
        assert json.loads(await socket.recv())["type"] == "ready"
    async with connect(server.ws, additional_headers=bearer(admin)) as socket:
        await socket.send(start)
        assert json.loads(await socket.recv())["type"] == "ready"
    async with connect(server.ws) as socket:
        assert json.loads(await socket.recv())["code"] == "invalid_api_key"


async def test_other_websites_are_blocked(server):
    http = server.http
    evil = {"Origin": "https://evil.example"}
    assert http.get("/v1/voices", headers=evil).status_code == 403
    assert http.post("/v1/audio/speech", headers=evil, json={"input": "Hi"}).status_code == 403
    assert http.get("/v1/voices", headers={"Host": "evil.example"}).status_code == 403
    assert http.get("/v1/voices", headers={"Origin": "null"}).status_code == 403
    assert http.get("/v1/voices", headers={"Origin": server.url}).status_code == 200
    with pytest.raises(InvalidStatus):
        await connect(server.ws, origin="https://evil.example")


def test_allowed_website(make_server):
    server = make_server(allowed_origins=["https://app.example"])
    headers = {"Origin": "https://app.example", "Access-Control-Request-Method": "POST"}
    response = server.http.options("/v1/audio/speech", headers=headers)
    assert response.headers["access-control-allow-origin"] == "https://app.example"


def test_rate_limit(make_server):
    server = make_server(rate_limit=5)
    codes = [server.http.get("/v1/voices").status_code for _ in range(8)]
    assert codes[:5] == [200] * 5 and 429 in codes


def test_files_outside_the_web_folder_are_not_served(make_server, tmp_path):
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<p>app</p>")
    (tmp_path / "secret.txt").write_text("secret")
    server = make_server(web_dir=web)
    assert "app" in server.http.get("/studio").text
    for path in ("/..%2fsecret.txt", "/%2e%2e/secret.txt", "/..%5csecret.txt"):
        assert "secret" not in httpx.get(server.url + path).text
