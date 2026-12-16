"""Rewrite RSS and Atom feeds: point items to the link page and keep recent ones."""

import io
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

ATOM_NS = "{http://www.w3.org/2005/Atom}"


class FeedError(Exception):
    """The feed could not be downloaded or is not usable."""


@dataclass(frozen=True)
class Format:
    name: str
    item: str
    id: str
    dates: tuple[str, ...]
    parse_date: Callable[[str], datetime]


RSS = Format("RSS", "item", "guid", ("pubDate",), parsedate_to_datetime)
ATOM = Format(
    "Atom",
    f"{ATOM_NS}entry",
    f"{ATOM_NS}id",
    (f"{ATOM_NS}published", f"{ATOM_NS}updated"),
    datetime.fromisoformat,
)


@dataclass(frozen=True)
class Feed:
    format: Format
    root: ET.Element
    parent: ET.Element
    """The element that contains the items."""
    namespaces: dict[str, str]
    """Prefix used for each namespace URI."""

    def items(self) -> list[ET.Element]:
        return self.parent.findall(self.format.item)


def _is_tracking(param: str) -> bool:
    name = param.partition("=")[0].lower()
    return name == "xtor" or name.startswith("utm_")


def clean_url(url: str) -> str:
    """Remove tracking parameters, leaving the rest of the URL as it is."""
    parts = urlsplit(url)
    query = "&".join(p for p in parts.query.split("&") if p and not _is_tracking(p))
    return urlunsplit(parts._replace(query=query))


def page_link(page_url: str, url: str) -> str:
    """Address of the link page for an article."""
    return f"{page_url}?url={quote(clean_url(url), safe='')}"


def _namespace(element: ET.Element) -> str:
    return element.tag[1:].partition("}")[0] if element.tag.startswith("{") else ""


def _restore_default_namespaces(element: ET.Element, prefixed: set[str], default: str) -> None:
    """Keep <div xmlns="..."> as it is written.

    ElementTree would give it a prefix (<html:div>), and readers that show the
    content of an article as HTML would not recognise its tags.
    """
    uri = _namespace(element)
    if uri not in prefixed:
        element.tag = element.tag.rpartition("}")[2]
        if uri != default:
            element.set("xmlns", uri)
        default = uri
    for child in element:
        _restore_default_namespaces(child, prefixed, default)


def parse_feed(xml: bytes) -> Feed:
    try:
        events = ET.iterparse(io.BytesIO(xml), events=("start-ns",))
        declared = [(prefix or "", uri or "") for _, (prefix, uri) in events]
        root = ET.fromstring(xml)
    except (ET.ParseError, LookupError, ValueError) as e:
        raise FeedError(f"feed is not valid XML: {e}") from e

    namespaces = {uri: prefix for prefix, uri in declared if prefix}
    root_namespace = _namespace(root)
    if root_namespace and ("", root_namespace) in declared:
        namespaces[root_namespace] = ""
    for child in root:
        _restore_default_namespaces(child, set(namespaces), root_namespace)

    if root.tag == "rss" and (channel := root.find("channel")) is not None:
        return Feed(RSS, root, channel, namespaces)
    if root.tag == f"{ATOM_NS}feed":
        return Feed(ATOM, root, root, namespaces)
    raise FeedError("feed is neither RSS 2.0 nor Atom")


def _link_url(link: ET.Element, format: Format) -> str:
    url = link.get("href") if format is ATOM else link.text
    return (url or "").strip()


def _links(item: ET.Element, format: Format) -> list[ET.Element]:
    """The links that lead to the article."""
    if format is ATOM:
        links = [link for link in item.findall(f"{ATOM_NS}link") if link.get("rel", "alternate") == "alternate"]
    else:
        links = item.findall("link")
    return [link for link in links if _link_url(link, format)]


def rewrite_links(feed: Feed, feed_url: str, page_url: str) -> None:
    """Point every item to the link page."""
    found = False
    for item in feed.items():
        for link in _links(item, feed.format):
            try:
                url = urljoin(feed_url, _link_url(link, feed.format))
                if urlsplit(url).scheme not in ("http", "https"):
                    continue
                target = page_link(page_url, url)
            except ValueError:
                continue  # Not a usable URL: leave the item as it is.
            if feed.format is ATOM:
                link.set("href", target)
            else:
                link.text = target
            found = True
    if not found:
        raise FeedError("feed has no item links")


def _key(item: ET.Element, format: Format) -> str | None:
    """What identifies an article from one version of the feed to the next."""
    if id := (item.findtext(format.id) or "").strip():
        return id
    links = _links(item, format)
    return _link_url(links[0], format) if links else None


def _date(item: ET.Element, format: Format) -> datetime | None:
    for tag in format.dates:
        try:
            date = format.parse_date((item.findtext(tag) or "").strip())
        except ValueError:
            continue
        return date if date.tzinfo else date.replace(tzinfo=UTC)
    return None


def add_history(feed: Feed, previous: Feed, keep_days: int, now: datetime) -> None:
    """Add the recent articles of the previous version that left the feed."""
    if keep_days == 0:
        return
    if previous.format is not feed.format:
        raise FeedError(f"format changed from {previous.format.name} to {feed.format.name}")

    seen = {_key(item, feed.format) for item in feed.items()}
    kept: list[tuple[datetime, ET.Element]] = []
    for item in previous.items():
        key = _key(item, feed.format)
        date = _date(item, feed.format)
        if key is None or key in seen or date is None or now - date > timedelta(days=keep_days):
            continue
        seen.add(key)
        kept.append((date, item))
    kept.sort(key=lambda entry: entry[0], reverse=True)

    position = list(feed.parent).index(feed.items()[-1]) + 1
    feed.parent[position:position] = [item for _, item in kept]
    for uri, prefix in previous.namespaces.items():
        if prefix not in feed.namespaces.values():
            feed.namespaces.setdefault(uri, prefix)


def serialize(feed: Feed) -> bytes:
    for uri, prefix in feed.namespaces.items():
        try:
            # Keep the feed's own prefixes (media:, atom:) instead of ns0:, ns1:.
            ET.register_namespace(prefix, uri)
        except ValueError:
            pass  # Reserved prefix: ElementTree picks another one.
    xml: bytes = ET.tostring(feed.root, encoding="utf-8", xml_declaration=True)
    return xml
