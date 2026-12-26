import type { HTMLAttributes } from "react";
import "./ui.css";

export type PillTone = "neutral" | "accent" | "up" | "down" | "warning" | "info";

export function Pill({
  tone = "neutral",
  className,
  ...rest
}: { tone?: PillTone } & HTMLAttributes<HTMLSpanElement>) {
  const classes = ["ui-pill", `ui-pill--${tone}`, className].filter(Boolean).join(" ");
  return <span {...rest} className={classes} />;
}
