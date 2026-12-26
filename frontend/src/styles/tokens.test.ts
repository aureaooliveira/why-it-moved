import css from "./tokens.css?raw";

function token(name: string): string {
  const match = css.match(new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})\\s*;`));
  if (!match) throw new Error(`token ${name} not found`);
  return match[1];
}

function luminance(hex: string): number {
  const channels = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

describe("design tokens", () => {
  it("uses a pure black background", () => {
    expect(token("color-bg")).toBe("#000000");
  });

  it.each(["color-bg", "color-surface", "color-surface-raised"])(
    "keeps text, muted, up and down readable on %s",
    (surface) => {
      for (const fg of ["color-text", "color-text-muted", "color-up", "color-down"]) {
        expect(contrast(token(fg), token(surface))).toBeGreaterThanOrEqual(4.5);
      }
    },
  );

  it("keeps text on accent readable", () => {
    expect(contrast(token("color-on-accent"), token("color-accent"))).toBeGreaterThanOrEqual(4.5);
  });
});
