import {
  CandlestickSeries,
  createChart,
  createSeriesMarkers,
  HistogramSeries,
  type CandlestickData,
  type HistogramData,
  type SeriesMarker,
  type Time,
} from "lightweight-charts";
import { useEffect, useRef, useState } from "react";
import { getCandles, getMoves } from "../api/client";
import { useLiveStatus, useLiveStore } from "../api/LiveProvider";
import type { LiveStatus } from "../api/live";
import type { MoveSummary } from "../api/types";
import { toChartCandle, toChartVolume, toMarkers } from "../chart/mapping";

const DAY_MS = 24 * 60 * 60 * 1000;

interface Props {
  pair: string;
  onSelectMove?: (moveId: string) => void;
}

const STATUS_LABEL: Record<LiveStatus, string> = {
  connecting: "Connecting...",
  open: "Live",
  closed: "Reconnecting...",
};

function lastDay(): { start: string; end: string } {
  const end = new Date();
  return { start: new Date(end.getTime() - DAY_MS).toISOString(), end: end.toISOString() };
}

export default function PriceChart({ pair, onSelectMove }: Props) {
  const store = useLiveStore();
  const container = useRef<HTMLDivElement>(null);
  const status = useLiveStatus();
  const [error, setError] = useState<string | null>(null);
  const onSelectRef = useRef(onSelectMove);
  useEffect(() => {
    onSelectRef.current = onSelectMove;
  });

  useEffect(() => {
    const element = container.current;
    if (!element || !pair) return;
    let disposed = false;
    let loaded = false;
    let lastTime = 0;
    let lastClosed = 0;
    let candleRequest = 0;
    let moveRequest = 0;
    const moves = new Map<string, MoveSummary>();

    setError(null);
    const chart = createChart(element, { autoSize: true });
    const candles = chart.addSeries(CandlestickSeries);
    const volume = chart.addSeries(HistogramSeries, {
      priceFormat: { type: "volume" },
      priceScaleId: "",
    });
    volume.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
    const markers = createSeriesMarkers(candles, []);

    const showMarkers = () =>
      markers.setMarkers(toMarkers([...moves.values()]) as SeriesMarker<Time>[]);

    const loadCandles = async () => {
      const request = ++candleRequest;
      const result = await getCandles(pair, lastDay());
      if (disposed || request !== candleRequest) return;
      const bars = result.candles.map(toChartCandle);
      candles.setData(bars as CandlestickData<Time>[]);
      volume.setData(result.candles.map(toChartVolume) as HistogramData<Time>[]);
      lastTime = bars.length ? bars[bars.length - 1].time : 0;
      lastClosed = 0;
      loaded = true;
    };

    const loadMoves = async () => {
      const request = ++moveRequest;
      const loadedMoves = await getMoves({ pair, ...lastDay() });
      if (disposed || request !== moveRequest) return;
      moves.clear();
      for (const move of loadedMoves) moves.set(move.id, move);
      showMarkers();
    };

    const fail = (err: unknown) => {
      if (!disposed) setError(err instanceof Error ? err.message : "Could not load the chart");
    };
    Promise.all([loadCandles(), loadMoves()]).then(undefined, fail);

    chart.subscribeClick((param) => {
      const id = param.hoveredObjectId;
      if (typeof id === "string" && moves.has(id)) onSelectRef.current?.(id);
    });

    const offs = [
      // After a reconnect, reload candles and markers through REST to fill the gap.
      store.onReconnect(() => {
        loadCandles().catch(() => undefined);
        loadMoves().catch(() => undefined);
      }),
      // History was repaired for this pair: reload what is visible.
      store.onHistory(pair, () => {
        Promise.all([loadCandles(), loadMoves()]).then(undefined, fail);
      }),
      store.onCandleUpdate(pair, (candle) => {
        if (!loaded) return;
        const bar = toChartCandle(candle);
        // Ignore updates older than the last closed candle.
        if (bar.time < lastTime || bar.time <= lastClosed) return;
        lastTime = bar.time;
        candles.update(bar as CandlestickData<Time>);
        volume.update(toChartVolume(candle) as HistogramData<Time>);
      }),
      store.onCandle(pair, (candle) => {
        if (!loaded) return;
        const bar = toChartCandle(candle);
        if (bar.time < lastTime) return;
        lastTime = bar.time;
        lastClosed = bar.time;
        candles.update(bar as CandlestickData<Time>);
        volume.update(toChartVolume(candle) as HistogramData<Time>);
      }),
      store.onMove(pair, (move) => {
        moves.set(move.id, move);
        showMarkers();
      }),
    ];

    return () => {
      disposed = true;
      offs.forEach((off) => off());
      chart.remove();
    };
  }, [pair, store]);

  return (
    <div className="price-chart">
      <div className="chart-status" role="status" data-status={status}>
        {STATUS_LABEL[status]}
      </div>
      {error && <p role="alert">{error}</p>}
      <div ref={container} className="chart-canvas" data-testid="chart-canvas" />
    </div>
  );
}
