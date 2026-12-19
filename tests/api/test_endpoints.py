from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_pairs(client: TestClient) -> None:
    body = client.get("/api/pairs").json()
    assert body[0] == {"symbol": "BTC-USD", "base": "BTC", "quote": "USD", "exchange": "coinbase"}
    assert len(body) == 5


def test_candles_default_range_in_time_order(client: TestClient) -> None:
    r = client.get("/api/pairs/BTC-USD/candles")
    assert r.status_code == 200
    body = r.json()
    assert body["end"] == "2026-01-01T13:00:00Z"
    assert body["start"] == "2025-12-31T13:00:00Z"
    times = [c["minute_start"] for c in body["candles"]]
    assert times == sorted(times) and len(times) == 3
    assert body["candles"][0] == {
        "minute_start": "2026-01-01T12:00:00Z",
        "open": "50000.10",
        "high": "50010.00",
        "low": "50000.10",
        "close": "50010.00",
        "volume": "0.26500000",
        "trade_count": 2,
    }


def test_candles_explicit_range(client: TestClient) -> None:
    r = client.get(
        "/api/pairs/BTC-USD/candles",
        params={"start": "2026-01-01T12:01:00Z", "end": "2026-01-01T12:02:00Z"},
    )
    assert [c["minute_start"] for c in r.json()["candles"]] == ["2026-01-01T12:01:00Z"]


def test_candles_range_too_long(client: TestClient) -> None:
    r = client.get(
        "/api/pairs/BTC-USD/candles",
        params={"start": "2026-01-01T00:00:00Z", "end": "2026-01-08T00:00:01Z"},
    )
    assert r.status_code == 400


def test_candles_range_of_seven_days_is_allowed(client: TestClient) -> None:
    r = client.get(
        "/api/pairs/BTC-USD/candles",
        params={"start": "2026-01-01T00:00:00Z", "end": "2026-01-08T00:00:00Z"},
    )
    assert r.status_code == 200


def test_candles_end_before_start(client: TestClient) -> None:
    r = client.get(
        "/api/pairs/BTC-USD/candles",
        params={"start": "2026-01-02T00:00:00Z", "end": "2026-01-01T00:00:00Z"},
    )
    assert r.status_code == 400


def test_candles_unknown_pair(client: TestClient) -> None:
    assert client.get("/api/pairs/FOO-USD/candles").status_code == 404


def test_moves_list(client: TestClient) -> None:
    r = client.get("/api/moves")
    assert r.status_code == 200
    (item,) = r.json()
    assert item["id"] == "move-btc-usd-synthetic-1"
    assert item["pair"] == "BTC-USD"
    assert item["start"] == "2026-01-01T12:00:00Z"
    assert item["price_change_pct"] == "2.35"
    assert item["counts"] == {
        "possible_causes": 2,
        "later_coverage": 1,
        "unknown_time": 2,
        "market_context": 1,
    }


def test_moves_filters(client: TestClient) -> None:
    assert len(client.get("/api/moves", params={"pair": "BTC-USD"}).json()) == 1
    assert client.get("/api/moves", params={"pair": "ETH-USD"}).json() == []
    assert client.get("/api/moves", params={"start": "2026-01-01T12:01:00Z"}).json() == []
    assert client.get("/api/moves", params={"pair": "FOO-USD"}).status_code == 404


def test_moves_limit_bounds(client: TestClient) -> None:
    assert client.get("/api/moves", params={"limit": 500}).status_code == 200
    assert client.get("/api/moves", params={"limit": 501}).status_code == 422
    assert client.get("/api/moves", params={"limit": 0}).status_code == 422


def test_move_detail_groups_in_rank_order(client: TestClient) -> None:
    r = client.get("/api/moves/move-btc-usd-synthetic-1")
    assert r.status_code == 200
    body = r.json()
    assert [e["source_id"] for e in body["possible_causes"]] == ["src-during", "src-before"]
    assert [e["rank"] for e in body["possible_causes"]] == [1, 2]
    assert [e["source_id"] for e in body["later_coverage"]] == ["src-after"]
    assert [e["source_id"] for e in body["unknown_time"]] == ["src-day", "src-missing"]
    assert [e["source_id"] for e in body["market_context"]] == ["src-market"]
    assert body["possible_causes"][0] == {
        "source_id": "src-during",
        "title": "Exchange maintenance notice",
        "url": "https://example.com/src-during",
        "feed_id": "synthetic-exchange",
        "kind": "official",
        "publish_time": "2026-01-01T12:02:00Z",
        "precision": "exact",
        "relation": "before",
        "rank": 1,
    }
    missing = body["unknown_time"][1]
    assert missing["publish_time"] is None and missing["precision"] == "missing"
    assert body["note"] == (
        "Possible causes are sources published before or during the move. "
        "They are not confirmed causes. This is not investment advice."
    )


def test_move_detail_unknown(client: TestClient) -> None:
    assert client.get("/api/moves/nope").status_code == 404
