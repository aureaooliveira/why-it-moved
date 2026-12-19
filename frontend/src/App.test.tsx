import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import * as client from "./api/client";
import type { Pair } from "./api/types";
import pairs from "./test/fixtures/pairs_synthetic.json";

vi.mock("./api/client");
vi.mock("./components/PriceChart", () => ({
  default: ({ pair }: { pair: string }) => <div data-testid="price-chart">{pair}</div>,
}));

beforeEach(() => {
  vi.mocked(client.getPairs).mockResolvedValue(pairs as Pair[]);
});

describe("App", () => {
  it("renders the pairs returned by the client", async () => {
    render(<App />);
    expect(await screen.findByRole("option", { name: "BTC-USDT" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "ETH-USDT" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "why-it-moved" })).toBeInTheDocument();
  });

  it("updates the selected pair when the selection changes", async () => {
    render(<App />);
    const select = await screen.findByRole("combobox");
    await screen.findByRole("option", { name: "ETH-USDT" });
    expect(select).toHaveValue("BTC-USDT");
    await userEvent.selectOptions(select, "ETH-USDT");
    expect(select).toHaveValue("ETH-USDT");
    expect(screen.getByTestId("price-chart")).toHaveTextContent("ETH-USDT");
  });

  it("renders the footer disclaimer", () => {
    render(<App />);
    expect(
      screen.getByText(
        "Possible causes are sources published before or during a move, not confirmed causes. Not investment advice.",
      ),
    ).toBeInTheDocument();
  });
});
