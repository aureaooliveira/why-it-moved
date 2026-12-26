import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { Candles, MoveSummary } from "../api/types";
import candles from "../test/fixtures/candles_synthetic.json";
import live from "../test/fixtures/live_messages_synthetic.json";
import moves from "../test/fixtures/moves_synthetic.json";
import { FakeWebSocket } from "../test/fakeSocket";
import { withLive } from "../test/withLive";
import PriceChart from "./PriceChart";

const mocks = vi.hoisted(() => {
  const series = () => ({
    setData: vi.fn(),
    update: vi.fn(),
    priceScale: vi.fn(() => ({ applyOptions: vi.fn() })),
  });
  return {
    candleSeries: series(),
    volumeSeries: series(),
    setMarkers: vi.fn(),
    remove: vi.fn(),
    clickHandler: { current: null as null | ((param: unknown) => void) },
  };
});

vi.mock("lightweight-charts", () => ({
  CandlestickSeries: "candlestick",
  HistogramSeries: "histogram",
  createChart: vi.fn(() => ({
    addSeries: vi.fn((kind: string) =>
      kind === "candlestick" ? mocks.candleSeries : mocks.volumeSeries,
    ),
    subscribeClick: vi.fn((handler: (param: unknown) => void) => {
      mocks.clickHandler.current = handler;
    }),
    remove: mocks.remove,
  })),
  createSeriesMarkers: vi.fn(() => ({ setMarkers: mocks.setMarkers })),
}));

vi.mock("../api/client");

const latest = () => FakeWebSocket.latest();

function lastMarkers() {
  return mocks.setMarkers.mock.calls.at(-1)?.[0] as { id: string }[];
}

beforeEach(() => {
  vi.clearAllMocks();
  FakeWebSocket.instances = [];
  vi.mocked(client.getCandles).mockResolvedValue(candles as Candles);
  vi.mocked(client.getMoves).mockResolvedValue(moves as MoveSummary[]);
});

async function renderChart(onSelectMove = vi.fn(), pair = "BTC-USDT") {
  const view = render(withLive(<PriceChart pair={pair} onSelectMove={onSelectMove} />));
  await waitFor(() => expect(mocks.setMarkers).toHaveBeenCalled());
  return view;
}

