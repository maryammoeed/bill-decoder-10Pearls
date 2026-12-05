"""Runtime configuration, read from environment variables (and an optional .env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path

from dotenv import load_dotenv

SOURCE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(SOURCE_DIR / ".env")

# Sensible default model per provider, used when MODEL_NAME is not set.
DEFAULT_MODELS = {
    "anthropic": "claude-sonnet-5-5",
    "openai": "gpt-4.1",
    "gemini": "gemini-3.8-flash",
    "grok": "grok-4",
    "azure": "gpt-4.1",
}

# OpenAI-compatible endpoints for providers that expose one.
DEFAULT_BASE_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "grok": "https://api.x.ai/v1",
}


def resolve_path(value: str) -> Path:
    """Relative paths in .env are relative to the source/ folder, not the shell's cwd."""
    p = Path(value).expanduser()
    return p if p.is_absolute() else (SOURCE_DIR / p).resolve()


def _hosted_secret(name: str) -> str | None:
    """Streamlit Community Cloud: read a secret from st.secrets if it isn't an environment variable."""
    try:
        import streamlit as st

        value = st.secrets.get(name)
        return None if value is None else str(value)
    except Exception:  # not running under Streamlit, or no secrets configured
        return None


def _getenv(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is None:
        value = _hosted_secret(name)
    return default if value is None else value


class ConfigError(RuntimeError):
    """Raised when the configuration is missing or invalid (e.g. no API key)."""


def _bool(name: str, default: bool) -> bool:
    raw = _getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    raw = _getenv(name)
    try:
        return int(raw) if raw not in (None, "") else default
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    api_key: str
    base_url: str | None
    azure_api_version: str
    image_tiles: bool
    verify_pass: bool
    answer_with_image: bool
    answer_model: str
    calculator_tool: bool
    max_workers: int
    request_timeout: int
    cache_dir: Path
    log_dir: Path

    @property
    def label(self) -> str:
        if self.answer_model != self.model:
            return f"{self.provider} / {self.model} (answers: {self.answer_model})"
        return f"{self.provider} / {self.model}"

    def for_answers(self) -> "Settings":
        """Settings for Level 2 answering, which may use a different (cheaper) model."""
        return replace(self, model=self.answer_model)


def get_settings(require_key: bool = True) -> Settings:
    provider = _getenv("MODEL_PROVIDER", "gemini").strip().lower()
    if provider not in DEFAULT_MODELS:
        raise ConfigError(
            f"Unsupported MODEL_PROVIDER {provider!r}. "
            f"Use one of: {', '.join(sorted(DEFAULT_MODELS))}."
        )
    model = _getenv("MODEL_NAME", "").strip() or DEFAULT_MODELS[provider]
    api_key = _getenv("API_KEY", "").strip()
    if require_key and (not api_key or api_key == "your-api-key-here"):
        raise ConfigError(
            "No API key found. Copy source/.env.example to source/.env and set API_KEY "
            f"to a valid {provider} key (or export API_KEY in your shell)."
        )
    base_url = _getenv("BASE_URL", "").strip() or DEFAULT_BASE_URLS.get(provider)
    if provider == "azure" and not base_url:
        raise ConfigError("MODEL_PROVIDER=azure needs BASE_URL set to your Azure OpenAI endpoint.")

    return Settings(
        provider=provider,
        model=model,
        api_key=api_key,
        base_url=base_url,
        azure_api_version=_getenv("AZURE_API_VERSION", "2024-10-21"),
        image_tiles=_bool("IMAGE_TILES", True),
        verify_pass=_bool("VERIFY_PASS", True),
        answer_with_image=_bool("ANSWER_WITH_IMAGE", True),
        answer_model=_getenv("ANSWER_MODEL_NAME", "").strip() or model,
        calculator_tool=_bool("CALCULATOR_TOOL", True),
        max_workers=max(1, _int("MAX_WORKERS", 3)),
        request_timeout=_int("REQUEST_TIMEOUT", 180),
        cache_dir=resolve_path(_getenv("CACHE_DIR") or ".cache"),
        log_dir=resolve_path(_getenv("LOG_DIR") or "logs"),
    )