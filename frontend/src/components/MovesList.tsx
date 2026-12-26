import { useCallback, useEffect, useRef, useState } from "react";
import { getMoves } from "../api/client";
import { useLiveHistory, useLiveMoves, useLiveReconnect } from "../api/LiveProvider";
import type { MoveSummary } from "../api/types";
import { directionLabel, formatPct, kindLabel, statusLabel } from "./format";
import TimeLabel from "./TimeLabel";

const LIMIT = 50;

interface Props {
  pair: string;
  selectedId?: string | null;
  onSelect?: (moveId: string) => void;
}

function newestFirst(moves: Iterable<MoveSummary>): MoveSummary[] {
  return [...moves].sort((a, b) => Date.parse(b.start) - Date.parse(a.start)).slice(0, LIMIT);
}

export default function MovesList({ pair, selectedId, onSelect }: Props) {
  const [moves, setMoves] = useState<MoveSummary[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const byId = useRef(new Map<string, MoveSummary>());
  // Live moves received while a reload is in flight are newer than its snapshot.
  const sinceLoad = useRef(new Map<string, MoveSummary>());
  const request = useRef(0);

  const load = useCallback(() => {
    const current = ++request.current;
    sinceLoad.current = new Map();
    getMoves({ pair, limit: LIMIT }).then(
      (snapshot) => {
        if (current !== request.current) return;
        byId.current = new Map(snapshot.map((move) => [move.id, move]));
        for (const [id, move] of sinceLoad.current) byId.current.set(id, move);
        setMoves(newestFirst(byId.current.values()));
        setLoaded(true);
        setError(null);
      },
      (err: unknown) => {
        if (current === request.current) {
          setError(err instanceof Error ? err.message : "Could not load moves");
        }
      },
    );
  }, [pair]);

  useEffect(() => {
    if (!pair) return;
    byId.current = new Map();
    load();
    return () => {
      request.current += 1;
    };
  }, [pair, load]);

  useLiveMoves(pair, (move) => {
    byId.current.set(move.id, move);
    sinceLoad.current.set(move.id, move);
    setMoves(newestFirst(byId.current.values()));
  });
  useLiveHistory(pair, load);
  useLiveReconnect(load);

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
