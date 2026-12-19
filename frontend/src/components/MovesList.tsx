import { useEffect, useState } from "react";
import { getMoves } from "../api/client";
import { LiveClient, type WebSocketFactory } from "../api/live";
import type { MoveSummary } from "../api/types";
import { directionLabel, formatPct, kindLabel, statusLabel } from "./format";
import TimeLabel from "./TimeLabel";

const LIMIT = 50;

interface Props {
  pair: string;
  selectedId?: string | null;
  onSelect?: (moveId: string) => void;
  webSocketImpl?: WebSocketFactory;
}

function newestFirst(moves: Iterable<MoveSummary>): MoveSummary[] {
  return [...moves].sort((a, b) => Date.parse(b.start) - Date.parse(a.start)).slice(0, LIMIT);
}

export default function MovesList({ pair, selectedId, onSelect, webSocketImpl }: Props) {
  const [moves, setMoves] = useState<MoveSummary[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!pair) return;
    let disposed = false;
    const byId = new Map<string, MoveSummary>();

    getMoves({ pair, limit: LIMIT }).then(
      (initial) => {
        if (disposed) return;
        // Live updates received while loading are newer than the REST snapshot.
        for (const move of initial) if (!byId.has(move.id)) byId.set(move.id, move);
        setMoves(newestFirst(byId.values()));
        setLoaded(true);
      },
      (err: unknown) => {
        if (!disposed) setError(err instanceof Error ? err.message : "Could not load moves");
      },
    );

    const client = new LiveClient(
      pair,
      {
        onMove: (move) => {
          byId.set(move.id, move);
          setMoves(newestFirst(byId.values()));
        },
      },
      webSocketImpl,
    );
    client.start();
    return () => {
      disposed = true;
      client.stop();
    };
  }, [pair, webSocketImpl]);

  return (
    <div className="moves-list">
      <h2>Moves</h2>
      {error && <p role="alert">{error}</p>}
      {loaded && moves.length === 0 && <p>No moves flagged yet.</p>}
      <ul>
        {moves.map((move) => (
          <li key={move.id}>
            <button
              type="button"
              aria-pressed={move.id === selectedId}
              className={move.id === selectedId ? "move-row selected" : "move-row"}
              onClick={() => onSelect?.(move.id)}
            >
              <TimeLabel iso={move.start} />
              <span className="move-kind">{kindLabel(move.kind)}</span>
              <span className="move-direction">{directionLabel(move.direction)}</span>
              <span className="move-change">{formatPct(move.price_change_pct)}</span>
              <span className="move-status">{statusLabel(move.status)}</span>
              <span className="move-count">Possible causes: {move.counts.possible_causes}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
