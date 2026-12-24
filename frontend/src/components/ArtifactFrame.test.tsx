/**
 * The locked viewer frame: handshake, height limits, plain-text failures,
 * theme updates, and rejection of messages from any other source or shape.
 */

import { afterEach, beforeEach, expect, test } from "bun:test";
import { act, cleanup, render, screen } from "@testing-library/react";

import { setTheme } from "../theme";
import { ArtifactFrame } from "./ArtifactFrame";

function renderFrame(props?: Partial<Parameters<typeof ArtifactFrame>[0]>) {
  return render(
    <ArtifactFrame
      viewOrigin="https://view.reefwith.me/"
      kind="html"
      source="<h1>Hello</h1>"
      title="Demo"
      {...props}
    />,
  );
}

function sendFrom(source: Window | null, data: unknown, origin = "null") {
  act(() => {
    window.dispatchEvent(new window.MessageEvent("message", { data, origin, source }));
  });
}

beforeEach(() => {
  setTheme("light");
});

afterEach(() => {
  cleanup();
  setTheme("system");
});

test("embeds <view origin>/frame with only allow-scripts and waits for reef:ready", () => {
  const { container } = renderFrame();
  const iframe = container.querySelector("iframe")!;
  expect(iframe.getAttribute("src")).toBe("https://view.reefwith.me/frame");
  expect(iframe.getAttribute("sandbox")).toBe("allow-scripts");

  const posted: Array<{ data: unknown; origin: string }> = [];
  const win = iframe.contentWindow!;
  win.postMessage = ((data: unknown, origin: string) => {
    posted.push({ data, origin });
  }) as typeof win.postMessage;

  expect(posted).toEqual([]);

  // A ready message from another window does nothing.
  sendFrom(window, { type: "reef:ready" });
  expect(posted).toEqual([]);

  // Ready from the frame itself triggers reef:show.
  sendFrom(win, { type: "reef:ready" });
  expect(posted).toEqual([
    {
      data: { type: "reef:show", kind: "html", source: "<h1>Hello</h1>", theme: "light" },
      origin: "*",
    },
  ]);

  // Changing theme re-sends reef:show with the new theme.
  act(() => {
    setTheme("dark");
  });
  expect(posted[1]).toEqual({
    data: { type: "reef:show", kind: "html", source: "<h1>Hello</h1>", theme: "dark" },
    origin: "*",
  });
});

test("accepts finite heights from 0 to 20,000 and ignores invalid ones", () => {
  const { container } = renderFrame();
  const iframe = container.querySelector("iframe")!;
  const win = iframe.contentWindow!;

  sendFrom(win, { type: "reef:height", height: 420 });
  expect(iframe.style.height).toBe("420px");

  for (const bad of [-1, 20_001, Number.NaN, Number.POSITIVE_INFINITY, "900", null]) {
    sendFrom(win, { type: "reef:height", height: bad });
    expect(iframe.style.height).toBe("420px");
  }

  // From another window or non-opaque origin: ignored.
  sendFrom(window, { type: "reef:height", height: 999 });
  sendFrom(win, { type: "reef:height", height: 999 }, "https://evil.example");
  expect(iframe.style.height).toBe("420px");

  sendFrom(win, { type: "reef:height", height: 0 });
  expect(iframe.style.height).toBe("0px");
  sendFrom(win, { type: "reef:height", height: 20_000 });
  expect(iframe.style.height).toBe("20000px");
});

test("shows reef:failed as plain text capped at 500 characters and ignores bad shapes", () => {
  const { container } = renderFrame();
  const iframe = container.querySelector("iframe")!;
  const win = iframe.contentWindow!;

  // Wrong source or wrong shape changes nothing.
  sendFrom(window, { type: "reef:failed", message: "from parent" });
  sendFrom(win, { type: "reef:failed", message: 123 });
  expect(screen.queryByRole("alert")).toBeNull();

  // HTML in the failure message is shown literally, never parsed.
  sendFrom(win, { type: "reef:failed", message: "<img src=x onerror=alert(1)>" });
  const alert = screen.getByRole("alert");
  expect(alert.textContent).toBe("<img src=x onerror=alert(1)>");
  expect(container.querySelector(".artifact-frame-error img")).toBeNull();

  // Long messages are truncated to 500 characters.
  sendFrom(win, { type: "reef:failed", message: "x".repeat(800) });
  expect(screen.getByRole("alert").textContent!.length).toBe(500);
});
