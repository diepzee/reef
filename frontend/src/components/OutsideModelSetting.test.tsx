/** Outside-provider consent belongs to the owner and persists only after saving. */
import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { wholeApi } from "../testApi";

let stored = { allow_outside_model: false, is_owner: true };
let fail = false;
let sent: unknown[] = [];
mock.module("../api", () => ({
  ...wholeApi,
  ApiError: class extends Error {},
  apiDownload: () => Promise.resolve(),
  apiGet: async () => ({ ...stored }),
  apiSend: async (method: string, path: string, body: { allow_outside_model: boolean }) => {
    sent.push({ method, path, body });
    if (fail) throw new Error("offline");
    stored.allow_outside_model = body.allow_outside_model;
    return { ...stored };
  },
}));
const { OutsideModelSetting } = await import("./OutsideModelSetting");

beforeEach(() => {
  stored = { allow_outside_model: false, is_owner: true };
  fail = false;
  sent = [];
});
afterEach(cleanup);

test("the owner sees the disclosure before enabling outside AI", async () => {
  render(<OutsideModelSetting alias="team" />);
  const toggle = screen.getByRole("checkbox", { name: "Allow outside AI" }) as HTMLInputElement;
  await waitFor(() => expect(toggle.disabled).toBe(false));
  expect(toggle.checked).toBe(false);
  expect(screen.getByTitle(/whole engram, its title and path, and short passages from related engrams.*Google.*paid tier.*global.*United States.*not restricted to the EU/)).toBeDefined();
  expect(screen.getByText(/the whole engram, its title and path, and short passages from related engrams in this space/)).toBeDefined();
  expect(screen.queryByText(/\bnotes?\b/)).toBeNull();
  expect(screen.getByRole("region", { name: "Outside AI access" }).id).toBe("outside-ai");
  fireEvent.click(toggle);
  await waitFor(() => expect(toggle.checked).toBe(true));
  expect(sent).toEqual([{ method: "PUT", path: "/api/spaces/team/settings", body: { allow_outside_model: true } }]);
});

test("a member sees consent but cannot change it", async () => {
  stored = { allow_outside_model: true, is_owner: false };
  render(<OutsideModelSetting alias="team" />);
  const toggle = screen.getByRole("checkbox") as HTMLInputElement;
  await waitFor(() => expect(toggle.checked).toBe(true));
  expect(toggle.disabled).toBe(true);
  expect(sent).toHaveLength(0);
});

test("a failed save keeps the confirmed choice", async () => {
  fail = true;
  render(<OutsideModelSetting alias="personal" />);
  const toggle = screen.getByRole("checkbox") as HTMLInputElement;
  await waitFor(() => expect(toggle.disabled).toBe(false));
  fireEvent.click(toggle);
  await screen.findByRole("alert");
  expect(toggle.checked).toBe(false);
});
