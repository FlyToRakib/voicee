"""Builds the app and serves the web interface."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
import uuid
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.exceptions import HTTPException

from . import __version__
from .api.routes import router
from .auth import Auth, BrowserGuard
from .config import Settings
from .engines import Registry
from .errors import VoiceeError
from .jobs import JobRunner
from .scheduler import Scheduler
from .speech import SpeechService
from .storage import Storage

log = logging.getLogger("voicee")
EDITABLE = ("device", "history_days")
CSP = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "media-src 'self' blob:; connect-src 'self' ws: wss:; frame-ancestors 'none'; base-uri 'none'"
)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        state = app.state
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        storage = Storage(settings.data_dir)
        state.locked_settings = [k for k in EDITABLE if k in settings.model_fields_set]
        for key, value in storage.get_settings().items():
            if key in EDITABLE and key not in state.locked_settings:
                setattr(settings, key, value)
        state.settings = settings
        state.storage = storage
        state.auth = Auth(settings, storage)
        state.registry = Registry(settings)
        state.scheduler = Scheduler(settings.max_waiting_requests)
        state.speech = SpeechService(state.registry, state.scheduler, storage)
        state.jobs = JobRunner(settings, storage, state.speech)
        state.realtime_sessions = 0
        if key := state.auth.ensure_admin_key():
            print(
                f"\n  Your first admin key (shown only once):\n\n    {key}\n\n"
                "  Paste it into the web app to sign in.\n",
                flush=True,
            )
        for engine in state.registry.engines.values():
            await engine.start()
        state.scheduler.start()
        state.jobs.start()
        cleaner = asyncio.create_task(purge_daily(storage, settings))
        try:
            yield
        finally:
            cleaner.cancel()
            await state.jobs.stop()
            await state.scheduler.stop()
            for engine in state.registry.engines.values():
                await engine.stop()
            storage.close()

    app = FastAPI(
        title="Voicee API",
        version=__version__,
        description="Local text-to-speech with files, long jobs and realtime streaming.",
        lifespan=lifespan,
        redoc_url=None,
    )
    app.include_router(router)
    add_errors(app)
    add_web(app, settings)

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        request.state.id = f"req_{uuid.uuid4().hex[:16]}"
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        # Only the path is logged. Script text, keys and tokens never are.
        level = logging.INFO if request.method != "GET" else logging.DEBUG
        elapsed = (time.perf_counter() - started) * 1000
        log.log(
            level, "%s %s %s %.0fms %s",
            request.method, request.url.path, response.status_code, elapsed, request.state.id,
        )  # fmt: skip
        return response

    if settings.allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.allowed_origins,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["X-Request-ID", "X-Sample-Rate"],
        )
    app.add_middleware(BrowserGuard, settings=settings)
    return app


async def purge_daily(storage: Storage, settings: Settings) -> None:
    while True:
        try:
            storage.purge_history(settings.history_days)
        except Exception:
            log.exception("could not clean up history")
        await asyncio.sleep(86_400)


def add_errors(app: FastAPI) -> None:
    def respond(request: Request, error: VoiceeError) -> JSONResponse:
        headers = {"Retry-After": str(error.retry_after)} if error.retry_after else None
        request_id = getattr(request.state, "id", None)
        return JSONResponse(error.body(request_id), error.status, headers)

    @app.exception_handler(VoiceeError)
    async def known(request: Request, error: VoiceeError) -> JSONResponse:
        return respond(request, error)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"][1:]) or None
        message = first["msg"].removeprefix("Value error, ")
        text = f"{field}: {message}" if field else message
        return respond(request, VoiceeError(422, "invalid_request", text, field))

    @app.exception_handler(HTTPException)
    async def http(request: Request, error: HTTPException) -> JSONResponse:
        return respond(request, VoiceeError(error.status_code, "http_error", str(error.detail)))

    @app.exception_handler(Exception)
    async def unknown(request: Request, error: Exception) -> JSONResponse:
        log.error("unexpected error", exc_info=error)
        return respond(request, VoiceeError(500, "internal_error", "Something went wrong."))


def add_web(app: FastAPI, settings: Settings) -> None:
    web = settings.web_dir.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    async def web_app(path: str) -> Response:
        if path.startswith(("v1/", "health/")):
            raise VoiceeError(404, "not_found", "This address does not exist.")
        index = web / "index.html"
        if not index.exists():
            return Response(
                "The Voicee server is running, but the web app is not built yet. "
                "Run the start script, or see /docs for the API.",
                media_type="text/plain",
            )
        file = (web / path).resolve()
        if path and file.is_file() and file.is_relative_to(web):
            hashed = path.startswith("assets/")
            cache = "public, max-age=31536000, immutable" if hashed else "no-cache"
            return FileResponse(file, headers={"Cache-Control": cache})
        if path.startswith("assets/"):
            raise VoiceeError(404, "not_found", "This file does not exist.")
        return FileResponse(
            index, headers={"Cache-Control": "no-cache", "Content-Security-Policy": CSP}
        )
