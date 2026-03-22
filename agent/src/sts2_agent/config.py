from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]

load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Config:
    openrouter_api_key: str = field(
        default_factory=lambda: os.environ.get("OPENROUTER_API_KEY", "")
    )
    openrouter_model: str = field(
        default_factory=lambda: os.environ.get(
            "OPENROUTER_MODEL", "qwen/qwen3.5-flash-02-23"
        )
    )
    game_api_url: str = field(
        default_factory=lambda: os.environ.get(
            "GAME_API_URL", "http://127.0.0.1:8080"
        )
    )
    ws_host: str = field(
        default_factory=lambda: os.environ.get("WS_HOST", "0.0.0.0")
    )
    ws_port: int = field(
        default_factory=lambda: int(os.environ.get("WS_PORT", "8765"))
    )
    action_delay: float = field(
        default_factory=lambda: float(os.environ.get("ACTION_DELAY", "1.0"))
    )
    max_tokens_combat: int = field(
        default_factory=lambda: int(os.environ.get("MAX_TOKENS_COMBAT", "300"))
    )
    max_tokens_map: int = field(
        default_factory=lambda: int(os.environ.get("MAX_TOKENS_MAP", "200"))
    )
    max_tokens_event: int = field(
        default_factory=lambda: int(os.environ.get("MAX_TOKENS_EVENT", "300"))
    )
    log_level: str = field(
        default_factory=lambda: os.environ.get("LOG_LEVEL", "DEBUG")
    )
    recording_fps: int = field(
        default_factory=lambda: int(os.environ.get("RECORDING_FPS", "15"))
    )
    recording_screen_1: str | None = field(
        default_factory=lambda: os.environ.get("RECORDING_SCREEN_1")
    )
    recording_screen_2: str | None = field(
        default_factory=lambda: os.environ.get("RECORDING_SCREEN_2")
    )
    screenshot_fps: float = field(
        default_factory=lambda: float(os.environ.get("SCREENSHOT_FPS", "30"))
    )
    screenshot_quality: float = field(
        default_factory=lambda: float(os.environ.get("SCREENSHOT_QUALITY", "0.5"))
    )
    data_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "en")
    logs_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "logs")
    recordings_dir: Path = field(
        default_factory=lambda: PROJECT_ROOT / "recordings"
    )

    def max_tokens_for_screen(self, screen: str) -> int:
        return {
            "COMBAT": self.max_tokens_combat,
            "MAP": self.max_tokens_map,
            "EVENT": self.max_tokens_event,
        }.get(screen, 400)
