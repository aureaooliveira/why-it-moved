import type { AnchorHTMLAttributes, ButtonHTMLAttributes } from "react";
import "./ui.css";

export type ButtonVariant = "primary" | "secondary" | "quiet";

type ButtonProps = { variant?: ButtonVariant } & (
  | ({ href?: undefined } & ButtonHTMLAttributes<HTMLButtonElement>)
  | ({ href: string } & AnchorHTMLAttributes<HTMLAnchorElement>)
);

export function Button(props: ButtonProps) {
  const { variant = "primary", className, ...rest } = props;
  const classes = ["ui-button", `ui-button--${variant}`, className].filter(Boolean).join(" ");
  if (rest.href !== undefined) {
    return <a {...(rest as AnchorHTMLAttributes<HTMLAnchorElement>)} className={classes} />;
  }
  return (
    <button
      type="button"
      {...(rest as ButtonHTMLAttributes<HTMLButtonElement>)}
      className={classes}
    />
  );
}
