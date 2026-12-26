/**
 * Say whether every word is in the title, the description or a tag.
 *
 * `#car` and `#"home insurance"` ask for exactly that tag. Where the artifact
 * lacks it, the hash and all may still stand in its text.
 */
export function matchesWords(
  artifact: { title: string; description: string; tags?: string[] },
  search: string,
): boolean {
  const tags = (artifact.tags ?? []).map((tag) => tag.toLowerCase());
  const text = [artifact.title, artifact.description, ...tags].join(" ").toLowerCase();
  const words = search.toLowerCase().match(/#"[^"]+"|\S+/g) ?? [];
  return words.every(
    (word) => (word.startsWith("#") && tags.includes(word.slice(1).replaceAll('"', ""))) || text.includes(word),
  );
}
