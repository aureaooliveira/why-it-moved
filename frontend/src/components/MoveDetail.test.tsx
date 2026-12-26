import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { MoveDetail as MoveDetailData } from "../api/types";
import live from "../test/fixtures/live_messages_synthetic.json";
import allGroups from "../test/fixtures/move_detail_all_groups_synthetic.json";
import empty from "../test/fixtures/move_detail_empty_synthetic.json";
import { FakeWebSocket } from "../test/fakeSocket";
import { withLive } from "../test/withLive";
import MoveDetail from "./MoveDetail";

vi.mock("../api/client");

beforeEach(() => {
  FakeWebSocket.instances = [];
});

function show(detail: unknown) {
  vi.mocked(client.getMove).mockResolvedValue(detail as MoveDetailData);
  const data = detail as MoveDetailData;
  return render(withLive(<MoveDetail moveId={data.id} pair={data.pair} />));
}

const section = (name: string) => screen.getByRole("region", { name });

describe("MoveDetail", () => {
  it("renders the four sections in order", async () => {
    show(allGroups);
    await screen.findByRole("heading", { name: "Possible causes" });
    const titles = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(titles).toEqual([
      "Possible causes",
      "Later coverage",
      "Unknown publish time",
      "Market context",
    ]);
  });

  it("renders the header", async () => {
    show(allGroups);
    const header = await screen.findByRole("heading", { level: 2 });
    expect(header).toHaveTextContent("BTC-USDT · Price + volume · Up +2.50%");
    expect(screen.getByText(/Peak price score 6.1/)).toBeInTheDocument();
  });

  it("orders entries by rank with badges and the official marker", async () => {
    show(allGroups);
    await screen.findByText("Synthetic official notice");
    const items = within(section("Possible causes")).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("Synthetic official notice");
    expect(within(items[0]).getByText("Before")).toBeInTheDocument();
    expect(within(items[0]).getByText("Official")).toBeInTheDocument();
    expect(within(items[0]).getByText("synthetic-official-feed")).toBeInTheDocument();
    expect(items[0].querySelector("time")).toHaveAttribute("datetime", "2025-12-31T23:58:00Z");
    expect(items[1]).toHaveTextContent("Synthetic during article");
    expect(within(items[1]).getByText("During")).toBeInTheDocument();
    expect(within(items[1]).queryByText("Official")).not.toBeInTheDocument();
  });

  it("shows later coverage with the After badge", async () => {
    show(allGroups);
    await screen.findByText("Synthetic later article");
    const item = within(section("Later coverage")).getByRole("listitem");
    expect(within(item).getByText("After")).toBeInTheDocument();
    expect(item.querySelector("time")).not.toBeNull();
  });

  it("shows unknown-time items without a publish time, with the explanation", async () => {
    show(allGroups);
    await screen.findByText("Synthetic undated article");
    const unknown = section("Unknown publish time");
    expect(
      within(unknown).getByText(
        "These items have no reliable publish time, so they are not counted as possible causes.",
      ),
    ).toBeInTheDocument();
    expect(unknown.querySelector("time")).toBeNull();
  });

  it("shows market context with its explanation and relation badge", async () => {
    show(allGroups);
    await screen.findByText("Synthetic market-wide item");
    const market = section("Market context");
    expect(
      within(market).getByText("General market news. Not linked to this asset specifically."),
    ).toBeInTheDocument();
    expect(within(market).getByText("Before")).toBeInTheDocument();
  });

  it("shows the API note below the sections", async () => {
    show(allGroups);
    const note = await screen.findByText(/not confirmed causes/);
    const market = section("Market context");
    expect(market.compareDocumentPosition(note) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("shows an empty state in every section", async () => {
    show(empty);
    expect(await screen.findByText("No possible causes found in the window.")).toBeInTheDocument();
    expect(screen.getByText("No later coverage found.")).toBeInTheDocument();
    expect(screen.getByText("No items with an unknown publish time.")).toBeInTheDocument();
    expect(screen.getByText("No market-wide items found.")).toBeInTheDocument();
  });

  it("opens external links safely", async () => {
    show(allGroups);
    await screen.findByText("Synthetic official notice");
    const links = screen.getAllByRole("link");
    expect(links).toHaveLength(5);
    for (const link of links) {
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noopener noreferrer");
    }
  });

  it("refreshes an open move when a live update for the same id arrives", async () => {
    show(empty);
    await screen.findByText("No possible causes found in the window.");
    expect(client.getMove).toHaveBeenCalledTimes(1);
    vi.mocked(client.getMove).mockResolvedValue({
      ...(empty as unknown as MoveDetailData),
      possible_causes: (allGroups as unknown as MoveDetailData).possible_causes,
    });
    act(() => FakeWebSocket.latest().emit(live.move));
    expect(await screen.findByText("Synthetic official notice")).toBeInTheDocument();
    expect(client.getMove).toHaveBeenCalledTimes(2);
  });

  it("ignores live updates for other moves and does not listen for closed moves", async () => {
    show(empty);
    await screen.findByText("No possible causes found in the window.");
    act(() => FakeWebSocket.latest().emit({ ...live.move, data: { ...live.move.data, id: "x" } }));
    expect(client.getMove).toHaveBeenCalledTimes(1);

    cleanup();
    vi.mocked(client.getMove).mockClear();
    show(allGroups);
    await waitFor(() => expect(screen.getAllByText("Synthetic official notice")).toHaveLength(1));
    act(() => FakeWebSocket.latest().emit(live.move));
    expect(client.getMove).toHaveBeenCalledTimes(1);
  });

  it("refreshes when the history of its pair is repaired, not another pair", async () => {
    show(empty);
    await screen.findByText("No possible causes found in the window.");
    act(() =>
      FakeWebSocket.latest().emit({
        ...live.history,
        data: { ...live.history.data, pair: "ETH-USDT" },
      }),
    );
    expect(client.getMove).toHaveBeenCalledTimes(1);
    act(() => FakeWebSocket.latest().emit(live.history));
    await waitFor(() => expect(client.getMove).toHaveBeenCalledTimes(2));
  });
});
