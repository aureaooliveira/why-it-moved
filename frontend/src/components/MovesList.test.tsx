import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { MoveSummary } from "../api/types";
import live from "../test/fixtures/live_messages_synthetic.json";
import moves from "../test/fixtures/moves_synthetic.json";
import { FakeWebSocket } from "../test/fakeSocket";
import { withLive } from "../test/withLive";
import MovesList from "./MovesList";

vi.mock("../api/client");

beforeEach(() => {
  FakeWebSocket.instances = [];
  vi.mocked(client.getMoves).mockResolvedValue(moves as MoveSummary[]);
});

describe("MovesList", () => {
  it("renders the moves with their fields", async () => {
    render(withLive(<MovesList pair="BTC-USDT" />));
    const row = await screen.findByRole("button");
    expect(within(row).getByText("Price + volume")).toBeInTheDocument();
    expect(within(row).getByText("Up")).toBeInTheDocument();
    expect(within(row).getByText("+2.50%")).toBeInTheDocument();
    expect(within(row).getByText("Closed")).toBeInTheDocument();
    expect(within(row).getByText("Possible causes: 1")).toBeInTheDocument();
    expect(row.querySelector("time")).toHaveAttribute("title", "2026-01-01 00:00:00 UTC");
    expect(client.getMoves).toHaveBeenCalledWith({ pair: "BTC-USDT", limit: 50 });
  });

  it("adds live moves newest first and updates existing ones", async () => {
    render(withLive(<MovesList pair="BTC-USDT" />));
    await screen.findByRole("button");
    act(() => FakeWebSocket.latest().emit(live.move));
    let rows = screen.getAllByRole("button");
    expect(rows).toHaveLength(2);
    expect(within(rows[0]).getByText("Open")).toBeInTheDocument();
    expect(within(rows[0]).getByText("-1.20%")).toBeInTheDocument();
    act(() => FakeWebSocket.latest().emit(live.move_closed));
    rows = screen.getAllByRole("button");
    expect(rows).toHaveLength(2);
    expect(within(rows[0]).getByText("Closed")).toBeInTheDocument();
    expect(within(rows[0]).getByText("-1.50%")).toBeInTheDocument();
  });

  it("reloads on a history message for its pair only and keeps the selection", async () => {
    render(withLive(<MovesList pair="BTC-USDT" selectedId="move-1" />));
    await screen.findByRole("button");
    expect(client.getMoves).toHaveBeenCalledTimes(1);
    act(() =>
      FakeWebSocket.latest().emit({
        ...live.history,
        data: { ...live.history.data, pair: "ETH-USDT" },
      }),
    );
    expect(client.getMoves).toHaveBeenCalledTimes(1);
    act(() => FakeWebSocket.latest().emit(live.history));
    await vi.waitFor(() => expect(client.getMoves).toHaveBeenCalledTimes(2));
    expect(await screen.findByRole("button", { pressed: true })).toBeInTheDocument();
  });

  it("calls onSelect with the move id", async () => {
    const onSelect = vi.fn();
    render(withLive(<MovesList pair="BTC-USDT" onSelect={onSelect} />));
    await userEvent.click(await screen.findByRole("button"));
    expect(onSelect).toHaveBeenCalledWith("move-1");
  });

  it("shows an empty state", async () => {
    vi.mocked(client.getMoves).mockResolvedValue([]);
    render(withLive(<MovesList pair="BTC-USDT" />));
    expect(await screen.findByText("No moves flagged yet.")).toBeInTheDocument();
  });
});
