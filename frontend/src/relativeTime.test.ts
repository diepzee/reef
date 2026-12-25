import { afterAll, beforeAll, expect, test } from "bun:test";
import { readTime, relativeTime } from "./relativeTime";
import { dateBucketOf } from "./views/Files";

// Tests run in UTC, where a time read in the wrong zone looks right.
const zone = process.env.TZ;
beforeAll(() => {
  process.env.TZ = "Europe/Brussels";
});
afterAll(() => {
  process.env.TZ = zone ?? "UTC";
});

test("a time without a zone is read as UTC, as the server means it", () => {
  expect(readTime("2026-12-25T13:29:30.615645").toISOString()).toBe("2026-12-25T13:29:30.615Z");
});

test("a time with a zone keeps it", () => {
  expect(readTime("2026-12-25T13:29:30Z").toISOString()).toBe("2026-12-25T13:29:30.000Z");
  expect(readTime("2026-12-25T14:29:30+01:00").toISOString()).toBe("2026-12-25T13:29:30.000Z");
});

test("something changed 13 minutes ago says so outside UTC", () => {
  const naive = new Date(Date.now() - 13 * 60_000).toISOString().slice(0, -1);
  expect(relativeTime(naive)).toBe("13 min ago");
});

test("a file added just after local midnight is from today", () => {
  const now = new Date("2026-12-25T08:00:00Z");
  expect(dateBucketOf("2026-12-24T23:30:00", now).id).toBe("today");
});
