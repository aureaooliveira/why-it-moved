import type { HTMLAttributes } from "react";
import "./ui.css";

export function Card({
  raised = false,
  className,
  ...rest
}: { raised?: boolean } & HTMLAttributes<HTMLDivElement>) {
  const classes = ["ui-card", raised && "ui-card--raised", className].filter(Boolean).join(" ");
  return <div {...rest} className={classes} />;
}
