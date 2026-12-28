"""Tiny .env reader, so no extra dependency is needed.

Real environment variables always win over values in the .env file.
"""
import os
from pathlib import Path


def load_env(path: Path) -> None:
    """Load KEY=value lines from ``path`` into the environment, if it exists."""
    if not path.is_file():
        return
    # utf-8-sig also accepts files saved with a byte-order mark (Windows Notepad).
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]
