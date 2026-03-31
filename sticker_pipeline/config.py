"""Environment loading helpers for local `.env` and service configuration."""

from __future__ import annotations

import os
from pathlib import Path

_ENV_LOADED = False


def _parse_env_line(line: str) -> tuple[str, str] | None:
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None
    if stripped.startswith("export "):
        stripped = stripped[7:].strip()
    if "=" not in stripped:
        return None

    key, value = stripped.split("=", 1)
    key = key.strip()
    value = value.strip()
    if not key:
        return None

    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = value[1:-1]
    return key, value


def load_dotenv(path: str | Path, *, override: bool = False) -> bool:
    env_path = Path(path)
    if not env_path.exists() or not env_path.is_file():
        return False

    preexisting_keys = set(os.environ)
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        parsed = _parse_env_line(raw_line)
        if not parsed:
            continue
        key, value = parsed
        if override or key not in preexisting_keys:
            os.environ[key] = value
    return True


def ensure_env_loaded() -> None:
    global _ENV_LOADED
    if _ENV_LOADED:
        return

    package_root = Path(__file__).resolve().parent.parent
    candidates = []
    cwd_env = Path.cwd() / ".env"
    root_env = package_root / ".env"

    if cwd_env not in candidates:
        candidates.append(cwd_env)
    if root_env not in candidates:
        candidates.append(root_env)

    for candidate in candidates:
        if load_dotenv(candidate):
            break

    _ENV_LOADED = True


def get_env(*names: str, default: str | None = None) -> str | None:
    ensure_env_loaded()
    for name in names:
        value = os.getenv(name)
        if value not in {None, ""}:
            return value
    return default


def get_required_env(*names: str, error_message: str) -> str:
    value = get_env(*names)
    if value is None:
        raise ValueError(error_message)
    return value


def get_env_bool(*names: str, default: bool = False) -> bool:
    value = get_env(*names)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def get_env_int(*names: str, default: int | None = None) -> int | None:
    value = get_env(*names)
    if value is None:
        return default

    try:
        return int(value)
    except ValueError as exc:
        joined_names = ", ".join(names)
        raise ValueError(f"Environment variable {joined_names} must be an integer.") from exc
