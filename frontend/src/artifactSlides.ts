/**
 * Split a `slides` artifact's Markdown source into individual slides on `---`
 * separator lines outside fenced code blocks.
 */

export function splitSlides(source: string): string[] {
  const lines = source.replace(/\r\n?/g, "\n").split("\n");
  const slides: string[] = [];
  let current: string[] = [];
  let fence: string | null = null;

  for (const line of lines) {
    const trimmed = line.trim();
    const fenceMatch = /^(`{3,}|~{3,})/.exec(trimmed);
    if (fenceMatch) {
      const marker = fenceMatch[1]!;
      if (fence === null) {
        fence = marker[0]!.repeat(marker.length);
      } else if (trimmed.startsWith(fence) && trimmed.replaceAll(fence[0]!, "").trim() === "") {
        fence = null;
      }
      current.push(line);
      continue;
    }

    if (fence === null && /^-{3,}$/.test(trimmed)) {
      slides.push(current.join("\n").trim());
      current = [];
      continue;
    }

    current.push(line);
  }

  slides.push(current.join("\n").trim());
  const nonEmpty = slides.filter((slide) => slide.length > 0);
  return nonEmpty.length > 0 ? nonEmpty : [""];
}
