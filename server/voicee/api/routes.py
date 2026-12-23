"""All HTTP and WebSocket endpoints."""

from __future__ import annotations

import asyncio
import base64
import json
import re
import shutil
import time
import zipfile
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, WebSocket
from fastapi.responses import FileResponse, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.background import BackgroundTask

from .. import __version__
from ..audio import EXTENSIONS, FORMATS, Encoder
from ..auth import Caller
from ..errors import VoiceeError, not_found
from ..realtime import serve
from ..scheduler import DIRECT
from ..storage import new_id
from . import schemas as s

router = APIRouter()

PREVIEWS = {
    "en": "Hi there. This is how I sound when I read your script out loud.",
    "es": "Hola. Así es como sueno cuando leo tu texto en voz alta.",
    "fr": "Bonjour. Voici ma voix quand je lis votre texte.",
    "hi": "नमस्ते। जब मैं आपका लेख पढ़ती हूँ तो मेरी आवाज़ ऐसी सुनाई देती है।",
    "it": "Ciao. Questa è la mia voce quando leggo il tuo testo.",
    "ja": "こんにちは。あなたの文章を読むと、こんな声になります。",
    "pt": "Olá. É assim que eu soo quando leio o seu texto.",
    "zh": "你好。这就是我朗读你的文字时的声音。",
}


def _caller(request: Request, scope: str | None = None) -> Caller:
    auth = request.app.state.auth
    caller = auth.identify(request, scope)
    auth.count(caller.id, auth.rate_limit)
    return caller


def any_key(request: Request) -> Caller:
    return _caller(request)


def media_key(request: Request) -> Caller:
    """Accepts a short-lived token in the address, because audio players cannot send headers."""
    return _caller(request, "media")


def admin_key(request: Request) -> Caller:
    caller = _caller(request)
    if caller.role != "admin":
        raise VoiceeError(403, "admin_required", "This needs an admin key.")
    return caller


Any = Annotated[Caller, Depends(any_key)]
Media = Annotated[Caller, Depends(media_key)]
Admin = Annotated[Caller, Depends(admin_key)]


def _job(row: dict) -> dict:
    total = row["chunks_total"] or 1
    return row | {
        "settings": json.loads(row["settings"]),
        "progress": 1.0 if row["status"] == "completed" else row["chunks_done"] / total,
    }


def _generation(row: dict) -> dict:
    return row | {"settings": json.loads(row["settings"]), "peaks": json.loads(row["peaks"])}


# Speech


@router.post(
    "/v1/audio/speech",
    tags=["Speech"],
    response_class=Response,
    responses={200: {"content": {"audio/mpeg": {}}, "description": "Audio"}},
)
async def create_speech(body: s.SpeechRequest, request: Request, _: Any) -> Response:
    """Generate speech. Works with OpenAI clients. Audio is sent while it is generated."""
    app = request.app.state
    if body.instructions:
        raise VoiceeError(
            400, "unsupported_option", "This model does not support instructions.", "instructions"
        )
    limit = app.settings.max_input_chars
    if len(body.input) > limit:
        raise VoiceeError(
            413, "input_too_long",
            f"The text can have up to {limit:,} characters. Use POST /v1/jobs for longer text.",
            "input",
        )  # fmt: skip
    voice = body.voice.id if isinstance(body.voice, s.VoiceObject) else body.voice
    spec = app.speech.resolve(body.model, voice, body.speed)
    chunks = app.speech.plan(body.input, spec, 0.6)
    spec.engine.check_ready()
    audio = app.speech.stream(chunks, spec, DIRECT)
    # Generate the first piece now, so a failure still returns a proper error.
    first = await anext(audio)
    encoder = Encoder(body.response_format, spec.engine.sample_rate)

    async def encoded() -> AsyncIterator[bytes]:
        yield encoder.encode(first)
        async for samples in audio:
            yield encoder.encode(samples)
        yield encoder.finish()

    async def events() -> AsyncIterator[bytes]:
        async for data in encoded():
            if data:
                item = {"type": "speech.audio.delta", "audio": base64.b64encode(data).decode()}
                yield f"data: {json.dumps(item)}\n\n".encode()
        usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        done = {"type": "speech.audio.done", "usage": usage}
        yield f"data: {json.dumps(done)}\n\n".encode()

    headers = {"X-Sample-Rate": str(spec.engine.sample_rate), "Cache-Control": "no-store"}
    if body.stream_format == "sse":
        return StreamingResponse(events(), media_type="text/event-stream", headers=headers)
    return StreamingResponse(encoded(), media_type=FORMATS[body.response_format], headers=headers)


