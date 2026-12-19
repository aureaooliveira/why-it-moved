import type { Candle, MoveSummary } from "../api/types";

export interface ChartCandle {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
}

export interface ChartVolume {
  time: number;
  value: number;
  color: string;
}

export interface MoveMarker {
  id: string;
  time: number;
  position: "aboveBar" | "belowBar";
  shape: "arrowUp" | "arrowDown" | "square";
  color: string;
  text: string;
}

export const UP_COLOR = "#16a34a";
export const DOWN_COLOR = "#dc2626";
export const VOLUME_COLOR = "#2563eb";
export const OPEN_COLOR = "#f59e0b";

/** Seconds since the epoch (UTC) for an ISO 8601 timestamp. */
export function toSeconds(iso: string): number {
  return Math.floor(new Date(iso).getTime() / 1000);
}

export function toChartCandle(candle: Candle): ChartCandle {
  return {
    time: toSeconds(candle.minute_start),
    open: Number(candle.open),
    high: Number(candle.high),
    low: Number(candle.low),
    close: Number(candle.close),
  };
}

export function toChartVolume(candle: Candle): ChartVolume {
  const rising = Number(candle.close) >= Number(candle.open);
  return {
    time: toSeconds(candle.minute_start),
    value: Number(candle.volume),
    color: rising ? "#16a34a80" : "#dc262680",
  };
}

/** Marker for a move, placed at the start of the move (rounded down to its minute). */
export function toMarker(move: MoveSummary): MoveMarker {
  const open = move.status === "open";
  const time = Math.floor(toSeconds(move.start) / 60) * 60;
  const suffix = open ? " (open)" : "";
  if (move.kind === "volume") {
    return {
      id: move.id,
      time,
      position: "aboveBar",
      shape: "square",
      color: open ? OPEN_COLOR : VOLUME_COLOR,
      text: "Volume" + suffix,
    };
  }
  const down = move.direction === "down";
  return {
    id: move.id,
    time,
    position: down ? "aboveBar" : "belowBar",
    shape: down ? "arrowDown" : "arrowUp",
    color: open ? OPEN_COLOR : down ? DOWN_COLOR : UP_COLOR,
    text: move.price_change_pct + "%" + suffix,
  };
}

/** Markers sorted by time, as the chart requires. */
export function toMarkers(moves: MoveSummary[]): MoveMarker[] {
  return moves.map(toMarker).sort((a, b) => a.time - b.time);
}
