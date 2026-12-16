"""Read and validate feeds.toml."""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TypeGuard
from urllib.parse import urlsplit

DEFAULT_KEEP_DAYS = 3
NAME = re.compile(r"[a-z0-9-]+")


class ConfigError(Exception):
    """The configuration is missing or invalid."""


@dataclass(frozen=True)
class Config:
    page_url: str
    keep_days: int
    feeds: dict[str, str]


def _is_web_url(value: object) -> TypeGuard[str]:
    if not isinstance(value, str):
        return False
    try:
        parts = urlsplit(value)
        return parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False


def load_config(path: Path) -> Config:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ConfigError(f"cannot read {path}: {e}") from e

    unknown = data.keys() - {"page_url", "keep_days", "feeds"}
    if unknown:
        raise ConfigError(f"unknown setting: {', '.join(sorted(unknown))}")

    page_url = data.get("page_url")
    if not _is_web_url(page_url) or "?" in page_url or "#" in page_url:
        raise ConfigError("page_url must be an http(s) URL without a query or fragment")

    keep_days = data.get("keep_days", DEFAULT_KEEP_DAYS)
    if type(keep_days) is not int or keep_days < 0:
        raise ConfigError("keep_days must be a whole number, 0 or more")

    feeds = data.get("feeds")
    if not isinstance(feeds, dict) or not feeds:
        raise ConfigError("no feeds configured")
    for name, url in feeds.items():
        if not NAME.fullmatch(name):
            raise ConfigError(f"invalid feed name {name!r}: use only a-z, 0-9 and -")
        if not _is_web_url(url):
            raise ConfigError(f"feed {name}: the URL must be http(s)")

    return Config(page_url=page_url, keep_days=keep_days, feeds=feeds)
