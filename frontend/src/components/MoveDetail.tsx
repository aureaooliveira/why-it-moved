import { useEffect, useRef, useState } from "react";
import { getMove } from "../api/client";
import { LiveClient, type WebSocketFactory } from "../api/live";
import type { MoveDetail as MoveDetailData, SourceEntry } from "../api/types";
import { directionLabel, formatPct, kindLabel, statusLabel } from "./format";
import TimeLabel from "./TimeLabel";

interface Props {
  moveId: string;
  pair: string;
  webSocketImpl?: WebSocketFactory;
}

const RELATION_LABEL: Record<string, string> = {
  before: "Before",
  during: "During",
  after: "After",
  unknown: "Unknown time",
};

interface SectionProps {
  title: string;
  entries: SourceEntry[];
  empty: string;
  explanation?: string;
  showTime?: boolean;
}

function Entry({ entry, showTime }: { entry: SourceEntry; showTime: boolean }) {
  const relation = RELATION_LABEL[entry.relation];
  return (
    <li className="source-entry">
      {relation && <span className={`badge badge-${entry.relation}`}>{relation}</span>}
      {showTime && entry.publish_time && <TimeLabel iso={entry.publish_time} />}
      <span className="source-feed">{entry.feed_id}</span>
      {entry.kind === "official" && <span className="badge badge-official">Official</span>}
      <a href={entry.url} target="_blank" rel="noopener noreferrer">
        {entry.title}
      </a>
    </li>
  );
}

function Section({ title, entries, empty, explanation, showTime = true }: SectionProps) {
  const ordered = [...entries].sort((a, b) => a.rank - b.rank);
  return (
    <section className="detail-section" aria-label={title}>
      <h3>{title}</h3>
      {explanation && <p className="explanation">{explanation}</p>}
      {ordered.length === 0 ? (
        <p>{empty}</p>
      ) : (
        <ul>
          {ordered.map((entry) => (
            <Entry key={entry.source_id} entry={entry} showTime={showTime} />
          ))}
        </ul>
      )}
    </section>
  );
}

export default function MoveDetail({ moveId, pair, webSocketImpl }: Props) {
  const [detail, setDetail] = useState<MoveDetailData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const requestCounter = useRef(0);

  const status = detail?.id === moveId ? detail.status : null;

  const load = useRef((id: string) => {
    const request = ++requestCounter.current;
    getMove(id).then(
      (loaded) => {
        if (request === requestCounter.current) {
          setDetail(loaded);
          setError(null);
        }
      },
      (err: unknown) => {
        if (request === requestCounter.current) {
          setError(err instanceof Error ? err.message : "Could not load the move");
        }
      },
    );
  });

  useEffect(() => {
    load.current(moveId);
    return () => {
      requestCounter.current += 1;
    };
  }, [moveId]);

  // Only open moves can still change: refresh when a live update for this id arrives.
  useEffect(() => {
    if (status !== "open") return;
    const client = new LiveClient(
      pair,
      {
        onMove: (move) => {
          if (move.id === moveId) load.current(moveId);
        },
      },
      webSocketImpl,
    );
    client.start();
    return () => client.stop();
  }, [moveId, pair, status, webSocketImpl]);

  if (error && !detail) return <p role="alert">{error}</p>;
  if (!detail || detail.id !== moveId) return <p>Loading move…</p>;

  return (
    <article className="move-detail" aria-label="Move detail">
      <header>
        <h2>
          {detail.pair} · {kindLabel(detail.kind)} · {directionLabel(detail.direction)}{" "}
          {formatPct(detail.price_change_pct)}
        </h2>
        <p>
          <TimeLabel iso={detail.start} /> – <TimeLabel iso={detail.end} /> ·{" "}
          {statusLabel(detail.status)}
        </p>
        <p>
          Peak price score {detail.peak_price_score} · peak volume score {detail.peak_volume_score}{" "}
          · window {detail.peak_window_minutes} min
        </p>
      </header>
      {error && <p role="alert">{error}</p>}
      <Section
        title="Possible causes"
        entries={detail.possible_causes}
        empty="No possible causes found in the window."
      />
      <Section
        title="Later coverage"
        entries={detail.later_coverage}
        empty="No later coverage found."
      />
      <Section
        title="Unknown publish time"
        entries={detail.unknown_time}
        empty="No items with an unknown publish time."
        explanation="These items have no reliable publish time, so they are not counted as possible causes."
        showTime={false}
      />
      <Section
        title="Market context"
        entries={detail.market_context}
        empty="No market-wide items found."
        explanation="General market news. Not linked to this asset specifically."
      />
      <p className="note">{detail.note}</p>
    </article>
  );
}
