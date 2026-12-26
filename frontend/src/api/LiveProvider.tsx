import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import type { HistorySpan, LiveCandle, LiveStatus, WebSocketFactory } from "./live";
import { LiveStore, type LivePrice } from "./liveStore";
import type { MoveSummary } from "./types";

const LiveContext = createContext<LiveStore | null>(null);

interface ProviderProps {
  /** Every configured pair; the provider subscribes to all of them on one connection. */
  pairs: readonly string[];
  webSocketImpl?: WebSocketFactory;
  url?: string;
  children: ReactNode;
}

export function LiveProvider({ pairs, webSocketImpl, url, children }: ProviderProps) {
  const [store] = useState(() => new LiveStore(webSocketImpl, url));
  const pairsKey = JSON.stringify([...new Set(pairs)].sort());

  useEffect(() => {
    store.connect(JSON.parse(pairsKey) as string[]);
    return () => store.disconnect();
  }, [store, pairsKey]);

  return <LiveContext.Provider value={store}>{children}</LiveContext.Provider>;
}

export function useLiveStore(): LiveStore {
  const store = useContext(LiveContext);
  if (!store) throw new Error("Live hooks need a <LiveProvider>");
  return store;
}

/** Latest price of a pair; re-renders only when that pair changes. */
export function useLivePrice(pair: string): LivePrice | null {
  const store = useLiveStore();
  return useSyncExternalStore(
    (notify) => store.onPrice(pair, notify),
    () => store.getPrice(pair),
  );
}

export function useLiveStatus(): LiveStatus {
  const store = useLiveStore();
  return useSyncExternalStore((notify) => store.onStatus(notify), store.getStatus);
}

function useLatest<T>(value: T) {
  const ref = useRef(value);
  useEffect(() => {
    ref.current = value;
  });
  return ref;
}

/** Calls the handlers for each closed candle and each in-progress update of the pair. */
export function useLiveCandles(
  pair: string,
  handlers: { onCandle?: (c: LiveCandle) => void; onUpdate?: (c: LiveCandle) => void },
): void {
  const store = useLiveStore();
  const latest = useLatest(handlers);
  useEffect(() => {
    const offs = [
      store.onCandle(pair, (c) => latest.current.onCandle?.(c)),
      store.onCandleUpdate(pair, (c) => latest.current.onUpdate?.(c)),
    ];
    return () => offs.forEach((off) => off());
  }, [store, pair, latest]);
}

export function useLiveMoves(pair: string, handler: (move: MoveSummary) => void): void {
  const store = useLiveStore();
  const latest = useLatest(handler);
  useEffect(() => store.onMove(pair, (m) => latest.current(m)), [store, pair, latest]);
}

export function useLiveHistory(pair: string, handler: (span: HistorySpan) => void): void {
  const store = useLiveStore();
  const latest = useLatest(handler);
  useEffect(() => store.onHistory(pair, (s) => latest.current(s)), [store, pair, latest]);
}

/** Calls the handler each time the connection reopens after a drop. */
export function useLiveReconnect(handler: () => void): void {
  const store = useLiveStore();
  const latest = useLatest(handler);
  useEffect(() => store.onReconnect(() => latest.current()), [store, latest]);
}
