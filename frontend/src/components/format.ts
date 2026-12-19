import type { MoveSummary } from "../api/types";

export function formatLocal(iso: string): string {
  return new Date(iso).toLocaleString();
}

export function formatUtc(iso: string): string {
  return (
    new Date(iso)
      .toISOString()
      .replace("T", " ")
      .replace(/\.\d+Z$/, "") + " UTC"
  );
}

export function formatPct(value: string): string {
  const n = Number(value);
  if (Number.isNaN(n)) return value + "%";
  return (n > 0 ? "+" : "") + n.toFixed(2) + "%";
}

const KIND_LABEL: Record<string, string> = {
  price: "Price",
  volume: "Volume",
  price_volume: "Price + volume",
};

export function kindLabel(kind: string): string {
  return KIND_LABEL[kind] ?? kind;
}

export function directionLabel(direction: MoveSummary["direction"]): string {
  if (direction === "up") return "Up";
  if (direction === "down") return "Down";
  return "n/a";
}

export function statusLabel(status: string): string {
  return status === "open" ? "Open" : "Closed";
}
