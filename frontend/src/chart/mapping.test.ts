import { describe, expect, it } from "vitest";
import type { Candles, MoveSummary } from "../api/types";
import candles from "../test/fixtures/candles_synthetic.json";
import live from "../test/fixtures/live_messages_synthetic.json";
import moves from "../test/fixtures/moves_synthetic.json";
import {
  DOWN_COLOR,
  OPEN_COLOR,
  UP_COLOR,
  VOLUME_COLOR,
  toChartCandle,
  toChartVolume,
  toMarker,
  toMarkers,
  toSeconds,
} from "./mapping";

const data = candles as Candles;
const moveFixture = (moves as MoveSummary[])[0];
const downOpen = live.move.data as MoveSummary;

describe("candle mapping", () => {
  it("converts time to UTC seconds and decimals to numbers", () => {
    expect(toSeconds("2026-01-01T00:00:00Z")).toBe(1767225600);
    expect(toChartCandle(data.candles[0])).toEqual({
      time: 1767225600,
      open: 100.5,
      high: 101,
      low: 100,
      close: 100.8,
    });
  });

  it("maps volume with a colour for the candle direction", () => {
    const rising = toChartVolume(data.candles[0]);
    expect(rising).toMatchObject({ time: 1767225600, value: 12.5 });
    const falling = toChartVolume({ ...data.candles[0], close: "99" });
    expect(falling.color).not.toBe(rising.color);
  });
});

describe("move markers", () => {
  it("marks a closed price move up with an arrow below the bar", () => {
    expect(toMarker({ ...moveFixture, kind: "price" })).toMatchObject({
      id: "move-1",
      time: 1767225600,
      shape: "arrowUp",
      position: "belowBar",
      color: UP_COLOR,
    });
  });

  it("marks a price move down with an arrow down", () => {
    const marker = toMarker({ ...downOpen, status: "closed" });
    expect(marker).toMatchObject({ shape: "arrowDown", position: "aboveBar", color: DOWN_COLOR });
    expect(marker.time).toBe(1767225720);
  });

  it("uses a distinct marker for volume moves", () => {
    const marker = toMarker({ ...moveFixture, kind: "volume", direction: null });
    expect(marker).toMatchObject({ shape: "square", color: VOLUME_COLOR });
  });

  it("makes open moves visually distinct from closed ones", () => {
    const open = toMarker(downOpen);
    const closed = toMarker({ ...downOpen, status: "closed" });
    expect(open.color).toBe(OPEN_COLOR);
    expect(open.color).not.toBe(closed.color);
    expect(open.text).toContain("open");
  });

  it("sorts markers by time", () => {
    const later = { ...moveFixture, id: "later", start: "2026-01-01T01:00:00Z" };
    const earlier = { ...moveFixture, id: "earlier" };
    expect(toMarkers([later, earlier]).map((m) => m.id)).toEqual(["earlier", "later"]);
  });
});
