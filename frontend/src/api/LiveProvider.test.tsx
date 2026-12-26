import { act, render, screen } from "@testing-library/react";
import { Fragment, StrictMode, useEffect, type ComponentType, type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import live from "../test/fixtures/live_messages_synthetic.json";
import { FakeWebSocket } from "../test/fakeSocket";
import { LiveProvider, useLiveCandles, useLivePrice, useLiveStatus } from "./LiveProvider";

const PAIRS = ["BTC-USDT", "ETH-USDT"];
const renders: Record<string, number> = {};

function Price({ pair }: { pair: string }) {
  const price = useLivePrice(pair);
  useEffect(() => {
    renders[pair] = (renders[pair] ?? 0) + 1;
  });
  return (
    <p data-testid={pair}>{price ? `${price.price}|${price.time}|${price.direction}` : "none"}</p>
  );
}

function Status() {
  return <p data-testid="status">{useLiveStatus()}</p>;
}

function Updates({ onUpdate }: { onUpdate: (close: string) => void }) {
  useLiveCandles("BTC-USDT", { onUpdate: (candle) => onUpdate(candle.close) });
  return null;
}

function setup(extra?: ReactNode, Wrapper: ComponentType<{ children: ReactNode }> = Fragment) {
  return render(
    <Wrapper>
      <LiveProvider pairs={PAIRS} webSocketImpl={FakeWebSocket}>
        <Price pair="BTC-USDT" />
        <Price pair="ETH-USDT" />
        <Price pair="BTC-USDT" />
        <Status />
        {extra}
      </LiveProvider>
    </Wrapper>,
  );
}

const live_ = () => FakeWebSocket.latest();

beforeEach(() => {
  FakeWebSocket.instances = [];
  for (const key of Object.keys(renders)) delete renders[key];
});

describe("LiveProvider", () => {
  it("keeps one open connection whatever the number of components", () => {
    setup(<Updates onUpdate={() => undefined} />, StrictMode);
    const open = FakeWebSocket.instances.filter((socket) => !socket.closed);
    expect(open).toHaveLength(1);
    act(() => open[0].open());
    expect(open[0].sent).toEqual([JSON.stringify({ subscribe: PAIRS })]);
    expect(screen.getByTestId("status")).toHaveTextContent("open");
  });

  it("makes the prices of all pairs available at the same time with direction", () => {
    setup();
    act(() => live_().emit(live.candle_update));
    act(() => live_().emit(live.candle_update_eth));
    expect(screen.getAllByTestId("BTC-USDT")[0]).toHaveTextContent(
      "102.2|2026-01-01T00:03:00Z|null",
    );
    expect(screen.getByTestId("ETH-USDT")).toHaveTextContent("50.5|2026-01-01T00:03:00Z|null");
    act(() =>
      live_().emit({
        ...live.candle_update,
        data: { ...live.candle_update.data, close: "102.9" },
      }),
    );
    expect(screen.getAllByTestId("BTC-USDT")[0]).toHaveTextContent("102.9|");
    expect(screen.getAllByTestId("BTC-USDT")[0]).toHaveTextContent("|up");
    act(() =>
      live_().emit({
        ...live.candle_update,
        data: { ...live.candle_update.data, close: "102.0" },
      }),
    );
    expect(screen.getAllByTestId("BTC-USDT")[0]).toHaveTextContent("|down");
    // an unchanged price keeps the last direction
    act(() =>
      live_().emit({
        ...live.candle_update,
        data: { ...live.candle_update.data, close: "102.0" },
      }),
    );
    expect(screen.getAllByTestId("BTC-USDT")[0]).toHaveTextContent("|down");
  });

  it("ignores a price from an older minute", () => {
    setup();
    act(() => live_().emit(live.candle_update));
    act(() => live_().emit(live.candle_update_late));
    expect(screen.getAllByTestId("BTC-USDT")[0]).toHaveTextContent("102.2|");
  });

  it("re-renders a component only when its own pair changes", () => {
    setup();
    const before = renders["ETH-USDT"];
    act(() => live_().emit(live.candle_update));
    act(() => live_().emit(live.candle_update));
    expect(renders["ETH-USDT"]).toBe(before);
    act(() => live_().emit(live.candle_update_eth));
    expect(renders["ETH-USDT"]).toBe(before + 1);
  });

  it("delivers candle updates to listeners of that pair", () => {
    const onUpdate = vi.fn();
    setup(<Updates onUpdate={onUpdate} />);
    act(() => live_().emit(live.candle_update));
    act(() => live_().emit(live.candle_update_eth));
    expect(onUpdate).toHaveBeenCalledTimes(1);
    expect(onUpdate).toHaveBeenCalledWith("102.2");
  });

  it("reconnects with backoff over a single new socket and closes on unmount", () => {
    vi.useFakeTimers();
    try {
      const { unmount } = render(
        <LiveProvider pairs={PAIRS} webSocketImpl={FakeWebSocket}>
          <Status />
        </LiveProvider>,
      );
      expect(FakeWebSocket.instances).toHaveLength(1);
      act(() => live_().open());
      act(() => live_().drop());
      expect(screen.getByTestId("status")).toHaveTextContent("closed");
      act(() => vi.advanceTimersByTime(1000));
      expect(FakeWebSocket.instances).toHaveLength(2);
      act(() => live_().open());
      expect(live_().sent).toEqual([JSON.stringify({ subscribe: PAIRS })]);
      unmount();
      expect(live_().closed).toBe(true);
      vi.advanceTimersByTime(60000);
      expect(FakeWebSocket.instances).toHaveLength(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not connect while there are no pairs", () => {
    render(
      <LiveProvider pairs={[]} webSocketImpl={FakeWebSocket}>
        <Status />
      </LiveProvider>,
    );
    expect(FakeWebSocket.instances).toHaveLength(0);
  });
});
