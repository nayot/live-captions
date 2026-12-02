"""Live captions. The version comes from pyproject.toml (the one place it is set; see CHANGELOG.md)."""
import tomllib
from pathlib import Path


def _version() -> str:
    try:
        with (Path(__file__).resolve().parent.parent / "pyproject.toml").open("rb") as f:
            return tomllib.load(f)["project"]["version"]
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return "unknown"


__version__ = _version()