@router.websocket("/v1/realtime/speech")
async def realtime_speech(socket: WebSocket) -> None:
    app = socket.app.state
    await socket.accept()
    try:
        caller = app.auth.identify(socket, "realtime")
        app.auth.count(caller.id, app.auth.rate_limit)
        if app.realtime_sessions >= app.settings.max_realtime_sessions:
            raise VoiceeError(429, "too_many_sessions", "Too many realtime sessions are open.")
    except VoiceeError as error:
        await socket.send_json({"type": "error", "code": error.code, "message": error.message})
        await socket.close(1008, error.code)
        return
    app.realtime_sessions += 1
    try:
        await serve(socket, app.speech, app.settings.realtime_session_minutes)
    finally:
        app.realtime_sessions -= 1


@router.post("/v1/realtime/tokens", tags=["Realtime"], response_model=s.Token)
async def create_token(body: s.TokenRequest, request: Request, _: Any) -> dict:
    """Make a short-lived token, for browsers that cannot send an Authorization header."""
    token, seconds = request.app.state.auth.create_token(body.scope)
    return {"token": token, "expires_in": seconds}


# Models and voices


@router.get("/v1/models", tags=["Models and voices"])
async def list_models(request: Request, _: Any) -> dict:
    registry = request.app.state.registry
    return {
        "object": "list",
        "data": [
            {"id": e.id, "object": "model", "created": int(registry.started), "owned_by": "voicee"}
            for e in registry.engines.values()
        ],
    }


@router.get("/v1/voices", tags=["Models and voices"], response_model=s.VoiceList)
async def list_voices(
    request: Request,
    _: Any,
    model: str | None = None,
    language: str | None = None,
    gender: str | None = None,
) -> dict:
    engine = request.app.state.registry.get(model)
    voices = [
        voice | {"model": engine.id}
        for voice in engine.voices.values()
        if (not language or voice["language"].lower().startswith(language.lower()))
        and (not gender or voice["gender"] == gender)
    ]
    return {"data": voices}


@router.get(
    "/v1/voices/{voice_id}/preview", tags=["Models and voices"], response_class=FileResponse
)
async def preview_voice(voice_id: str, request: Request, _: Media, model: str | None = None):
    """A short sample. Made once, then kept."""
    app = request.app.state
    spec = app.speech.resolve(model, voice_id)
    if len(spec.parts) > 1 or spec.name not in spec.engine.voices:
        raise not_found("voice")
    folder = app.settings.data_dir / "previews" / spec.engine.id
    path = folder / f"{spec.name}.mp3"
    if not path.exists():
        spec.engine.check_ready()
        folder.mkdir(parents=True, exist_ok=True)
        text = PREVIEWS[spec.language.split("-")[0]]
        chunks = app.speech.plan(text, spec, 0)
        audio = [part async for part in app.speech.stream(chunks, spec, DIRECT)]
        partial = folder / f"{new_id(spec.name)}.partial"
        encoder = Encoder("mp3", spec.engine.sample_rate, partial)
        for part in audio:
            encoder.encode(part)
        encoder.finish()
        partial.replace(path)
    return FileResponse(
        path, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=86400"}
    )


def _engine(engine) -> dict:
    return engine.manifest | {
        "state": engine.state, "progress": engine.progress, "error": engine.error,
        "warning": engine.warning, "device": engine.device, "device_name": engine.device_name,
    }  # fmt: skip


@router.get("/v1/engines", tags=["Models and voices"], response_model=s.EngineList)
async def list_engines(request: Request, _: Any) -> dict:
    return {"data": [_engine(e) for e in request.app.state.registry.engines.values()]}


@router.post(
    "/v1/engines/{engine_id}/restart", tags=["Models and voices"], response_model=s.EngineInfo
)
async def restart_engine(engine_id: str, request: Request, _: Admin) -> dict:
    engine = request.app.state.registry.get(engine_id)
    await engine.restart()
    return _engine(engine)


# Jobs


