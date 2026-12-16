from http.client import IncompleteRead
from pathlib import Path
from typing import Self
from urllib.request import Request

import pytest

import feed_archived
from feed_archived import fetch_feed, main
from feed_archived.feed import FeedError

NEWS = "https://news.example/rss"
BLOG = "https://blog.example/atom.xml"
EMPTY_FEED = b'<?xml version="1.0"?><rss version="2.0"><channel><title>t</title></channel></rss>'

type Reply = bytes | int | Exception


class FakeResponse:
    def __init__(self, status: int, body: bytes) -> None:
        self.status = status
        self.body = body

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def read(self) -> bytes:
        return self.body


def serve(monkeypatch: pytest.MonkeyPatch, replies: dict[str, Reply]) -> list[Request]:
    """Answer each URL with a body, an HTTP status or an error."""
    requests: list[Request] = []

    def fake_urlopen(request: Request, timeout: float | None = None) -> FakeResponse:
        assert timeout
        requests.append(request)
        reply = replies[request.full_url]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, int):
            return FakeResponse(reply, b"oops")
        return FakeResponse(200, reply)

    monkeypatch.setattr(feed_archived, "urlopen", fake_urlopen)
    return requests


@pytest.fixture
def output(tmp_path: Path) -> Path:
    return tmp_path / "public" / "feeds"


@pytest.fixture
def config(tmp_path: Path) -> Path:
    path = tmp_path / "feeds.toml"
    path.write_text(
        f'page_url = "https://example.github.io/feeds/"\n[feeds]\nnews = "{NEWS}"\nblog = "{BLOG}"\n',
        encoding="utf-8",
    )
    return path


def names(output: Path) -> list[str]:
    return sorted(path.name for path in output.iterdir())


def test_fetch_returns_body(monkeypatch: pytest.MonkeyPatch) -> None:
    requests = serve(monkeypatch, {NEWS: b"<rss/>"})

    assert fetch_feed(NEWS) == b"<rss/>"
    assert requests[0].get_header("User-agent")


@pytest.mark.parametrize("reply", [500, TimeoutError("timed out"), IncompleteRead(b""), UnicodeError("bad host")])
def test_fetch_failure_is_a_feed_error(monkeypatch: pytest.MonkeyPatch, reply: Reply) -> None:
    serve(monkeypatch, {NEWS: reply})

    with pytest.raises(FeedError):
        fetch_feed(NEWS)


def test_main_writes_every_feed(
    monkeypatch: pytest.MonkeyPatch, config: Path, output: Path, feed_xml: bytes, atom_xml: bytes
) -> None:
    serve(monkeypatch, {NEWS: feed_xml, BLOG: atom_xml})

    assert main(config, output) == 0

    assert names(output) == ["blog.xml", "news.xml"]
    for path in output.iterdir():
        assert b"https://example.github.io/feeds/?url=https%3A%2F%2F" in path.read_bytes()


def test_main_keeps_articles_from_the_previous_version(
    monkeypatch: pytest.MonkeyPatch, config: Path, output: Path, feed_xml: bytes, atom_xml: bytes
) -> None:
    recent = atom_xml.replace(b"2026-10-", b"2999-10-")
    serve(monkeypatch, {NEWS: feed_xml, BLOG: recent})
    main(config, output)
    shorter = recent[: recent.index(b"<entry>")] + recent[recent.rindex(b"<entry>") :]
    serve(monkeypatch, {NEWS: feed_xml, BLOG: shorter})

    assert main(config, output) == 0

    assert shorter.count(b"<entry>") == 1
    assert (output / "blog.xml").read_bytes().count(b"<entry>") == 2


@pytest.mark.parametrize("reply", [TimeoutError("timed out"), EMPTY_FEED, b"<html>"])
def test_broken_feed_keeps_its_file_and_does_not_stop_the_others(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    config: Path,
    output: Path,
    atom_xml: bytes,
    reply: Reply,
) -> None:
    serve(monkeypatch, {NEWS: reply, BLOG: atom_xml})
    output.mkdir(parents=True)
    (output / "news.xml").write_bytes(b"last good feed")

    assert main(config, output) == 1

    assert (output / "news.xml").read_bytes() == b"last good feed"
    assert names(output) == ["blog.xml", "news.xml"]
    assert capsys.readouterr().err.startswith("error: news: ")


def test_unreadable_previous_version_is_ignored_with_a_warning(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    config: Path,
    output: Path,
    feed_xml: bytes,
    atom_xml: bytes,
) -> None:
    serve(monkeypatch, {NEWS: feed_xml, BLOG: atom_xml})
    output.mkdir(parents=True)
    (output / "news.xml").write_bytes(b"damaged")

    assert main(config, output) == 0

    assert b"<rss " in (output / "news.xml").read_bytes()
    assert "warning: news: " in capsys.readouterr().err


def test_removed_feed_is_deleted(
    monkeypatch: pytest.MonkeyPatch, config: Path, output: Path, feed_xml: bytes, atom_xml: bytes
) -> None:
    serve(monkeypatch, {NEWS: feed_xml, BLOG: atom_xml})
    output.mkdir(parents=True)
    (output / "old.xml").write_bytes(b"old")

    assert main(config, output) == 0

    assert names(output) == ["blog.xml", "news.xml"]


def test_invalid_config_changes_nothing(monkeypatch: pytest.MonkeyPatch, config: Path, output: Path) -> None:
    requests = serve(monkeypatch, {})
    config.write_text("[feeds]\n", encoding="utf-8")
    output.mkdir(parents=True)
    (output / "old.xml").write_bytes(b"old")

    assert main(config, output) == 1

    assert requests == []
    assert names(output) == ["old.xml"]
