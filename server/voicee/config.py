"""Settings. Priority: environment variable, then saved setting, then default."""

from __future__ import annotations

import ipaddress
from pathlib import Path
from typing import Annotated, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VOICEE_", env_file=ROOT / ".env", extra="ignore")

    host: str = "127.0.0.1"
    port: int = 8880
    device: Literal["auto", "cuda", "cpu"] = "auto"
    data_dir: Path = ROOT / "data"
    engines_dir: Path = ROOT / "engines"
    web_dir: Path = ROOT / "web" / "dist"
    require_api_key: bool = False
    # Comma-separated in the environment.
    allowed_origins: Annotated[list[str], NoDecode] = []
    allowed_hosts: Annotated[list[str], NoDecode] = []
    max_input_chars: int = 4096
    max_job_chars: int = 500_000
    max_batch_items: int = 500
    max_waiting_requests: int = 32
    max_realtime_sessions: int = 16
    realtime_session_minutes: int = 120
    # Requests per minute for each key or address. 0 turns the limit off.
    rate_limit: int = 0
    synthesis_timeout: float = 120
    # First wait before restarting a crashed engine. It doubles each time.
    restart_delay: float = 1
    # 0 keeps history until it is deleted by hand.
    history_days: int = 0
    min_free_disk_mb: int = 500
    log_level: str = "info"

    @field_validator("allowed_origins", "allowed_hosts", mode="before")
    @classmethod
    def split_commas(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip().rstrip("/") for part in value.split(",") if part.strip()]
        return value

    @property
    def is_local_only(self) -> bool:
        if self.host == "localhost":
            return True
        try:
            return ipaddress.ip_address(self.host).is_loopback
        except ValueError:
            return False

    @property
    def keys_required(self) -> bool:
        """Keys are always required once other machines can reach the server."""
        return self.require_api_key or not self.is_local_only
