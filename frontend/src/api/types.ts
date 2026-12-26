// Types mirroring the response models in src/whyitmoved/api/schemas.py.
// Decimals are strings and datetimes are ISO 8601 UTC strings ending in "Z".

export interface Pair {
  symbol: string;
  base: string;
  quote: string;
  exchange: string;
}

export interface Candle {
  minute_start: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: string;
  trade_count: number | null;
}

export interface Candles {
  pair: string;
  start: string;
  end: string;
  candles: Candle[];
}

export interface CandleRange {
  start?: string;
  end?: string;
}

export interface GroupCounts {
  possible_causes: number;
  later_coverage: number;
  unknown_time: number;
  market_context: number;
}

export interface MoveSummary {
  id: string;
  pair: string;
  kind: string;
  status: string;
  start: string;
  end: string;
  direction: string | null;
  price_change_pct: string;
  peak_price_score: string;
  peak_volume_score: string;
  peak_window_minutes: number;
  counts: GroupCounts;
}

export interface MoveQuery {
  pair?: string;
  start?: string;
  end?: string;
  limit?: number;
}

export interface SourceEntry {
  source_id: string;
  title: string;
  url: string;
  feed_id: string;
  kind: string;
  publish_time: string | null;
  precision: string;
  relation: string;
  rank: number;
}

export interface MoveDetail extends Omit<MoveSummary, "counts"> {
  possible_causes: SourceEntry[];
  later_coverage: SourceEntry[];
  unknown_time: SourceEntry[];
  market_context: SourceEntry[];
  note: string;
}
