import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as client from "../api/client";
import type { MoveDetail as MoveDetailData, MoveSummary } from "../api/types";
import allGroups from "../test/fixtures/move_detail_all_groups_synthetic.json";
import empty from "../test/fixtures/move_detail_empty_synthetic.json";
import detail from "../test/fixtures/move_detail_synthetic.json";
import volume from "../test/fixtures/move_detail_volume_synthetic.json";
import moves from "../test/fixtures/moves_synthetic.json";
import { FakeWebSocket } from "../test/fakeSocket";
import MoveDetail from "./MoveDetail";
import MovesList from "./MovesList";

vi.mock("../api/client");

const FORBIDDEN = [
  /caused by/i,
  /because of/i,
  /\breason/i,
  /\bcause\b/i,
  /\bbuy\b/i,
  /\bsell\b/i,
  /\bhold\b/i,
];

function expectNoForbidden(text: string) {
  for (const pattern of FORBIDDEN) expect(text).not.toMatch(pattern);
}

beforeEach(() => {
  FakeWebSocket.instances = [];
});

describe("wording rules", () => {
  it.each([
    ["all groups", allGroups],
    ["empty", empty],
    ["volume", volume],
    ["basic", detail],
  ])("the %s detail uses no forbidden phrases", async (_name, fixture) => {
    const data = fixture as unknown as MoveDetailData;
    vi.mocked(client.getMove).mockResolvedValue(data);
    const { container } = render(
      <MoveDetail moveId={data.id} pair={data.pair} webSocketImpl={FakeWebSocket} />,
    );
    await screen.findByRole("heading", { name: "Possible causes" });
    expectNoForbidden(container.textContent ?? "");
  });

  it("the first section is called Possible causes", async () => {
    vi.mocked(client.getMove).mockResolvedValue(allGroups as unknown as MoveDetailData);
    render(<MoveDetail moveId="move-1" pair="BTC-USDT" webSocketImpl={FakeWebSocket} />);
    const first = (await screen.findAllByRole("heading", { level: 3 }))[0];
    expect(first).toHaveTextContent("Possible causes");
  });

  it("the moves list uses no forbidden phrases", async () => {
    vi.mocked(client.getMoves).mockResolvedValue(moves as MoveSummary[]);
    const { container } = render(<MovesList pair="BTC-USDT" webSocketImpl={FakeWebSocket} />);
    await screen.findByRole("button");
    expectNoForbidden(container.textContent ?? "");
  });
});
