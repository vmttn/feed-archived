import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import pytest

from feed_archived.feed import FeedError, add_history, parse_feed, rewrite_links, serialize

NOW = datetime(2026, 10, 10, 12, tzinfo=UTC)
PAGE = "https://example.github.io/feeds/"


def item(id: str, days: float | None = 0, title: str = "t", guid: bool = True) -> str:
    date = "" if days is None else f"<pubDate>{format_datetime(NOW - timedelta(days=days))}</pubDate>"
    key = f"<guid>{id}</guid>" if guid else ""
    return f"<item><title>{title}</title>{key}<link>https://a.example/{id}</link>{date}</item>"


def rss(*items: str) -> bytes:
    return f'<rss version="2.0"><channel><title>c</title>{"".join(items)}</channel></rss>'.encode()


def atom(*entries: tuple[str, str]) -> bytes:
    body = "".join(f'<entry><id>{id}</id><link href="https://a.example/{id}"/>{dates}</entry>' for id, dates in entries)
    return f'<feed xmlns="http://www.w3.org/2005/Atom">{body}</feed>'.encode()


def run(xml: bytes, previous: bytes | None = None, keep_days: int = 3, now: datetime = NOW) -> bytes:
    feed = parse_feed(xml)
    rewrite_links(feed, "https://a.example/feed", PAGE)
    if previous is not None:
        add_history(feed, parse_feed(previous), keep_days, now)
    return serialize(feed)


def names(xml: bytes) -> list[str]:
    """Last letter of each article's link."""
    feed = parse_feed(xml)
    if feed.format.name == "RSS":
        return [(i.findtext("link") or "")[-1] for i in feed.items()]
    return [i.find("{http://www.w3.org/2005/Atom}link").get("href", "")[-1] for i in feed.items()]


def test_articles_that_left_are_kept_newest_first() -> None:
    previous = run(rss(item("a", 2), item("b", 1), item("c", 0.5)))

    assert names(run(rss(item("d"), item("c", 0.5)), previous)) == ["d", "c", "b", "a"]


def test_kept_article_disappears_after_keep_days() -> None:
    first = run(rss(item("a", 0)))
    second = run(rss(item("b", 0)), first, now=NOW + timedelta(days=3))
    third = run(rss(item("b", 0)), second, now=NOW + timedelta(days=3, seconds=1))

    assert names(second) == ["b", "a"]
    assert names(third) == ["b"]


def test_old_article_still_in_the_original_stays() -> None:
    assert names(run(rss(item("a", 30)), run(rss(item("a", 30))))) == ["a"]


def test_changed_article_appears_once_in_its_new_version() -> None:
    out = run(rss(item("a", title="new")), run(rss(item("a", title="old"))))

    assert [i.findtext("title") for i in ET.fromstring(out).iter("item")] == ["new"]


def test_articles_without_guid_are_matched_by_link() -> None:
    previous = run(rss(item("a", guid=False), item("b", guid=False)))

    assert names(run(rss(item("a", guid=False)), previous)) == ["a", "b"]


def test_article_without_readable_date_is_dropped() -> None:
    bad = item("b", None).replace("</item>", "<pubDate>yesterday</pubDate></item>")

    assert names(run(rss(item("c")), run(rss(item("a", None), bad)))) == ["c"]


def test_zero_keep_days_turns_history_off() -> None:
    assert names(run(rss(item("b")), run(rss(item("a"))), keep_days=0)) == ["b"]


def test_kept_links_are_not_rewritten_again() -> None:
    previous = run(rss(item("a")))
    out = run(rss(item("b")), run(rss(item("b")), previous))

    links = [i.findtext("link") for i in ET.fromstring(out).iter("item")]
    assert links[1] == f"{PAGE}?url=https%3A%2F%2Fa.example%2Fa"


def test_unchanged_feed_gives_the_same_bytes(feed_xml: bytes) -> None:
    now = datetime(2026, 10, 10, 18, tzinfo=UTC)
    first = run(feed_xml, now=now)

    assert run(feed_xml, first, now=now) == first


def test_atom_uses_published_then_updated() -> None:
    previous = run(
        atom(
            ("a", "<published>2026-10-01T00:00:00Z</published><updated>2026-10-10T00:00:00Z</updated>"),
            ("b", "<updated>2026-10-10T00:00:00Z</updated>"),
        )
    )

    assert names(run(atom(("c", "")), previous)) == ["c", "b"]


def test_format_change_is_rejected() -> None:
    with pytest.raises(FeedError):
        run(rss(item("a")), run(atom(("b", ""))))