@router.post("/v1/jobs", tags=["Jobs"], response_model=s.JobList, status_code=202)
async def create_job(body: s.JobRequest, request: Request, _: Any) -> dict:
    """Queue one long voiceover with `input`, or a batch with `items`."""
    app = request.app.state
    if (body.input is None) == (body.items is None):
        raise VoiceeError(400, "invalid_job", "Send either 'input' or 'items'.", "input")
    if body.items is not None and not 1 <= len(body.items) <= app.settings.max_batch_items:
        raise VoiceeError(
            400, "invalid_job",
            f"A batch needs between 1 and {app.settings.max_batch_items} items.", "items",
        )  # fmt: skip
    shared = {
        "model": body.model, "voice": body.voice, "speed": body.speed, "format": body.format,
        "paragraph_pause": body.paragraph_pause,
    }  # fmt: skip
    if body.items is None:
        items = [shared | {"text": body.input, "title": body.title}]
    else:
        items = [
            shared
            | {
                "text": item.text, "title": item.title, "voice": item.voice or body.voice,
                "speed": body.speed if item.speed is None else item.speed,
            }
            for item in body.items
        ]  # fmt: skip
    return {"data": [_job(row) for row in app.jobs.create(items, body.items is not None)]}


@router.get("/v1/jobs", tags=["Jobs"], response_model=s.JobList)
async def list_jobs(
    request: Request,
    _: Admin,
    batch_id: str | None = None,
    active: bool = False,
    batches: bool = False,
    limit: int = 500,
) -> dict:
    where, args = ["1 = 1"], []
    if batch_id:
        where.append("batch_id = ?")
        args.append(batch_id)
    if active:
        where.append("status IN ('queued', 'running')")
    if batches:
        where.append("batch_id IS NOT NULL")
    rows = request.app.state.storage.rows(
        f"SELECT * FROM jobs WHERE {' AND '.join(where)} ORDER BY seq DESC LIMIT ?",
        *args, max(1, min(limit, 1000)),
    )  # fmt: skip
    return {"data": [_job(row) for row in rows]}


@router.get("/v1/jobs/{job_id}", tags=["Jobs"], response_model=s.Job)
async def get_job(job_id: str, request: Request, _: Any) -> dict:
    return _job(request.app.state.jobs.get(job_id))


@router.get("/v1/jobs/{job_id}/events", tags=["Jobs"], response_class=StreamingResponse)
async def job_events(job_id: str, request: Request, _: Any) -> StreamingResponse:
    """Live progress as server-sent events. Ends when the job stops."""
    jobs = request.app.state.jobs
    jobs.get(job_id)

    async def stream() -> AsyncIterator[str]:
        async for row in jobs.events(job_id):
            yield f"data: {s.Job(**_job(row)).model_dump_json()}\n\n"

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"}
    )


@router.get("/v1/jobs/{job_id}/audio", tags=["Jobs"], response_class=StreamingResponse)
async def job_audio(job_id: str, request: Request, _: Media):
    """MP3 that can be played while the job is still running."""
    app = request.app.state
    job = app.jobs.get(job_id)
    if job["generation_id"]:
        return _audio_file(request, job["generation_id"])
    if job["status"] not in ("queued", "running"):
        raise not_found("audio")
    rate = app.registry.get(json.loads(job["settings"])["model"]).sample_rate

    async def stream() -> AsyncIterator[bytes]:
        encoder = Encoder("mp3", rate)
        async for samples in app.jobs.follow_audio(job_id):
            yield encoder.encode(samples)
        yield encoder.finish()

    return StreamingResponse(
        stream(), media_type="audio/mpeg", headers={"Cache-Control": "no-store"}
    )


@router.post("/v1/jobs/{job_id}/cancel", tags=["Jobs"], response_model=s.Job)
async def cancel_job(job_id: str, request: Request, _: Any) -> dict:
    return _job(request.app.state.jobs.cancel(job_id))


@router.post("/v1/jobs/{job_id}/retry", tags=["Jobs"], response_model=s.Job)
async def retry_job(job_id: str, request: Request, _: Any) -> dict:
    return _job(request.app.state.jobs.retry(job_id))


@router.get("/v1/batches/{batch_id}/download", tags=["Jobs"], response_class=FileResponse)
async def download_batch(batch_id: str, request: Request, _: Media) -> FileResponse:
    """Every finished file of a batch, as one ZIP."""
    storage = request.app.state.storage
    rows = storage.rows(
        "SELECT g.title, g.file FROM jobs j JOIN generations g ON g.id = j.generation_id "
        "WHERE j.batch_id = ? ORDER BY j.seq",
        batch_id,
    )
    if not rows:
        raise not_found("batch")
    path = storage.jobs_dir / f"{new_id('zip')}.zip"

    def build() -> None:
        # Audio is already compressed, so storing it is faster and just as small.
        with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as archive:
            for number, row in enumerate(rows, 1):
                audio = storage.audio_dir / row["file"]
                if audio.exists():
                    name = f"{number:03} {_file_name(row['title'])}{audio.suffix}"
                    archive.write(audio, name)

    await asyncio.to_thread(build)
    return FileResponse(
        path, media_type="application/zip", filename="voicee-batch.zip",
        background=BackgroundTask(path.unlink, missing_ok=True),
    )  # fmt: skip


