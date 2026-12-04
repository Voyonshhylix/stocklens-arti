from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_SAFE_NAME = re.compile(r"^[A-Za-z0-9_-]+$")


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(ROOT / ".env")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    mode: str
    arti_api_key: str = field(repr=False)
    arti_base_url: str
    arti_endpoints: dict[str, str]
    arti_auth_header: str
    arti_auth_scheme: str
    arti_timeout: float
    arti_max_retries: int
    artifacts_dir: Path
    arti_auto_retries: int = 0

    @property
    def is_live(self) -> bool:
        return self.mode.lower() in {"live", "real"}

    @property
    def arti_configured(self) -> bool:
        """只有在 Key、Base URL、认证 Header 和端点映射都显式提供时才视为已配置。"""
        return bool(
            self.arti_api_key
            and self.arti_base_url
            and self.arti_auth_header
            and self.arti_endpoints
        )


def load_settings() -> Settings:
    raw_endpoints = _env("ARTI_ENDPOINTS_JSON", "{}")
    try:
        parsed = json.loads(raw_endpoints)
        endpoints = parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        endpoints = {}
    endpoints = {str(k): str(v) for k, v in endpoints.items()}

    artifacts = Path(_env("ARTIFACTS_DIR", "artifacts"))
    if not artifacts.is_absolute():
        artifacts = ROOT / artifacts

    return Settings(
        mode=_env("STOCKLENS_MODE", "mock"),
        arti_api_key=_env("ARTI_API_KEY"),
        arti_base_url=_env("ARTI_BASE_URL").rstrip("/"),
        arti_endpoints=endpoints,
        arti_auth_header=_env("ARTI_AUTH_HEADER"),
        arti_auth_scheme=_env("ARTI_AUTH_SCHEME", "Bearer"),
        arti_timeout=_env_float("ARTI_TIMEOUT_SECONDS", 10.0),
        arti_max_retries=max(0, min(2, _env_int("ARTI_MAX_RETRIES", 2))),
        artifacts_dir=artifacts,
        arti_auto_retries=max(0, min(1, _env_int("ARTI_AGENT_AUTO_RETRIES", 0))),
    )


settings = load_settings()


def validate_run_id(run_id: str) -> bool:
    return bool(_SAFE_NAME.fullmatch(run_id))
