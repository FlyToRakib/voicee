"""Request and response shapes. The web app's TypeScript types are generated from these."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

AudioFormat = Literal["mp3", "wav", "flac", "opus", "aac", "pcm"]
FileFormat = Literal["mp3", "wav", "flac", "opus", "aac"]
JobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]


class Strict(BaseModel):
    # Unknown options are an error, so a typo never fails silently.
    model_config = ConfigDict(extra="forbid")


class VoiceObject(Strict):
    id: str


class SpeechRequest(Strict):
    model: str | None = Field(None, examples=["kokoro"])
    input: str = Field(examples=["Welcome to Voicee."])
    voice: str | VoiceObject | None = Field(
        None, description="A voice ID, or a blend such as af_heart(60)+af_bella(40)."
    )
    speed: float = 1.0
    response_format: AudioFormat = "mp3"
    stream_format: Literal["audio", "sse"] = "audio"
    instructions: str | None = Field(None, description="Not supported by Kokoro.")


class SpeechOptions(Strict):
    model: str | None = None
    voice: str | None = None
    speed: float = 1.0
    format: FileFormat = "mp3"
    paragraph_pause: float = Field(0.6, ge=0, le=5)


class JobItem(Strict):
    text: str
    title: str | None = Field(None, max_length=200)
    voice: str | None = None
    speed: float | None = None


class JobRequest(SpeechOptions):
    input: str | None = None
    title: str | None = Field(None, max_length=200)
    items: list[JobItem] | None = Field(None, description="Use instead of input for a batch.")


class SavedOptions(BaseModel):
    model: str
    voice: str
    speed: float
    format: FileFormat
    paragraph_pause: float


class Job(BaseModel):
    id: str
    batch_id: str | None
    title: str
    text: str
    settings: SavedOptions
    status: JobStatus
    progress: float
    chunks_done: int
    chunks_total: int
    error: str | None
    generation_id: str | None
    created: float
    finished: float | None
    generation_seconds: float = Field(description="Time spent generating, without waiting.")


class JobList(BaseModel):
    data: list[Job]


class Generation(BaseModel):
    id: str
    title: str
    text: str
    voice: str
    settings: SavedOptions
    format: FileFormat
    duration: float
    size: int
    peaks: list[float]
    created: float
    generation_seconds: float | None = Field(
        description="Time it took to make. Unknown for some older voiceovers."
    )


class GenerationList(BaseModel):
    data: list[Generation]
    total: int


class RenameRequest(Strict):
    title: str = Field(min_length=1, max_length=200)


class Voice(BaseModel):
    id: str
    name: str
    model: str
    language: str
    language_name: str
    gender: Literal["female", "male"]
    grade: str | None


class VoiceList(BaseModel):
    data: list[Voice]


class Capabilities(BaseModel):
    speed_min: float
    speed_max: float
    blending: bool
    cloning: bool
    instructions: bool
    phonemes: list[str]


class EngineInfo(BaseModel):
    id: str
    name: str
    description: str
    license: str
    state: str = Field(description="ready, downloading, loading, warming, restarting or failed")
    progress: float | None
    error: str | None
    warning: str | None
    device: str | None
    device_name: str | None
    default_voice: str
    sample_rate: int
    capabilities: Capabilities


class EngineList(BaseModel):
    data: list[EngineInfo]


class PresetRequest(Strict):
    name: str = Field(min_length=1, max_length=60)
    settings: SpeechOptions


class Preset(BaseModel):
    id: str
    name: str
    settings: SpeechOptions


class PresetList(BaseModel):
    data: list[Preset]


class WordRequest(Strict):
    term: str = Field(min_length=1, max_length=80)
    pronunciation: str = Field(
        min_length=1, max_length=160, description="A respelling, or phonemes such as /vˈYsi/."
    )

    @field_validator("term", "pronunciation")
    @classmethod
    def tidy(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value or any(c in value for c in "[]()"):
            raise ValueError("Use letters and punctuation, without brackets.")
        return value


class Word(BaseModel):
    id: str
    term: str
    pronunciation: str


class WordList(BaseModel):
    data: list[Word]


class KeyRequest(Strict):
    name: str = Field(min_length=1, max_length=60)
    role: Literal["admin", "speech"] = "speech"


class ApiKey(BaseModel):
    id: str
    name: str
    role: Literal["admin", "speech"]
    prefix: str
    created: float
    last_used: float | None


class NewApiKey(ApiKey):
    key: str = Field(description="Shown only once.")


class ApiKeyList(BaseModel):
    data: list[ApiKey]


class TokenRequest(Strict):
    scope: Literal["realtime", "media"] = "realtime"


class Token(BaseModel):
    token: str
    expires_in: int


class AppSettings(BaseModel):
    device: Literal["auto", "cuda", "cpu"]
    history_days: int


class SettingsUpdate(Strict):
    device: Literal["auto", "cuda", "cpu"] | None = None
    history_days: int | None = Field(None, ge=0, le=3650)


class SystemInfo(BaseModel):
    version: str
    settings: AppSettings
    locked: list[str] = Field(description="Settings fixed by an environment variable.")
    keys_required: bool
    data_dir: str
    audio_bytes: int
    generation_count: int
    free_bytes: int
    max_input_chars: int
    max_job_chars: int
    waiting: int
