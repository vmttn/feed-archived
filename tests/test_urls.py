from urllib.parse import parse_qs, urlsplit

import pytest

from feed_archived.feed import clean_url, page_link

ARTICLE = "https://www.lemonde.fr/politique/article/2026/10/10/budget_6600001_823448.html"
PAGE = "https://example.github.io/feeds/"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (f"{ARTICLE}?xtor=RSS-3208", ARTICLE),
        (f"{ARTICLE}?utm_source=x&utm_medium=y", ARTICLE),
        (f"{ARTICLE}?page=2&xtor=RSS-3208&utm_campaign=z&lang=fr", f"{ARTICLE}?page=2&lang=fr"),
        (ARTICLE, ARTICLE),
        (f"{ARTICLE}?page=2#comments", f"{ARTICLE}?page=2#comments"),
    ],
)
def test_clean_url(url: str, expected: str) -> None:
    assert clean_url(url) == expected


def test_page_link_removes_tracking_and_encodes() -> None:
    assert page_link(PAGE, "https://a.example/x?p=1&xtor=RSS-1") == f"{PAGE}?url=https%3A%2F%2Fa.example%2Fx%3Fp%3D1"


@pytest.mark.parametrize(
    "url",
    [
        "https://a.example/x?a=1&b=2#part",
        "https://a.example/été?q=c++",
        "https://a.example/%C3%A9t%C3%A9?q=50%25",
    ],
)
def test_page_link_keeps_the_url_intact(url: str) -> None:
    link = urlsplit(page_link(PAGE, url))

    assert link.fragment == ""
    assert parse_qs(link.query) == {"url": [url]}
