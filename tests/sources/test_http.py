import httpx
import pytest

from whyitmoved.settings import SourceSettings
from whyitmoved.sources.http import HttpxFeedFetcher, UnregisteredUrlError
from whyitmoved.sources.registry import SourceEntry

ENTRY = SourceEntry("f", "F", "news", "rss", "https://x.example/f.rss", "https://x.example/t", 5)
OTHER = SourceEntry("g", "G", "news", "rss", "https://evil.example/g.rss", "https://x.example/t", 5)


def fetcher(handler) -> HttpxFeedFetcher:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return HttpxFeedFetcher([ENTRY], SourceSettings(), client)


async def test_sends_headers_and_returns_validators() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b"<rss/>", headers={"ETag": '"a"', "Last-Modified": "L"})

    result = await fetcher(handler).fetch(ENTRY, '"old"', "Mon, 01 Jan 2024 00:00:00 GMT")
    req = seen[0]
    assert req.headers["User-Agent"] == SourceSettings().user_agent
    assert req.headers["If-None-Match"] == '"old"'
    assert req.headers["If-Modified-Since"] == "Mon, 01 Jan 2024 00:00:00 GMT"
    assert (result.status, result.body, result.etag, result.last_modified) == (
        200,
        b"<rss/>",
        '"a"',
        "L",
    )


async def test_no_conditional_headers_without_validators() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b"")

    await fetcher(handler).fetch(ENTRY, None, None)
    assert "If-None-Match" not in seen[0].headers
    assert "If-Modified-Since" not in seen[0].headers


async def test_304_has_no_body() -> None:
    result = await fetcher(lambda r: httpx.Response(304)).fetch(ENTRY, '"a"', None)
    assert result.status == 304 and result.body is None


async def test_refuses_unregistered_url() -> None:
    called: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        called.append(request)
        return httpx.Response(200)

    with pytest.raises(UnregisteredUrlError):
        await fetcher(handler).fetch(OTHER, None, None)
    assert not called
