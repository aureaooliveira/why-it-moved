import type { Candle, MoveSummary } from "./types";

export type LiveStatus = "connecting" | "open" | "closed";

export interface LiveCandle extends Candle {
  pair: string;
}

export interface HistorySpan {
  pair: string;
  start: string;
  end: string;
}

export interface LiveHandlers {
  onCandle?: (candle: LiveCandle) => void;
  onCandleUpdate?: (candle: LiveCandle) => void;
  onHistory?: (span: HistorySpan) => void;
  onMove?: (move: MoveSummary) => void;
  onLagged?: (dropped: number) => void;
  onStatus?: (status: LiveStatus) => void;
}

export interface WebSocketLike {
  onopen: ((event: unknown) => void) | null;
  onmessage: ((event: { data: unknown }) => void) | null;
  onclose: ((event: unknown) => void) | null;
  onerror: ((event: unknown) => void) | null;
  send(data: string): void;
  close(): void;
}

export type WebSocketFactory = new (url: string) => WebSocketLike;

export const MIN_BACKOFF_MS = 1000;
export const MAX_BACKOFF_MS = 30000;

export function defaultLiveUrl(): string {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return scheme + "://" + window.location.host + "/api/live";
}

/** WebSocket client for /api/live with automatic reconnection and resubscription. */
export class LiveClient {
  private socket: WebSocketLike | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private attempt = 0;
  private stopped = true;

  constructor(
    private readonly pairs: readonly string[],
    private readonly handlers: LiveHandlers = {},
    private readonly WebSocketImpl: WebSocketFactory = WebSocket as unknown as WebSocketFactory,
    private readonly url: string = defaultLiveUrl(),
  ) {}

  start(): void {
    if (!this.stopped) return;
    this.stopped = false;
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
    const socket = this.socket;
    this.socket = null;
    if (socket) {
      socket.onopen = null;
      socket.onmessage = null;
      socket.onclose = null;
      socket.onerror = null;
      socket.close();
    }
    this.handlers.onStatus?.("closed");
  }

  private connect(): void {
    this.handlers.onStatus?.("connecting");
    const socket = new this.WebSocketImpl(this.url);
    this.socket = socket;
    socket.onopen = () => {
      this.attempt = 0;
      socket.send(JSON.stringify({ subscribe: [...this.pairs] }));
      this.handlers.onStatus?.("open");
    };
    socket.onmessage = (event) => this.handleMessage(event.data);
    socket.onclose = () => {
      if (this.socket !== socket) return;
      this.socket = null;
      this.handlers.onStatus?.("closed");
      this.scheduleReconnect();
    };
  }

  private scheduleReconnect(): void {
    if (this.stopped) return;
    const delay = Math.min(MIN_BACKOFF_MS * 2 ** this.attempt, MAX_BACKOFF_MS);
    this.attempt += 1;
    this.timer = setTimeout(() => {
      this.timer = null;
      if (!this.stopped) this.connect();
    }, delay);
  }

  private handleMessage(raw: unknown): void {
    if (typeof raw !== "string") return;
    let message: { type?: string; data?: unknown; dropped?: number };
    try {
      message = JSON.parse(raw) as typeof message;
    } catch {
      return;
    }
    const known = (pair: unknown) => typeof pair === "string" && this.pairs.includes(pair);
    if (message.type === "candle" || message.type === "candle_update") {
      const candle = message.data as LiveCandle;
      if (!known(candle?.pair)) return;
      if (message.type === "candle") this.handlers.onCandle?.(candle);
      else this.handlers.onCandleUpdate?.(candle);
    } else if (message.type === "move") {
      const move = message.data as MoveSummary;
      if (known(move?.pair)) this.handlers.onMove?.(move);
    } else if (message.type === "history") {
      const span = message.data as HistorySpan;
      if (known(span?.pair)) this.handlers.onHistory?.(span);
    } else if (message.type === "lagged") {
      this.handlers.onLagged?.(message.dropped ?? 0);
    }
  }
}