describe("PriceChart", () => {
  it("sets the mapped history and markers", async () => {
    await renderChart();
    expect(client.getCandles).toHaveBeenCalledWith("BTC-USDT", expect.any(Object));
    expect(client.getMoves).toHaveBeenCalledWith(expect.objectContaining({ pair: "BTC-USDT" }));
    expect(mocks.candleSeries.setData).toHaveBeenCalledWith([
      { time: 1767225600, open: 100.5, high: 101, low: 100, close: 100.8 },
      { time: 1767225660, open: 100.8, high: 102, low: 100.7, close: 101.9 },
    ]);
    expect(mocks.volumeSeries.setData.mock.calls[0][0]).toHaveLength(2);
    expect(lastMarkers().map((m) => m.id)).toEqual(["move-1"]);
  });

  it("updates the chart with live candles", async () => {
    await renderChart();
    const socket = latest();
    act(() => {
      socket.onopen?.({});
      socket.onmessage?.({ data: JSON.stringify(live.candle) });
    });
    expect(mocks.candleSeries.update).toHaveBeenCalledWith({
      time: 1767225720,
      open: 101.9,
      high: 103,
      low: 101.5,
      close: 102.5,
    });
    expect(mocks.volumeSeries.update).toHaveBeenCalledWith(
      expect.objectContaining({ value: 8.25 }),
    );
  });

  it("adds and updates markers from live moves and reports clicks", async () => {
    const onSelectMove = vi.fn();
    await renderChart(onSelectMove);
    const socket = latest();
    act(() => socket.onmessage?.({ data: JSON.stringify(live.move) }));
    expect(lastMarkers().map((m) => m.id)).toEqual(["move-1", "move-2"]);
    act(() => socket.onmessage?.({ data: JSON.stringify(live.move_closed) }));
    const markers = lastMarkers() as { id: string; text: string }[];
    expect(markers).toHaveLength(2);
    expect(markers[1].text).not.toContain("open");

    mocks.clickHandler.current?.({ hoveredObjectId: "move-2" });
    expect(onSelectMove).toHaveBeenCalledWith("move-2");
    mocks.clickHandler.current?.({});
    expect(onSelectMove).toHaveBeenCalledTimes(1);
  });

  it("updates the current candle with each candle_update and replaces it on close", async () => {
    await renderChart();
    const socket = latest();
    act(() => socket.emit(live.candle_update));
    expect(mocks.candleSeries.update).toHaveBeenLastCalledWith({
      time: 1767225780,
      open: 102.5,
      high: 102.8,
      low: 102.1,
      close: 102.2,
    });
    expect(mocks.volumeSeries.update).toHaveBeenLastCalledWith(
      expect.objectContaining({ value: 1.5 }),
    );
    act(() =>
      socket.emit({
        ...live.candle_update,
        data: { ...live.candle_update.data, close: "102.9", volume: "2.5" },
      }),
    );
    expect(mocks.candleSeries.update).toHaveBeenCalledTimes(2);
    expect(mocks.candleSeries.update).toHaveBeenLastCalledWith(
      expect.objectContaining({ close: 102.9 }),
    );
  });

  it("ignores updates older than the last closed candle and other pairs", async () => {
    await renderChart();
    const socket = latest();
    act(() => socket.emit(live.candle));
    expect(mocks.candleSeries.update).toHaveBeenCalledTimes(1);
    act(() => socket.emit(live.candle_update_late));
    act(() =>
      socket.emit({
        ...live.candle_update,
        data: { ...live.candle_update.data, minute_start: live.candle.data.minute_start },
      }),
    );
    act(() => socket.emit(live.candle_update_eth));
    expect(mocks.candleSeries.update).toHaveBeenCalledTimes(1);
  });

  it("reloads candles and markers on a history message for its pair only", async () => {
    await renderChart();
    expect(client.getCandles).toHaveBeenCalledTimes(1);
    act(() => latest().emit({ ...live.history, data: { ...live.history.data, pair: "ETH-USDT" } }));
    expect(client.getCandles).toHaveBeenCalledTimes(1);
    act(() => latest().emit(live.history));
    await waitFor(() => expect(client.getCandles).toHaveBeenCalledTimes(2));
    expect(client.getMoves).toHaveBeenCalledTimes(2);
    expect(mocks.candleSeries.setData).toHaveBeenCalledTimes(2);
  });

  it("reloads data when the pair changes, over the same connection", async () => {
    const { rerender } = await renderChart();
    act(() => latest().onopen?.({}));
    expect(latest().sent).toEqual([JSON.stringify({ subscribe: ["BTC-USDT", "ETH-USDT"] })]);
    rerender(withLive(<PriceChart pair="ETH-USDT" />));
    await waitFor(() =>
      expect(client.getCandles).toHaveBeenCalledWith("ETH-USDT", expect.any(Object)),
    );
    expect(client.getMoves).toHaveBeenLastCalledWith(expect.objectContaining({ pair: "ETH-USDT" }));
    expect(FakeWebSocket.instances).toHaveLength(1);
    expect(mocks.remove).toHaveBeenCalledTimes(1);
  });

  it("shows the connection status and reloads candles after a reconnect", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      await renderChart();
      expect(screen.getByRole("status")).toHaveTextContent("Connecting...");
      act(() => latest().onopen?.({}));
      expect(screen.getByRole("status")).toHaveTextContent("Live");
      expect(client.getCandles).toHaveBeenCalledTimes(1);
      act(() => latest().onclose?.({}));
      expect(screen.getByRole("status")).toHaveTextContent("Reconnecting...");
      act(() => vi.advanceTimersByTime(1000));
      act(() => latest().onopen?.({}));
      expect(screen.getByRole("status")).toHaveTextContent("Live");
      await waitFor(() => expect(client.getCandles).toHaveBeenCalledTimes(2));
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows an error when loading fails", async () => {
    vi.mocked(client.getCandles).mockRejectedValue(new Error("boom"));
    render(withLive(<PriceChart pair="BTC-USDT" />));
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
  });
});
