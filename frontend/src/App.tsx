import { useEffect, useState } from "react";
import { getPairs } from "./api/client";
import { LiveProvider } from "./api/LiveProvider";
import type { Pair } from "./api/types";
import MoveDetail from "./components/MoveDetail";
import MovesList from "./components/MovesList";
import PriceChart from "./components/PriceChart";

export const DISCLAIMER =
  "Possible causes are sources published before or during a move, not confirmed causes. Not investment advice.";

export default function App() {
  const [pairs, setPairs] = useState<Pair[]>([]);
  const [selected, setSelected] = useState("");
  const [selectedMove, setSelectedMove] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getPairs().then(
      (loaded) => {
        if (cancelled) return;
        setPairs(loaded);
        setSelected((current) => current || loaded[0]?.symbol || "");
      },
      (err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load pairs");
      },
    );
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <LiveProvider pairs={pairs.map((pair) => pair.symbol)}>
      <div className="app">
        <header className="app-header">
          <h1>why-it-moved</h1>
          <label>
            Pair{" "}
            <select
              value={selected}
              onChange={(event) => {
                setSelected(event.target.value);
                setSelectedMove(null);
              }}
            >
              {pairs.map((pair) => (
                <option key={pair.symbol} value={pair.symbol}>
                  {pair.symbol}
                </option>
              ))}
            </select>
          </label>
        </header>
        <main className="app-main">
          {error && <p role="alert">{error}</p>}
          <section aria-label="Chart">
            {selected ? (
              <PriceChart pair={selected} onSelectMove={setSelectedMove} />
            ) : (
              <p>Loading pairs…</p>
            )}
          </section>
          <section aria-label="Moves">
            {selected && (
              <MovesList
                key={selected}
                pair={selected}
                selectedId={selectedMove}
                onSelect={setSelectedMove}
              />
            )}
          </section>
          {selected && selectedMove && (
            <MoveDetail key={selectedMove} moveId={selectedMove} pair={selected} />
          )}
        </main>
        <footer className="app-footer">{DISCLAIMER}</footer>
      </div>
    </LiveProvider>
  );
}
