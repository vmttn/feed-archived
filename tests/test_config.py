from pathlib import Path

import pytest

from feed_archived.config import ConfigError, load_config

PAGE = 'page_url = "https://example.github.io/feeds/"\n'
FEEDS = '[feeds]\nnews = "https://news.example/rss"\n'


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "feeds.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_config(tmp_path: Path) -> None:
    config = load_config(write(tmp_path, f"{PAGE}keep_days = 7\n{FEEDS}"))

    assert config.page_url == "https://example.github.io/feeds/"
    assert config.keep_days == 7
    assert config.feeds == {"news": "https://news.example/rss"}


def test_keep_days_defaults_to_three(tmp_path: Path) -> None:
    assert load_config(write(tmp_path, PAGE + FEEDS)).keep_days == 3


def test_repository_config_is_valid() -> None:
    assert load_config(Path(__file__).parents[1] / "feeds.toml").feeds


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not toml",
        FEEDS,
        PAGE,
        f"{PAGE}[feeds]\n",
        f'page_url = "ftp://x.example/"\n{FEEDS}',
        f'page_url = "https://x.example/?a=1"\n{FEEDS}',
        f"{PAGE}keep_days = -1\n{FEEDS}",
        f"{PAGE}keep_days = true\n{FEEDS}",
        f"{PAGE}keep_day = 3\n{FEEDS}",
        f'{PAGE}[feeds]\n"../news" = "https://news.example/rss"\n',
        f'{PAGE}[feeds]\nNews = "https://news.example/rss"\n',
        f'{PAGE}[feeds]\nnews = "file:///etc/passwd"\n',
        f"{PAGE}[feeds]\nnews = 3\n",
    ],
)
def test_invalid_config_is_rejected(tmp_path: Path, text: str) -> None:
    with pytest.raises(ConfigError):
        load_config(write(tmp_path, text))


def test_missing_config_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        load_config(tmp_path / "feeds.toml")
