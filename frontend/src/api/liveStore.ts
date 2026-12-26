import {
  LiveClient,
  type HistorySpan,
  type LiveCandle,
  type LiveStatus,
  type WebSocketFactory,
} from "./live";
import type { MoveSummary } from "./types";

export type PriceDirection = "up" | "down";

export interface LivePrice {
  price: string;
  /** Start of the minute the price belongs to (ISO 8601). */
  time: string;
  /** Direction of the last change, or null before any change. */
  direction: PriceDirection | null;
}

type Listener<T> = (value: T) => void;

/** Holds the one shared connection for all pairs and fans messages out to listeners. */
export class LiveStore {
  private client: LiveClient | null = null;
  private status: LiveStatus = "connecting";
  private hasOpened = false;
  private readonly prices = new Map<string, LivePrice>();
  private readonly listeners = new Map<string, Set<Listener<never>>>();

  constructor(
    private readonly webSocketImpl?: WebSocketFactory,
    private readonly url?: string,
  ) {}

  /** Opens the connection for these pairs, replacing any previous one. */
  connect(pairs: readonly string[]): void {
    this.disconnect();
    if (pairs.length === 0) return;
    this.hasOpened = false;
    this.client = new LiveClient(
      pairs,
      {
        onStatus: (next) => this.setStatus(next),
        onCandle: (candle) => {
          this.applyPrice(candle);
          this.emit("candle:" + candle.pair, candle);
        },
        onCandleUpdate: (candle) => {
          this.applyPrice(candle);
          this.emit("update:" + candle.pair, candle);
        },
        onMove: (move) => this.emit("move:" + move.pair, move),
        onHistory: (span) => this.emit("history:" + span.pair, span),
      },
      this.webSocketImpl,
      this.url,
    );
    this.client.start();
  }

  disconnect(): void {
    const client = this.client;
    this.client = null;
    client?.stop();
  }

  getStatus = (): LiveStatus => this.status;

  getPrice(pair: string): LivePrice | null {
    return this.prices.get(pair) ?? null;
  }

  onStatus(fn: Listener<LiveStatus>): () => void {
    return this.add("status", fn);
  }
  onReconnect(fn: Listener<void>): () => void {
    return this.add("reconnect", fn);
  }
  onPrice(pair: string, fn: Listener<LivePrice>): () => void {
    return this.add("price:" + pair, fn);
  }
  onCandle(pair: string, fn: Listener<LiveCandle>): () => void {
    return this.add("candle:" + pair, fn);
  }
  onCandleUpdate(pair: string, fn: Listener<LiveCandle>): () => void {
    return this.add("update:" + pair, fn);
  }
  onMove(pair: string, fn: Listener<MoveSummary>): () => void {
    return this.add("move:" + pair, fn);
  }
  onHistory(pair: string, fn: Listener<HistorySpan>): () => void {
    return this.add("history:" + pair, fn);
  }

  private setStatus(next: LiveStatus): void {
    this.status = next;
    this.emit("status", next);
    if (next === "open") {
      // After a reconnect, listeners reload their data to fill the gap.
      if (this.hasOpened) this.emit("reconnect", undefined);
      this.hasOpened = true;
    }
  }

  private applyPrice(candle: LiveCandle): void {
    const previous = this.prices.get(candle.pair);
    if (previous && Date.parse(candle.minute_start) < Date.parse(previous.time)) return;
    let direction = previous?.direction ?? null;
    if (previous) {
      const change = Number(candle.close) - Number(previous.price);
      if (change > 0) direction = "up";
      else if (change < 0) direction = "down";
    }
    const next: LivePrice = { price: candle.close, time: candle.minute_start, direction };
    this.prices.set(candle.pair, next);
    this.emit("price:" + candle.pair, next);
  }

  private add<T>(key: string, fn: Listener<T>): () => void {
    let set = this.listeners.get(key);
    if (!set) this.listeners.set(key, (set = new Set()));
    set.add(fn as Listener<never>);
    return () => {
      set.delete(fn as Listener<never>);
    };
  }

  private emit<T>(key: string, value: T): void {
    for (const fn of [...(this.listeners.get(key) ?? [])]) (fn as Listener<T>)(value);
  }
}
