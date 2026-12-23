"""Shared helpers for resolving configuration and validating tool inputs."""

from __future__ import annotations

import os

_DEFAULT_LANG = "en"
_MODE_TIMEOUTS = {"fast": 120.0, "deep": 300.0}
_DEFAULT_TIMEOUT = _MODE_TIMEOUTS["fast"]


def _explicit_or_env(explicit: str | None, env_name: str) -> str | None:
    if explicit is not None:
        value = explicit.strip()
        if value:
            return value
    env_value = os.environ.get(env_name, "").strip()
    return env_value or None


def resolve_lang(lang: str | None) -> str:
    """Resolve wiki language: explicit value, then ZREAD_LANG, then "en"."""
    return _explicit_or_env(lang, "ZREAD_LANG") or _DEFAULT_LANG


def resolve_model(model: str | None) -> str | None:
    """Resolve model name: explicit value, then ZREAD_MODEL, else None."""
    return _explicit_or_env(model, "ZREAD_MODEL")


def resolve_timeout(mode: str, explicit: float | None) -> float:
    """Resolve timeout in seconds: explicit, then DEEPWIKI_TIMEOUT, then mode default."""
    if explicit is not None:
        return float(explicit)
    raw = os.environ.get("DEEPWIKI_TIMEOUT", "").strip()
    if raw:
        try:
            value = float(raw)
        except ValueError:
            value = None
        if value is not None and value > 0:
            return value
    return _MODE_TIMEOUTS.get(mode, _DEFAULT_TIMEOUT)


def require_nonempty(value: str, name: str) -> None:
    """Validate that ``value`` is not blank, raising ``ValueError`` if empty."""
    if not value.strip():
        raise ValueError(f"{name} must not be empty")


def require_question(question: str) -> None:
    """Validate that a question is non-empty."""
    require_nonempty(question, "question")
