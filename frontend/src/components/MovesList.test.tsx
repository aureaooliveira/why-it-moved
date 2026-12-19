import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { MoveSummary } from "../api/types";
import live from "../test/fixtures/live_messages_synthetic.json";
import moves from "../test/fixtures/moves_synthetic.json";
import { FakeWebSocket } from "../test/fakeSocket";
import MovesList from "./MovesList";

vi.mock("../api/client");

beforeEach(() => {
  FakeWebSocket.instances = [];
  vi.mocked(client.getMoves).mockResolvedValue(moves as MoveSummary[]);
});

describe("MovesList", () => {
  it("renders the moves with their fields", async () => {
    render(<MovesList pair="BTC-USDT" webSocketImpl={FakeWebSocket} />);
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
    render(<MovesList pair="BTC-USDT" webSocketImpl={FakeWebSocket} />);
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

  it("calls onSelect with the move id", async () => {
    const onSelect = vi.fn();
    render(<MovesList pair="BTC-USDT" onSelect={onSelect} webSocketImpl={FakeWebSocket} />);
    await userEvent.click(await screen.findByRole("button"));
    expect(onSelect).toHaveBeenCalledWith("move-1");
  });

  it("shows an empty state", async () => {
    vi.mocked(client.getMoves).mockResolvedValue([]);
    render(<MovesList pair="BTC-USDT" webSocketImpl={FakeWebSocket} />);
    expect(await screen.findByText("No moves flagged yet.")).toBeInTheDocument();
  });
});
