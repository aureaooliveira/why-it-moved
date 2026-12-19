from pathlib import Path

import pytest

from whyitmoved.sources.registry import RegistryError, load_registry

ROOT = Path(__file__).resolve().parents[2]

VALID = """
[[source]]
id = "a"
name = "A"
kind = "official"
format = "rss"
url = "https://example.com/feed.xml"
terms_url = "https://example.com/terms"
poll_minutes = 10
notes = ""
"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "registry.toml"
    path.write_text(text)
    return path


def test_real_registry_loads() -> None:
    entries = load_registry()
    assert entries
    assert all(e.poll_minutes >= 1 for e in entries)


def test_registry_urls_appear_in_sources_doc() -> None:
    doc = (ROOT / "docs" / "sources.md").read_text()
    allowed = doc.split("## Allowed sources", 1)[1].split("## Not allowed", 1)[0]
    for entry in load_registry():
        assert entry.url in allowed, entry.id
        assert entry.terms_url in allowed, entry.id
        assert f"| {entry.id} |" in allowed, entry.id


def test_valid_content_loads(tmp_path: Path) -> None:
    (entry,) = load_registry(_write(tmp_path, VALID))
    assert entry.id == "a"
    assert entry.poll_minutes == 10


@pytest.mark.parametrize(
    "text",
    [
        VALID + VALID,
        VALID.replace('url = "https://example.com/feed.xml"', 'url = "http://example.com/f"'),
        VALID.replace("https://example.com/terms", "http://example.com/terms"),
        VALID.replace('"official"', '"gossip"'),
        VALID.replace('"rss"', '"html"'),
        VALID.replace("poll_minutes = 10", "poll_minutes = 0"),
        VALID.replace("poll_minutes = 10", "poll_minutes = -5"),
        VALID.replace("poll_minutes = 10", 'poll_minutes = "10"'),
        VALID.replace('id = "a"\n', ""),
        "[[source",
    ],
)
def test_invalid_content_is_rejected(tmp_path: Path, text: str) -> None:
    with pytest.raises(RegistryError):
        load_registry(_write(tmp_path, text))
