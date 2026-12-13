/**
 * The message an inviter passes on, and its two copy buttons.
 *
 * reef sends no invitation email, so this is the only way an invitation
 * reaches anybody. The message is shown in full — the inviter should be
 * able to read what they send — and a copy that did not happen must never
 * be reported as one.
 */

import { afterEach, beforeEach, expect, test } from "bun:test";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";

import { InvitePass } from "./InvitePass";

const LINK =
  "https://reef.example/app/invited/0b9c1a4e-6d1f-4a57-9a43-2f1f6f3f9d10#email=nora@example.com";
const MESSAGE = `Ada invited you to the space trip on reef. Open this link and sign in with nora@example.com: ${LINK}`;

/** What the fake clipboard was last given. */
let written: string[] = [];
/** Whether the fake clipboard refuses, as an insecure origin does. */
let refuse = false;

beforeEach(() => {
  written = [];
  refuse = false;
  Object.defineProperty(globalThis.navigator, "clipboard", {
    value: {
      writeText: (text: string) => {
        if (refuse) return Promise.reject(new Error("denied"));
        written.push(text);
        return Promise.resolve();
      },
    },
    configurable: true,
  });
});

afterEach(cleanup);

test("the whole message is on screen, link included", () => {
  render(<InvitePass link={LINK} message={MESSAGE} />);
  expect(screen.getByText(MESSAGE)).toBeDefined();
  expect(screen.getByText(/sends no email/)).toBeDefined();
});

test("copying the message puts all of it on the clipboard and says so", async () => {
  render(<InvitePass link={LINK} message={MESSAGE} />);
  fireEvent.click(screen.getByText("Copy message"));
  await waitFor(() => expect(screen.getByText("Copied")).toBeDefined());
  expect(written).toEqual([MESSAGE]);
  expect(screen.getByText("Copy link only")).toBeDefined();
});

test("copying the link puts only the link on the clipboard", async () => {
  render(<InvitePass link={LINK} message={MESSAGE} />);
  fireEvent.click(screen.getByText("Copy link only"));
  await waitFor(() => expect(screen.getByText("Copied")).toBeDefined());
  expect(written).toEqual([LINK]);
  expect(screen.getByText("Copy message")).toBeDefined();
});

test("a refused clipboard never claims to have copied", async () => {
  refuse = true;
  render(<InvitePass link={LINK} message={MESSAGE} />);
  fireEvent.click(screen.getByText("Copy message"));
  await Promise.resolve();
  expect(screen.queryByText("Copied")).toBeNull();
  expect(screen.getByText(MESSAGE)).toBeDefined();
});

test("without a link there is nothing to pass on, so nothing is shown", () => {
  const { container } = render(<InvitePass link="" message="" />);
  expect(container.innerHTML).toBe("");
});
