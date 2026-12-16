"""Generate RSS and Atom feeds whose items open a page linking to the original and archived article."""

import os
import sys
import tempfile
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen

from feed_archived.config import Config, ConfigError, load_config
from feed_archived.feed import FeedError, add_history, parse_feed, rewrite_links, serialize

CONFIG = Path("feeds.toml")
OUTPUT = Path("public/feeds")
USER_AGENT = "Mozilla/5.0 (compatible; feed-archived; +https://github.com/vmttn/feed-archived)"
TIMEOUT = 30.0


def fetch_feed(url: str) -> bytes:
    try:
        request = Request(url, headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=TIMEOUT) as response:
            status: int = response.status
            body: bytes = response.read()
    except (OSError, HTTPException, ValueError) as e:
        raise FeedError(f"download failed: {e}") from e
    if status != 200:
        raise FeedError(f"download failed: HTTP {status}")
    return body


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def update_feed(name: str, url: str, config: Config, output: Path, now: datetime) -> None:
    path = output / f"{name}.xml"
    feed = parse_feed(fetch_feed(url))
    rewrite_links(feed, url, config.page_url)
    if path.exists():
        try:
            add_history(feed, parse_feed(path.read_bytes()), config.keep_days, now)
        except (FeedError, OSError) as e:
            print(f"warning: {name}: previous version ignored: {e}", file=sys.stderr)
    _write_atomic(path, serialize(feed))


def main(config_path: Path = CONFIG, output: Path = OUTPUT) -> int:
    try:
        config = load_config(config_path)
    except ConfigError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    failed = False
    now = datetime.now(UTC)
    for name, url in config.feeds.items():
        try:
            update_feed(name, url, config, output, now)
        except (FeedError, OSError) as e:
            print(f"error: {name}: {e}", file=sys.stderr)
            failed = True

    for path in output.glob("*.xml"):
        if path.stem not in config.feeds:
            path.unlink()

    return 1 if failed else 0
