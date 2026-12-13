import { expect, test } from "bun:test";
import { encodePath, engramAddress, engramUrl, resourceApiUrl } from "./resourceUrls";

for (const path of [
  "folder/vraag?#.md", "map/ideeën voor morgen: één.md", "folder/note.md",
  "a\\..\\..\\b.md", "a/%2e%2e/b.md", "a/literal%2Fname.md", "a/%25.md",
  "a//b.md", "a/.hidden.md", "a/.../b.md", "/leading.md",
]) {
  test(`one browser/server decode preserves the literal resource: ${path}`, () => {
    const space = "ploeg één?#:\\";
    const route = engramUrl(space, path);
    expect(engramAddress(new URL(route, "https://local.test").pathname)).toEqual({
      space, path, error: null,
    });
    for (const kind of ["engrams", "files", "images"] as const) {
      const request = new Request(new URL(resourceApiUrl(kind, space, path), "https://local.test"));
      const url = new URL(request.url);
      expect(decodeURIComponent(url.pathname)).toBe(`/api/${kind}/${space}/${path}`);
      expect(url.search).toBe("");
      expect(url.hash).toBe("");
    }
  });
}

test("literal dot segments cannot be represented, even percent-encoded", () => {
  for (const path of [".", "..", "a/../b.md", "a/./b.md"]) {
    expect(() => encodePath(path)).toThrow("dot segments");
  }
  expect(new URL("https://local.test/a/%2e%2e/b.md").pathname).toBe("/b.md");
  expect(engramAddress("/s/team/engram/a%2F..%2Fb.md").error).toContain("dot segments");
});

test("a space cannot supply extra API route segments", () => {
  expect(() => resourceApiUrl("engrams", "a/b", "note.md")).toThrow("slash");
  expect(engramAddress("/s/a%2Fb/engram/note.md").error).toContain("slash");
  expect(engramAddress("/s/%2e%2e/engram/note.md").error).toContain("dot segments");
});

test("malformed encoding is reported without guessing a name", () => {
  expect(engramAddress("/s/team/engram/bad%name.md")).toEqual({
    space: "", path: "", error: "Cannot open this name in the web app: invalid URL encoding.",
  });
});
