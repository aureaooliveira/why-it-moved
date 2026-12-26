import type { ReactElement } from "react";
import { LiveProvider } from "../api/LiveProvider";
import { FakeWebSocket } from "./fakeSocket";

/** Wraps a component in the shared live connection backed by FakeWebSocket. */
export function withLive(ui: ReactElement, pairs: string[] = ["BTC-USDT", "ETH-USDT"]) {
  return (
    <LiveProvider pairs={pairs} webSocketImpl={FakeWebSocket}>
      {ui}
    </LiveProvider>
  );
}