# History


def _file_name(title: str) -> str:
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", title).strip(" .")[:80] or "voiceover"


@router.get("/v1/generations", tags=["History"], response_model=s.GenerationList)
async def list_generations(
    request: Request, _: Admin, search: str = "", limit: int = 30, offset: int = 0
) -> dict:
    storage = request.app.state.storage
    escaped = re.sub(r"([\\%_])", r"\\\1", search.strip())
    pattern = f"%{escaped}%"
    where = r"(title LIKE ? ESCAPE '\' OR text LIKE ? ESCAPE '\' OR voice LIKE ? ESCAPE '\')"
    args = (pattern, pattern, pattern)
    total = storage.row(f"SELECT COUNT(*) AS n FROM generations WHERE {where}", *args)["n"]
    rows = storage.rows(
        f"SELECT * FROM generations WHERE {where} ORDER BY created DESC LIMIT ? OFFSET ?",
        *args, max(1, min(limit, 200)), max(0, offset),
    )  # fmt: skip
    return {"data": [_generation(row) for row in rows], "total": total}


def _find(request: Request, generation_id: str) -> dict:
    row = request.app.state.storage.row("SELECT * FROM generations WHERE id = ?", generation_id)
    if not row:
        raise not_found("voiceover")
    return row


@router.get("/v1/generations/{generation_id}", tags=["History"], response_model=s.Generation)
async def get_generation(generation_id: str, request: Request, _: Any) -> dict:
    return _generation(_find(request, generation_id))


