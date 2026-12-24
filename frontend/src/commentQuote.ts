/**
 * Maps a browser text selection inside Source, a Markdown document, or a slide
 * back to an exact substring present in the artifact's raw source (up to 2,000
 * characters), matching the server's `quote in source` rule.
 */

export const MAX_COMMENT_LENGTH = 2000;

export type QuoteMatch =
  | { status: "ok"; quote: string }
  | { status: "too_long" }
  | { status: "none" };

/**
 * Resolve `selectedText` to a verbatim slice of `source`.
 *
 * First tries an exact substring check (always succeeds for the Source view
 * and plain text runs). For rendered Markdown documents and slides, falls back
 * to a linear plain-text projection that skips Markdown punctuation and link
 * URLs so selecting across bold/italic/code/links still yields the exact
 * substring from `source`.
 */
export function matchQuoteInSource(selectedText: string, source: string): QuoteMatch {
  const cleaned = selectedText.replace(/\r\n/g, "\n").trim();
  if (!cleaned) return { status: "none" };

  if (source.includes(cleaned)) {
    return cleaned.length <= MAX_COMMENT_LENGTH
      ? { status: "ok", quote: cleaned }
      : { status: "too_long" };
  }

  const normalizedTarget = cleaned.replace(/\s+/g, " ");
  if (!normalizedTarget) return { status: "none" };

  const plainChars: string[] = [];
  const sourceIndex: number[] = [];
  let atLineStart = true;
  let lastWasSpace = false;

  for (let i = 0; i < source.length; i += 1) {
    const ch = source[i]!;

    if (ch === "\r") continue;
    if (ch === "\n") {
      atLineStart = true;
      if (plainChars.length > 0 && !lastWasSpace) {
        plainChars.push(" ");
        sourceIndex.push(i);
        lastWasSpace = true;
      }
      continue;
    }

    if (atLineStart) {
      // Skip leading Markdown block markers (# headings, > quotes, - / * / 1. lists).
      if (ch === " " || ch === "\t" || ch === "#" || ch === ">") continue;
      if ((ch === "-" || ch === "*" || ch === "+") && source[i + 1] === " ") {
        i += 1;
        continue;
      }
      const listMatch = /^\d+\.\s/.exec(source.slice(i, i + 8));
      if (listMatch) {
        i += listMatch[0].length - 1;
        continue;
      }
      atLineStart = false;
    }

    // Skip Markdown link/image syntax: `[label](url)` -> keep `label`, drop `(url)`.
    if (ch === "!" && source[i + 1] === "[") {
      continue;
    }
    if (ch === "[") {
      continue;
    }
    if (ch === "]" && source[i + 1] === "(") {
      let j = i + 2;
      while (j < source.length && source[j] !== ")" && source[j] !== "\n") {
        j += 1;
      }
      if (j < source.length && source[j] === ")") {
        i = j;
        continue;
      }
    }

    // Skip inline Markdown emphasis/code markers.
    if (ch === "*" || ch === "_" || ch === "`" || ch === "~") {
      continue;
    }

    if (ch === " " || ch === "\t") {
      if (plainChars.length > 0 && !lastWasSpace) {
        plainChars.push(" ");
        sourceIndex.push(i);
        lastWasSpace = true;
      }
      continue;
    }

    plainChars.push(ch);
    sourceIndex.push(i);
    lastWasSpace = false;
  }

  const plain = plainChars.join("");
  const foundAt = plain.indexOf(normalizedTarget);
  if (foundAt < 0) return { status: "none" };

  const startRaw = sourceIndex[foundAt]!;
  const endRaw = sourceIndex[foundAt + normalizedTarget.length - 1]! + 1;
  const rawSlice = source.slice(startRaw, endRaw).trim();
  if (!rawSlice || !source.includes(rawSlice)) return { status: "none" };
  return rawSlice.length <= MAX_COMMENT_LENGTH
    ? { status: "ok", quote: rawSlice }
    : { status: "too_long" };
}

/** Whether a comment's quoted passage still appears in the currently shown version. */
export function isQuotePresent(quote: string | null, source: string): boolean {
  if (!quote) return true;
  return source.includes(quote);
}
