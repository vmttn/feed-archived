import xml.etree.ElementTree as ET
from urllib.parse import parse_qs, urlsplit

import pytest

from feed_archived.feed import FeedError, parse_feed, rewrite_links, serialize

MEDIA = "{http://search.yahoo.com/mrss/}"
ATOM = "{http://www.w3.org/2005/Atom}"
PAGE = "https://example.github.io/feeds/"
LE_MONDE = "https://www.lemonde.fr/"


def rewrite(xml: bytes, feed_url: str = "https://blog.example/atom.xml") -> bytes:
    feed = parse_feed(xml)
    rewrite_links(feed, feed_url, PAGE)
    return serialize(feed)


def article(link: str | None) -> str:
    assert link is not None
    assert link.startswith(f"{PAGE}?url=")
    return parse_qs(urlsplit(link).query)["url"][0]


def items(xml: bytes) -> list[ET.Element]:
    return ET.fromstring(xml).findall("./channel/item")


def entries(xml: bytes) -> list[ET.Element]:
    return ET.fromstring(xml).findall(f"{ATOM}entry")


def without_link(item: ET.Element) -> str:
    for link in item.findall("link") + item.findall(f"{ATOM}link"):
        if link.get("rel", "alternate") == "alternate":
            item.remove(link)
    return ET.canonicalize(ET.tostring(item, encoding="unicode"), strip_text=True, rewrite_prefixes=True)


def test_rss_links_point_to_the_page(feed_xml: bytes) -> None:
    links = [article(item.findtext("link")) for item in items(rewrite(feed_xml))]

    assert links == [
        f"{LE_MONDE}politique/article/2026/10/10/budget-2027-le-gouvernement-presente-ses-arbitrages_6600001_823448.html",
        f"{LE_MONDE}planete/article/2026/10/10/climat-un-mois-de-septembre-record-en-europe_6600002_3244.html",
        f"{LE_MONDE}sport/live/2026/10/10/en-direct-la-finale-du-top-14_6600003_3242.html",
    ]


def test_atom_links_point_to_the_page(atom_xml: bytes) -> None:
    first, second = entries(rewrite(atom_xml))
    alternate, enclosure = first.findall(f"{ATOM}link")

    assert article(alternate.get("href")) == "https://blog.example/café?id=2"
    assert enclosure.get("href") == "https://blog.example/2.mp3"
    assert article(second.find(f"{ATOM}link").get("href")) == "https://blog.example/one"


def test_everything_but_the_link_is_unchanged(feed_xml: bytes, atom_xml: bytes) -> None:
    for select, xml in ((items, feed_xml), (entries, atom_xml)):
        before = [without_link(item) for item in select(xml)]
        after = [without_link(item) for item in select(rewrite(xml))]

        assert before
        assert after == before


def test_channel_links_are_unchanged(feed_xml: bytes, atom_xml: bytes) -> None:
    channel = ET.fromstring(rewrite(feed_xml)).find("channel")
    atom = ET.fromstring(rewrite(atom_xml))

    assert channel.findtext("link") == f"{LE_MONDE}rss/une.xml"
    assert channel.find(f"{ATOM}link").get("href") == f"{LE_MONDE}rss/une.xml"
    assert [link.get("href") for link in atom.findall(f"{ATOM}link")] == [
        "https://blog.example/atom.xml",
        "https://blog.example/",
    ]


def test_namespace_prefixes_survive(feed_xml: bytes, atom_xml: bytes) -> None:
    # Alternate formats: they use different prefixes for the same namespace.
    for _ in range(2):
        rss = rewrite(feed_xml).decode("utf-8")
        assert "<media:content " in rss
        assert "<atom:link " in rss
        assert "ns0:" not in rss

        atom = rewrite(atom_xml).decode("utf-8")
        assert "<feed " in atom
        assert "<media:thumbnail " in atom
        assert "ns0:" not in atom


def test_html_content_keeps_plain_tags(atom_xml: bytes) -> None:
    html = b'<div xmlns="http://www.w3.org/1999/xhtml"><p>Hello</p></div>'

    once = rewrite(atom_xml)

    assert html in once
    assert html in serialize(parse_feed(once))


def test_local_default_namespace_does_not_leak(atom_xml: bytes) -> None:
    rewrite(atom_xml)
    xml = b"""<rss version="2.0"><channel><link xmlns="http://www.w3.org/2005/Atom" rel="self" href="x"/>
    <item><link>https://a.example/1</link></item></channel></rss>"""

    out = ET.fromstring(rewrite(xml))

    assert out.tag == "rss"
    assert out.find(f"channel/{ATOM}link") is not None


def test_output_is_utf8_with_declaration(feed_xml: bytes) -> None:
    out = rewrite(feed_xml)

    assert out.startswith(b"<?xml")
    assert "Actualités".encode() in out


def test_items_without_a_usable_link_are_unchanged() -> None:
    xml = b"""<rss version="2.0"><channel>
    <item><title>none</title></item>
    <item><link>javascript:alert(1)</link></item>
    <item><link>http://[broken</link></item>
    <item><link>https://a.example/1</link></item>
    </channel></rss>"""

    links = [item.findtext("link") for item in items(rewrite(xml))]

    assert links[:3] == [None, "javascript:alert(1)", "http://[broken"]
    assert article(links[3]) == "https://a.example/1"


@pytest.mark.parametrize(
    "xml",
    [
        b'<rss version="2.0"><channel><title>t</title></channel></rss>',
        b'<rss version="2.0"><channel><item><title>t</title></item></channel></rss>',
        b'<feed xmlns="http://www.w3.org/2005/Atom"><title>t</title></feed>',
        b"<html><body>Access denied</body></html>",
        b"<html><body>Access denied",
        b'<?xml version="1.0" encoding="nonsense"?><rss/>',
        b"",
    ],
)
def test_unusable_feed_is_rejected(xml: bytes) -> None:
    with pytest.raises(FeedError):
        rewrite(xml)
