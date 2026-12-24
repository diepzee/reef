/** URLs take literal names. Encode once, preserving only actual folder separators. */

/** A dot segment is normalized away even when percent-encoded by a browser. */
export const DOT_PATH_ERROR = "Cannot open this name in the web app: dot segments ('.' or '..') cannot be represented safely in a URL.";

export function encodePath(path: string): string {
  if (path.split("/").some((part) => part === "." || part === "..")) {
    throw new Error(DOT_PATH_ERROR);
  }
  return path.split("/").map(encodeURIComponent).join("/");
}

/** Space is one server route parameter; a slash would change the API route. */
export function encodeSpace(space: string): string {
  if (!space || space.includes("/")) {
    throw new Error("Cannot open this space in the web app: its name is empty or contains a slash.");
  }
  return encodePath(space);
}

export function resourceApiUrl(kind: "engrams" | "files" | "images" | "artifacts", space: string, path: string): string {
  return `/api/${kind}/${encodeSpace(space)}/${encodePath(path)}`;
}

export function artifactUrl(space: string, id: string): string {
  return `/s/${encodeSpace(space)}/artifact/${encodePath(id)}`;
}

export function engramUrl(space: string, path: string, view: "engram" | "e" = "engram"): string {
  const encoded = encodePath(path);
  // React Router collapses repeated slashes in Link destinations. Protect empty
  // segments in legacy names; engramAddress restores them exactly once.
  const routePath = path.split("/").includes("") ? encodeURIComponent(path) : encoded;
  return `/s/${encodeSpace(space)}/${view}/${routePath}`;
}

/**
 * Read the original pathname, not useParams' splat: React Router also replaces
 * a literal "%2F" after decoding "%252F", changing the stored name. Decode
 * exactly once here, including when a link encodes real folder separators.
 */
export function engramAddress(pathname: string): { space: string; path: string; error: string | null } {
  const match = /^\/s\/([^/]+)\/(?:engram|e)\/(.*)$/.exec(pathname);
  try {
    if (!match) throw new Error("Invalid engram address.");
    const space = decodeURIComponent(match[1]!);
    const path = decodeURIComponent(match[2]!);
    resourceApiUrl("engrams", space, path);
    return { space, path, error: null };
  } catch (error) {
    return { space: "", path: "", error: error instanceof URIError
      ? "Cannot open this name in the web app: invalid URL encoding."
      : (error as Error).message };
  }
}
