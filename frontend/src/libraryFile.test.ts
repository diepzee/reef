/** What the app calls a stored file; a storage key is never a name. */

import { expect, test } from "bun:test";

import { cleanFilename, describes, displayNameOf, formatBadgeOf, kindOf, markOf, readingOf, sizeOf } from "./libraryFile";

/** Build a library file fixture with sensible defaults. */
function file(name: string, extra: object = {}) {
  return {
    space: "personal",
    key: `attachments/${name || "0123456789abcdef0123456789abcdef-0123456789abcdef"}`,
    filename: name,
    mime: "text/plain",
    size: 1200,
    description: "",
    added: "2026-12-16T10:00:00",
    text_status: "read",
    pages: null,
    engram: null,
    dropped: false,
    ...extra,
  };
}

test("helpers format sizes, names, kinds and badges", () => {
  expect(sizeOf(125)).toBe("125 bytes");
  expect(sizeOf(2_400_000)).toBe("2.4 MB");
  expect(readingOf(file("a", { text_status: "partly_read", pages: 200 }))).toBe(
    "Read in part (200 pages)",
  );
  expect(readingOf(file("a", { text_status: "not_read" }))).toBe("Stored, not read");
  expect(readingOf(file("a", { text_status: "waiting" }))).toBe("Waiting to be read");

  expect(cleanFilename("/Users/wouter/docs/lease.pdf")).toBe("lease.pdf");
  expect(cleanFilename("C:\\Users\\alice\\budget.xlsx")).toBe("budget.xlsx");
  expect(
    cleanFilename(
      "0123456789abcdef0123456789abcdef-0123456789abcdef",
      "attachments/0123456789abcdef0123456789abcdef-0123456789abcdef",
    ),
  ).toBe("");

  expect(displayNameOf(file("", { mime: "application/pdf" }))).toEqual({
    text: "Untitled PDF",
    untitled: true,
  });
  expect(displayNameOf(file("docs/plan.md", { mime: "text/markdown" }))).toEqual({
    text: "plan.md",
    untitled: false,
  });

  expect(kindOf(file("budget.xlsx", { mime: "application/octet-stream" }))).toBe("document");
  expect(formatBadgeOf(file("photo.jpeg", { mime: "image/jpeg" }))).toBe("JPG");
  expect(formatBadgeOf(file("", { mime: "application/pdf" }))).toBe("PDF");
});

test("sheets and slides have an icon of their own among the documents", () => {
  const marks = ["a.pdf", "a.jpg", "a.docx", "a.xlsx", "a.csv", "a.pptx", "a.md", "a.zip"].map((name) =>
    markOf(file(name, { mime: "application/octet-stream" })),
  );
  expect(marks).toEqual(["pdf", "image", "document", "sheet", "sheet", "slides", "text", "other"]);
  // Without a name, the media type decides.
  expect(markOf(file("", { mime: "application/vnd.ms-excel" }))).toBe("sheet");
});

test("a description that only repeats the name is not shown", () => {
  expect(describes(file("policy.pdf", { description: "policy.pdf" }))).toBe(false);
  expect(describes(file("policy.pdf", { description: "Car insurance" }))).toBe(true);
});
