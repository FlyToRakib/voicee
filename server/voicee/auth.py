"""API keys, short-lived browser tokens, rate limits and browser request checks."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.requests import HTTPConnection

from .config import Settings
from .errors import VoiceeError
from .storage import Storage, new_id

ROLES = ("admin", "speech")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
TOKEN_SECONDS = {"realtime": 60, "media": 3600}


@dataclass(frozen=True, slots=True)
class Caller:
    id: str
    role: str


def _hash(key: str) -> str:
    # Keys carry 256 random bits, so a fast hash is safe here.
    return hashlib.sha256(key.encode()).hexdigest()


class Auth:
    def __init__(self, settings: Settings, storage: Storage) -> None:
        self.settings = settings
        self.storage = storage
        self._secret = secrets.token_bytes(32)
        self._buckets: dict[str, tuple[float, float]] = {}
        self.rate_limit = settings.rate_limit or (120 if settings.keys_required else 0)

    def create_key(self, name: str, role: str) -> tuple[dict, str]:
        key = f"vk_{secrets.token_urlsafe(32)}"
        row = {
            "id": new_id("key"), "name": name, "role": role, "hash": _hash(key),
            "prefix": key[:9], "created": time.time(),
        }  # fmt: skip
        self.storage.insert("api_keys", **row)
        return row, key

    def ensure_admin_key(self) -> str | None:
        """Create the first admin key when keys are required and none exists."""
        if not self.settings.keys_required:
            return None
        if self.storage.row("SELECT id FROM api_keys WHERE role = 'admin'"):
            return None
        return self.create_key("First admin key", "admin")[1]

    def create_token(self, scope: str) -> tuple[str, int]:
        expires = int(time.time()) + TOKEN_SECONDS[scope]
        body = f"{scope}.{expires}"
        return f"{body}.{self._sign(body)}", TOKEN_SECONDS[scope]

    def _sign(self, body: str) -> str:
        return hmac.new(self._secret, body.encode(), hashlib.sha256).hexdigest()

    def check_token(self, token: str, scope: str) -> bool:
        body, _, signature = token.rpartition(".")
        if not hmac.compare_digest(self._sign(body).encode(), signature.encode()):
            return False
        found, _, expires = body.partition(".")
        return found == scope and expires.isdigit() and int(expires) > time.time()

    def identify(self, connection: HTTPConnection, token_scope: str | None = None) -> Caller:
        address = connection.client.host if connection.client else "unknown"
        if not self.settings.keys_required:
            return Caller(address, "admin")
        token = connection.query_params.get("token")
        if token and token_scope and self.check_token(token, token_scope):
            return Caller(address, "speech")
        header = connection.headers.get("authorization", "")
        key = header[7:].strip() if header.lower().startswith("bearer ") else ""
        row = key and self.storage.row("SELECT * FROM api_keys WHERE hash = ?", _hash(key))
        if not row:
            self.count(f"failed:{address}", 30)
            raise VoiceeError(401, "invalid_api_key", "The API key is missing or not valid.")
        if time.time() - (row["last_used"] or 0) > 60:
            self.storage.run(
                "UPDATE api_keys SET last_used = ? WHERE id = ?", time.time(), row["id"]
            )
        return Caller(row["id"], row["role"])

    def count(self, name: str, per_minute: int) -> None:
        """Token bucket. Raises when a caller goes over its limit."""
        if per_minute <= 0:
            return
        now = time.monotonic()
        if len(self._buckets) > 10_000:
            self._buckets.clear()
        level, last = self._buckets.get(name, (float(per_minute), now))
        level = min(per_minute, level + (now - last) * per_minute / 60)
        if level < 1:
            raise VoiceeError(
                429, "rate_limited", "Too many requests. Slow down and try again.",
                retry_after=max(1, int(60 / per_minute)),
            )  # fmt: skip
        self._buckets[name] = (level - 1, now)


class BrowserGuard:
    """Stops other websites from using the local API through the user's browser.

    Applies to HTTP and WebSocket. Apps that are not browsers send no Origin and pass through.
    """

    def __init__(self, app, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    def _problem(self, headers: Headers) -> VoiceeError | None:
        host = headers.get("host", "").lower()
        name = urlsplit(f"//{host}").hostname or ""
        # Without keys, an unknown host name can mean a DNS rebinding attack.
        if not self.settings.keys_required and name not in LOCAL_HOSTS | set(
            self.settings.allowed_hosts
        ):
            return VoiceeError(
                403, "host_not_allowed",
                "This host name is not allowed. Add it to VOICEE_ALLOWED_HOSTS.",
            )  # fmt: skip
        origin = headers.get("origin", "").lower()
        if origin and urlsplit(origin).netloc != host:
            allowed = {o.lower() for o in self.settings.allowed_origins}
            if origin not in allowed and "*" not in allowed:
                return VoiceeError(
                    403, "origin_not_allowed",
                    "This website is not allowed. Add it to VOICEE_ALLOWED_ORIGINS.",
                )  # fmt: skip
        return None

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        problem = self._problem(Headers(scope=scope))
        if not problem:
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.close", "code": 1008, "reason": problem.code})
            return
        body = json.dumps(problem.body()).encode()
        await send(
            {
                "type": "http.response.start", "status": problem.status,
                "headers": [(b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode())],
            }
        )  # fmt: skip
        await send({"type": "http.response.body", "body": body})
