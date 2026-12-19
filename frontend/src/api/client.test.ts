import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, getCandles, getMove, getMoves, getPairs } from "./client";
import candles from "../test/fixtures/candles_synthetic.json";
import moveDetail from "../test/fixtures/move_detail_synthetic.json";
import moves from "../test/fixtures/moves_synthetic.json";
import pairs from "../test/fixtures/pairs_synthetic.json";

const fetchMock = vi.fn();

function ok(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200 });
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  fetchMock.mockReset();
  vi.unstubAllGlobals();
});

describe("api client", () => {
  it("getPairs calls /api/pairs", async () => {
    fetchMock.mockResolvedValue(ok(pairs));
    expect(await getPairs()).toEqual(pairs);
    expect(fetchMock).toHaveBeenCalledWith("/api/pairs");
  });

  it("getCandles calls the candles URL with the range", async () => {
    fetchMock.mockResolvedValue(ok(candles));
    const result = await getCandles("BTC-USDT", {
      start: "2026-01-01T00:00:00Z",
      end: "2026-01-01T00:02:00Z",
    });
    expect(result.candles).toHaveLength(2);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/pairs/BTC-USDT/candles?start=2026-01-01T00%3A00%3A00Z&end=2026-01-01T00%3A02%3A00Z",
    );
  });

  it("getCandles omits the query string without a range", async () => {
    fetchMock.mockResolvedValue(ok(candles));
    await getCandles("BTC-USDT");
    expect(fetchMock).toHaveBeenCalledWith("/api/pairs/BTC-USDT/candles");
  });

  it("getMoves sends only the given parameters", async () => {
    fetchMock.mockResolvedValue(ok(moves));
    const result = await getMoves({ pair: "BTC-USDT", limit: 10 });
    expect(result[0].counts.possible_causes).toBe(1);
    expect(fetchMock).toHaveBeenCalledWith("/api/moves?pair=BTC-USDT&limit=10");
  });

  it("getMoves without parameters calls /api/moves", async () => {
    fetchMock.mockResolvedValue(ok(moves));
    await getMoves({});
    expect(fetchMock).toHaveBeenCalledWith("/api/moves");
  });

  it("getMove calls the detail URL and parses the four groups", async () => {
    fetchMock.mockResolvedValue(ok(moveDetail));
    const result = await getMove("move-1");
    expect(result.possible_causes[0].title).toBe("Synthetic announcement");
    expect(result.later_coverage).toHaveLength(1);
    expect(result.note).toContain("not confirmed causes");
    expect(fetchMock).toHaveBeenCalledWith("/api/moves/move-1");
  });

  it("throws ApiError with the status and detail on non-2xx", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ detail: "unknown move: x" }), { status: 404 }),
    );
    const error = await getMove("x").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(404);
    expect((error as ApiError).message).toBe("unknown move: x");
  });

  it("throws ApiError when the error body is not JSON", async () => {
    fetchMock.mockResolvedValue(new Response("oops", { status: 500, statusText: "Server Error" }));
    await expect(getPairs()).rejects.toMatchObject({ name: "ApiError", status: 500 });
  });
});
