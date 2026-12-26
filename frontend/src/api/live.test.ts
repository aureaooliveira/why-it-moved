import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import live from "../test/fixtures/live_messages_synthetic.json";
import { LiveClient, type LiveStatus, type WebSocketLike } from "./live";

class FakeWebSocket implements WebSocketLike {
  static instances: FakeWebSocket[] = [];
  onopen: ((event: unknown) => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: unknown) => void) | null = null;
  onerror: ((event: unknown) => void) | null = null;
  sent: string[] = [];
  closed = false;

  constructor(readonly url: string) {
    FakeWebSocket.instances.push(this);
  }
  send(data: string) {
    this.sent.push(data);
  }
  close() {
    this.closed = true;
  }
  open() {
    this.onopen?.({});
  }
  receive(message: unknown) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }
  drop() {
    this.onclose?.({});
  }
}

beforeEach(() => {
  vi.useFakeTimers();
  FakeWebSocket.instances = [];
});

afterEach(() => {
  vi.useRealTimers();
});

function make() {
  const statuses: LiveStatus[] = [];
  const handlers = {
    onStatus: (s: LiveStatus) => statuses.push(s),
    onCandle: vi.fn(),
    onMove: vi.fn(),
    onLagged: vi.fn(),
    onCandleUpdate: vi.fn(),
    onHistory: vi.fn(),
  };
  const client = new LiveClient(["BTC-USDT"], handlers, FakeWebSocket, "ws://test/api/live");
  return { client, handlers, statuses };
}

describe("LiveClient", () => {
  it("subscribes to the pair once open and reports status", () => {
    const { client, statuses } = make();
    client.start();
    expect(statuses).toEqual(["connecting"]);
    const socket = FakeWebSocket.instances[0];
    expect(socket.url).toBe("ws://test/api/live");
    socket.open();
    expect(socket.sent).toEqual([JSON.stringify({ subscribe: ["BTC-USDT"] })]);
    expect(statuses).toEqual(["connecting", "open"]);
  });

  it("dispatches typed messages and ignores other pairs", () => {
    const { client, handlers } = make();
    client.start();
    const socket = FakeWebSocket.instances[0];
    socket.open();
    socket.receive(live.candle);
    socket.receive(live.move);
    socket.receive(live.lagged);
    socket.receive({ type: "ping" });
    socket.receive({ type: "candle", data: { ...live.candle.data, pair: "ETH-USDT" } });
    expect(handlers.onCandle).toHaveBeenCalledTimes(1);
    expect(handlers.onCandle.mock.calls[0][0]).toMatchObject({ close: "102.5" });
    expect(handlers.onMove).toHaveBeenCalledWith(live.move.data);
    expect(handlers.onLagged).toHaveBeenCalledWith(3);
  });

  it("dispatches candle_update and history messages", () => {
    const { client, handlers } = make();
    client.start();
    const socket = FakeWebSocket.instances[0];
    socket.open();
    socket.receive(live.candle_update);
    socket.receive(live.history);
    socket.receive(live.candle_update_eth);
    socket.receive({ ...live.history, data: { ...live.history.data, pair: "ETH-USDT" } });
    expect(handlers.onCandleUpdate).toHaveBeenCalledTimes(1);
    expect(handlers.onCandleUpdate.mock.calls[0][0]).toMatchObject({ close: "102.2" });
    expect(handlers.onCandle).not.toHaveBeenCalled();
    expect(handlers.onHistory).toHaveBeenCalledTimes(1);
    expect(handlers.onHistory).toHaveBeenCalledWith(live.history.data);
  });

  it("subscribes to several pairs on one socket and dispatches each of them", () => {
    const onCandleUpdate = vi.fn();
    const client = new LiveClient(
      ["BTC-USDT", "ETH-USDT"],
      { onCandleUpdate },
      FakeWebSocket,
      "ws://test/api/live",
    );
    client.start();
    const socket = FakeWebSocket.instances[0];
    socket.open();
    expect(socket.sent).toEqual([JSON.stringify({ subscribe: ["BTC-USDT", "ETH-USDT"] })]);
    socket.receive(live.candle_update);
    socket.receive(live.candle_update_eth);
    socket.receive({
      ...live.candle_update,
      data: { ...live.candle_update.data, pair: "SOL-USDT" },
    });
    expect(onCandleUpdate.mock.calls.map((call) => call[0].pair)).toEqual(["BTC-USDT", "ETH-USDT"]);
    expect(FakeWebSocket.instances).toHaveLength(1);
  });

  it("reconnects with exponential backoff capped at 30 s and resubscribes", () => {
    const { client, statuses } = make();
    client.start();
    const delays = [1000, 2000, 4000, 8000, 16000, 30000, 30000];
    delays.forEach((delay, index) => {
      FakeWebSocket.instances[index].drop();
      vi.advanceTimersByTime(delay - 1);
      expect(FakeWebSocket.instances).toHaveLength(index + 1);
      vi.advanceTimersByTime(1);
      expect(FakeWebSocket.instances).toHaveLength(index + 2);
    });
    const last = FakeWebSocket.instances[delays.length];
    last.open();
    expect(last.sent).toEqual([JSON.stringify({ subscribe: ["BTC-USDT"] })]);
    expect(statuses).toContain("closed");
    // a successful open resets the backoff
    last.drop();
    vi.advanceTimersByTime(1000);
    expect(FakeWebSocket.instances).toHaveLength(delays.length + 2);
  });

  it("does not reconnect after stop", () => {
    const { client, statuses } = make();
    client.start();
    const socket = FakeWebSocket.instances[0];
    client.stop();
    expect(socket.closed).toBe(true);
    expect(statuses.at(-1)).toBe("closed");
    vi.advanceTimersByTime(60000);
    expect(FakeWebSocket.instances).toHaveLength(1);
  });
});
