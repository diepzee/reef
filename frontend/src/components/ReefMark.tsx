/**
 * The Reef mark as inline SVG ("Single Fold" — strict twin-hemisphere graph:
 * 10 nodes and 13 straight lines, mirroring `public/reef.svg`).
 *
 * Transparent with no baked background so the mark inherits whatever surface
 * surrounds it in both light and dark modes.
 */

/** Tight crop around the 10 nodes of the Single Fold graph mark. */
const GLYPH_VIEWBOX = "7 8 50 48";

/** Width/height ratio of {@link GLYPH_VIEWBOX}. */
export const GLYPH_ASPECT = 50 / 48;

/**
 * The Single Fold strict-graph geometry. The left hemisphere and the bridge
 * paint in `color`; the right hemisphere (6 lines, 5 nodes) paints in
 * `accent`. Leave `accent` out for the one-colour version.
 */
export function BrainPaths({
  color = "currentColor",
  accent = color,
}: {
  color?: string;
  accent?: string;
}) {
  return (
    <>
      <g stroke={color} strokeWidth="3.2" strokeLinecap="round" fill="none">
        <line x1="26" y1="13" x2="13" y2="22" />
        <line x1="13" y1="22" x2="14" y2="42" />
        <line x1="14" y1="42" x2="26" y2="51" />
        <line x1="26" y1="13" x2="27" y2="32" />
        <line x1="27" y1="32" x2="26" y2="51" />
        <line x1="13" y1="22" x2="27" y2="32" />
        <line x1="38" y1="13" x2="51" y2="22" stroke={accent} />
        <line x1="51" y1="22" x2="50" y2="42" stroke={accent} />
        <line x1="50" y1="42" x2="38" y2="51" stroke={accent} />
        <line x1="38" y1="13" x2="37" y2="32" stroke={accent} />
        <line x1="37" y1="32" x2="38" y2="51" stroke={accent} />
        <line x1="51" y1="22" x2="37" y2="32" stroke={accent} />
        <line x1="27" y1="32" x2="37" y2="32" />
      </g>
      <g fill={color}>
        <circle cx="26" cy="13" r="3.8" />
        <circle cx="38" cy="13" r="3.8" fill={accent} />
        <circle cx="13" cy="22" r="3.8" />
        <circle cx="51" cy="22" r="3.8" fill={accent} />
        <circle cx="14" cy="42" r="3.8" />
        <circle cx="50" cy="42" r="3.8" fill={accent} />
        <circle cx="26" cy="51" r="3.8" />
        <circle cx="38" cy="51" r="3.8" fill={accent} />
        <circle cx="27" cy="32" r="4.1" />
        <circle cx="37" cy="32" r="4.1" fill={accent} />
      </g>
    </>
  );
}

interface ReefMarkProps {
  /** Rendered width/height in px. Default 28. */
  size?: number;
  /** Extra class applied to the root `<svg>`, for layout hooks. */
  className?: string;
}

/**
 * The full Reef mark: ink from the parent's `currentColor`, right hemisphere
 * in the accent token.
 */
export function ReefMark({ size = 28, className }: ReefMarkProps) {
  return (
    <svg
      viewBox={GLYPH_VIEWBOX}
      width={size}
      height={size}
      fill="none"
      role="img"
      aria-label="reef"
      className={className}
    >
      <BrainPaths color="currentColor" accent="var(--accent)" />
    </svg>
  );
}

interface FrondGlyphProps {
  /** Paint color — defaults to `currentColor` or an explicit token. */
  color: string;
  /** Paint for the right hemisphere. Omit for the one-colour version. */
  accent?: string;
  /** Rendered height in px (width = height x GLYPH_ASPECT). Default 20. */
  size?: number;
}

/**
 * Decorative brand glyph for lockups where the wordmark sits beside it.
 * One colour unless `accent` is given.
 */
export function FrondGlyph({ color, accent, size = 20 }: FrondGlyphProps) {
  return (
    <svg
      viewBox={GLYPH_VIEWBOX}
      width={size * GLYPH_ASPECT}
      height={size}
      fill="none"
      preserveAspectRatio="xMidYMid meet"
      aria-hidden="true"
    >
      <BrainPaths color={color} accent={accent} />
    </svg>
  );
}
