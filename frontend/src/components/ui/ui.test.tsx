import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Button } from "./Button";
import { Card } from "./Card";
import { Pill } from "./Pill";

describe("Button", () => {
  it("defaults to the primary variant and a button type", () => {
    render(<Button>Go</Button>);
    const button = screen.getByRole("button", { name: "Go" });
    expect(button).toHaveClass("ui-button--primary");
    expect(button).toHaveAttribute("type", "button");
  });

  it.each(["primary", "secondary", "quiet"] as const)("renders the %s variant", (variant) => {
    render(<Button variant={variant}>Go</Button>);
    expect(screen.getByRole("button")).toHaveClass(`ui-button--${variant}`);
  });

  it("renders a link when given an href", () => {
    render(<Button href="/moves">Moves</Button>);
    expect(screen.getByRole("link", { name: "Moves" })).toHaveAttribute("href", "/moves");
  });

  it("calls onClick", async () => {
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Go</Button>);
    await userEvent.click(screen.getByRole("button"));
    expect(onClick).toHaveBeenCalledOnce();
  });

  it("does not call onClick when disabled", async () => {
    const onClick = vi.fn();
    render(
      <Button disabled onClick={onClick}>
        Go
      </Button>,
    );
    await userEvent.click(screen.getByRole("button"));
    expect(onClick).not.toHaveBeenCalled();
  });
});

describe("Pill", () => {
  it("renders its text with a tone", () => {
    render(<Pill tone="up">Live</Pill>);
    expect(screen.getByText("Live")).toHaveClass("ui-pill--up");
  });
});

describe("Card", () => {
  it("renders children and the raised variant", () => {
    render(<Card raised>Body</Card>);
    expect(screen.getByText("Body")).toHaveClass("ui-card--raised");
  });
});
