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
import { LiveClient, type LiveStatus, type WebSocketFactory } from "../api/live";
import type { MoveSummary } from "../api/types";
import { toChartCandle, toChartVolume, toMarkers } from "../chart/mapping";

const DAY_MS = 24 * 60 * 60 * 1000;

interface Props {
  pair: string;
  onSelectMove?: (moveId: string) => void;
  webSocketImpl?: WebSocketFactory;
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

export default function PriceChart({ pair, onSelectMove, webSocketImpl }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<LiveStatus>("connecting");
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
    let hasOpened = false;
    const moves = new Map<string, MoveSummary>();

    setError(null);
    setStatus("connecting");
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
      const result = await getCandles(pair, lastDay());
      if (disposed) return;
      const bars = result.candles.map(toChartCandle);
      candles.setData(bars as CandlestickData<Time>[]);
      volume.setData(result.candles.map(toChartVolume) as HistogramData<Time>[]);
      lastTime = bars.length ? bars[bars.length - 1].time : 0;
      loaded = true;
    };

    Promise.all([loadCandles(), getMoves({ pair, ...lastDay() })]).then(
      ([, loadedMoves]) => {
        if (disposed) return;
        for (const move of loadedMoves) moves.set(move.id, move);
        showMarkers();
      },
      (err: unknown) => {
        if (!disposed) setError(err instanceof Error ? err.message : "Could not load the chart");
      },
    );

    chart.subscribeClick((param) => {
      const id = param.hoveredObjectId;
      if (typeof id === "string" && moves.has(id)) onSelectRef.current?.(id);
    });

    const client = new LiveClient(
      pair,
      {
        onStatus: (next) => {
          if (disposed) return;
          setStatus(next);
          if (next === "open") {
            // After a reconnect, reload candles through REST to fill the gap.
            if (hasOpened) loadCandles().catch(() => undefined);
            hasOpened = true;
          }
        },
        onCandle: (candle) => {
          if (!loaded) return;
          const bar = toChartCandle(candle);
          if (bar.time < lastTime) return;
          lastTime = bar.time;
          candles.update(bar as CandlestickData<Time>);
          volume.update(toChartVolume(candle) as HistogramData<Time>);
        },
        onMove: (move) => {
          moves.set(move.id, move);
          showMarkers();
        },
      },
      webSocketImpl,
    );
    client.start();

    return () => {
      disposed = true;
      client.stop();
      chart.remove();
    };
  }, [pair, webSocketImpl]);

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