def _audio_file(request: Request, generation_id: str, download: bool = False) -> FileResponse:
    row = _find(request, generation_id)
    path = request.app.state.storage.audio_dir / row["file"]
    if not path.exists():
        raise not_found("audio file")
    fmt = row["format"]
    name = _file_name(row["title"])
    return FileResponse(
        path,
        media_type=FORMATS[fmt],
        filename=f"{name}.{EXTENSIONS.get(fmt, fmt)}",
        content_disposition_type="attachment" if download else "inline",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.get("/v1/generations/{generation_id}/audio", tags=["History"], response_class=FileResponse)
async def generation_audio(
    generation_id: str, request: Request, _: Media, download: bool = False
) -> FileResponse:
    return _audio_file(request, generation_id, download)


@router.patch("/v1/generations/{generation_id}", tags=["History"], response_model=s.Generation)
async def rename_generation(
    generation_id: str, body: s.RenameRequest, request: Request, _: Admin
) -> dict:
    _find(request, generation_id)
    request.app.state.storage.run(
        "UPDATE generations SET title = ? WHERE id = ?", body.title.strip(), generation_id
    )
    return _generation(_find(request, generation_id))


@router.delete("/v1/generations/{generation_id}", tags=["History"], status_code=204)
async def delete_generation(generation_id: str, request: Request, _: Admin) -> None:
    if not request.app.state.storage.delete_generation(generation_id):
        raise not_found("voiceover")


# Presets


def _preset(row: dict) -> dict:
    return row | {"settings": json.loads(row["settings"])}


@router.get("/v1/presets", tags=["Presets"], response_model=s.PresetList)
async def list_presets(request: Request, _: Any) -> dict:
    rows = request.app.state.storage.rows("SELECT * FROM presets ORDER BY name COLLATE NOCASE")
    return {"data": [_preset(row) for row in rows]}


@router.post("/v1/presets", tags=["Presets"], response_model=s.Preset, status_code=201)
async def create_preset(body: s.PresetRequest, request: Request, _: Admin) -> dict:
    """Save settings under a name. Saving an existing name replaces it."""
    app = request.app.state
    app.speech.resolve(body.settings.model, body.settings.voice, body.settings.speed)
    app.storage.run("DELETE FROM presets WHERE name = ? COLLATE NOCASE", body.name.strip())
    row = {
        "id": new_id("preset"), "name": body.name.strip(),
        "settings": body.settings.model_dump_json(), "created": time.time(),
    }  # fmt: skip
    app.storage.insert("presets", **row)
    return _preset(row)


@router.delete("/v1/presets/{preset_id}", tags=["Presets"], status_code=204)
async def delete_preset(preset_id: str, request: Request, _: Admin) -> None:
    if not request.app.state.storage.run("DELETE FROM presets WHERE id = ?", preset_id):
        raise not_found("preset")


# Pronunciation


@router.get("/v1/dictionary", tags=["Pronunciation"], response_model=s.WordList)
async def list_words(request: Request, _: Any) -> dict:
    return {
        "data": request.app.state.storage.rows(
            "SELECT * FROM dictionary ORDER BY term COLLATE NOCASE"
        )
    }


@router.post("/v1/dictionary", tags=["Pronunciation"], response_model=s.Word, status_code=201)
async def save_word(body: s.WordRequest, request: Request, _: Admin) -> dict:
    """Add a word. Saving an existing word replaces it."""
    storage = request.app.state.storage
    storage.run("DELETE FROM dictionary WHERE term = ?", body.term)
    row = {"id": new_id("word"), **body.model_dump(), "created": time.time()}
    storage.insert("dictionary", **row)
    return row


@router.delete("/v1/dictionary/{word_id}", tags=["Pronunciation"], status_code=204)
async def delete_word(word_id: str, request: Request, _: Admin) -> None:
    if not request.app.state.storage.run("DELETE FROM dictionary WHERE id = ?", word_id):
        raise not_found("word")


# API keys


@router.get("/v1/keys", tags=["API keys"], response_model=s.ApiKeyList)
async def list_keys(request: Request, _: Admin) -> dict:
    return {"data": request.app.state.storage.rows("SELECT * FROM api_keys ORDER BY created DESC")}


@router.post("/v1/keys", tags=["API keys"], response_model=s.NewApiKey, status_code=201)
async def create_key(body: s.KeyRequest, request: Request, _: Admin) -> dict:
    row, key = request.app.state.auth.create_key(body.name.strip(), body.role)
    return row | {"key": key, "last_used": None}


@router.delete("/v1/keys/{key_id}", tags=["API keys"], status_code=204)
async def delete_key(key_id: str, request: Request, _: Admin) -> None:
    app = request.app.state
    row = app.storage.row("SELECT * FROM api_keys WHERE id = ?", key_id)
    if not row:
        raise not_found("key")
    admins = app.storage.row("SELECT COUNT(*) AS n FROM api_keys WHERE role = 'admin'")["n"]
    if app.settings.keys_required and row["role"] == "admin" and admins == 1:
        raise VoiceeError(
            409, "last_admin_key", "This is the only admin key. Create another one first."
        )
    app.storage.run("DELETE FROM api_keys WHERE id = ?", key_id)


# System


@router.get("/v1/system", tags=["System"], response_model=s.SystemInfo)
async def system_info(request: Request, _: Admin) -> dict:
    app = request.app.state
    usage = app.storage.row("SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) AS size FROM generations")
    return {
        "version": __version__,
        "settings": {"device": app.settings.device, "history_days": app.settings.history_days},
        "locked": app.locked_settings,
        "keys_required": app.settings.keys_required,
        "data_dir": str(app.settings.data_dir.resolve()),
        "audio_bytes": usage["size"],
        "generation_count": usage["n"],
        "free_bytes": shutil.disk_usage(app.settings.data_dir).free,
        "max_input_chars": app.settings.max_input_chars,
        "max_job_chars": app.settings.max_job_chars,
        "waiting": app.scheduler.waiting(),
    }


@router.patch("/v1/settings", tags=["System"], response_model=s.SystemInfo)
async def update_settings(body: s.SettingsUpdate, request: Request, caller: Admin) -> dict:
    app = request.app.state
    changes = body.model_dump(exclude_none=True)
    for key, value in changes.items():
        if key in app.locked_settings:
            raise VoiceeError(
                409, "setting_locked", f"This is set by VOICEE_{key.upper()} on the server.", key
            )
        app.storage.save_setting(key, value)
        previous = getattr(app.settings, key)
        setattr(app.settings, key, value)
        if key == "device" and value != previous:
            for engine in app.registry.engines.values():
                await engine.restart(value)
        if key == "history_days":
            app.storage.purge_history(value)
    return await system_info(request, caller)


@router.get("/health/live", tags=["System"])
async def live() -> dict:
    return {"status": "ok", "version": __version__}


@router.get("/health/ready", tags=["System"])
async def ready(request: Request, response: Response) -> dict:
    engine = request.app.state.registry.default
    if engine.state != "ready":
        response.status_code = 503
    return {"status": engine.state}


@router.get("/metrics", tags=["System"], response_class=Response)
async def metrics(_: Admin) -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
