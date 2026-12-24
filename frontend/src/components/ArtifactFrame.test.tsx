/**
 * The locked viewer frame: handshake, height limits, plain-text failures,
 * theme updates, and rejection of messages from any other source or shape.
 */

import { afterEach, beforeEach, expect, test } from "bun:test";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";

import { freezeKey } from "../artifactFreezeGuard";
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
  window.localStorage.clear();
  setTheme("light");
});

afterEach(() => {
  cleanup();
  setTheme("system");
});

test("embeds <view origin>/frame with scripts and forms only, and waits for reef:ready", () => {
  const { container } = renderFrame();
  const iframe = container.querySelector("iframe")!;
  expect(iframe.getAttribute("src")).toBe("https://view.reefwith.me/frame");
  expect(iframe.getAttribute("sandbox")).toBe("allow-scripts allow-forms");

  const posted: Array<{ data: unknown; origin: string }> = [];
  const win = iframe.contentWindow!;
  win.postMessage = ((data: unknown, origin: string) => {
    posted.push({ data, origin });
  }) as typeof win.postMessage;

  expect(posted).toEqual([]);

  // A ready message from another window does nothing.
  sendFrom(window, { type: "reef:ready" });
  expect(posted).toEqual([]);

  // Ready from the frame itself triggers reef:show with an incrementing show number.
  sendFrom(win, { type: "reef:ready" });
  expect(posted).toEqual([
    {
      data: { type: "reef:show", show: 1, kind: "html", source: "<h1>Hello</h1>", theme: "light" },
      origin: "*",
    },
  ]);

  // Changing theme re-sends reef:show with the new theme and next show number.
  act(() => {
    setTheme("dark");
  });
  expect(posted[1]).toEqual({
    data: { type: "reef:show", show: 2, kind: "html", source: "<h1>Hello</h1>", theme: "dark" },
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

test("freeze guard writes mark before reef:show and clears it on unmount and pagehide", () => {
  const key = freezeKey("personal", "a1", 2);
  const { container, unmount } = renderFrame({ guardKey: key });
  const iframe = container.querySelector("iframe")!;
  const win = iframe.contentWindow!;
  const marksWhenSent: Array<string | null> = [];
  win.postMessage = (() => {
    marksWhenSent.push(window.localStorage.getItem(key));
  }) as typeof win.postMessage;

  // Mark is written before reef:show is posted, not before reef:ready.
  expect(window.localStorage.getItem(key)).toBeNull();
  sendFrom(win, { type: "reef:ready" });
  expect(marksWhenSent).toEqual(["1"]);
  expect(window.localStorage.getItem(key)).toBe("1");

  // pagehide clears the mark.
  act(() => {
    window.dispatchEvent(new window.Event("pagehide"));
  });
  expect(window.localStorage.getItem(key)).toBeNull();

  // Re-sending writes the mark again; unmounting clears it.
  sendFrom(win, { type: "reef:ready" });
  expect(window.localStorage.getItem(key)).toBe("1");
  unmount();
  expect(window.localStorage.getItem(key)).toBeNull();
});

test("a pause the page recovered from leaves no mark, a freeze it is in does", () => {
  const realNow = performance.now;
  const start = realNow.call(performance);
  let clock = start;
  performance.now = () => clock;
  const realInterval = window.setInterval;
  Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" });
  let beat = () => {};
  window.setInterval = ((run: () => void) => {
    beat = run;
    return 0;
  }) as unknown as typeof window.setInterval;
  try {
    const key = freezeKey("personal", "a4", 1);
    const slow = renderFrame({ guardKey: key });
    sendFrom(slow.container.querySelector("iframe")!.contentWindow, { type: "reef:ready" });
    clock += 60_000; // The laptop slept.
    beat();
    for (let i = 0; i < 3; i++) {
      clock += 1_000;
      beat();
    }
    act(() => {
      window.dispatchEvent(new window.Event("pagehide"));
    });
    expect(window.localStorage.getItem(key)).toBeNull();
    slow.unmount();

    const frozen = renderFrame({ guardKey: key });
    sendFrom(frozen.container.querySelector("iframe")!.contentWindow, { type: "reef:ready" });
    clock += 5_000;
    act(() => {
      window.dispatchEvent(new window.Event("pagehide"));
    });
    expect(window.localStorage.getItem(key)).toBe("1");

    // The app takes the preview away itself: the page works again.
    frozen.unmount();
    expect(window.localStorage.getItem(key)).toBeNull();
  } finally {
    performance.now = realNow;
    window.setInterval = realInterval;
    Reflect.deleteProperty(document, "visibilityState");
  }
});

test("existing freeze mark skips loading the frame until Show it anyway is clicked", () => {
  const key = freezeKey("personal", "a2", 1);
  window.localStorage.setItem(key, "1");
  const { container, unmount } = renderFrame({ guardKey: key });

  expect(container.querySelector("iframe")).toBeNull();
  expect(
    screen.getByText("This artifact may have stopped the page from responding last time."),
  ).toBeTruthy();

  // Unmounting while blocked must not clear the existing mark.
  unmount();
  expect(window.localStorage.getItem(key)).toBe("1");

  const second = renderFrame({ guardKey: key });
  expect(second.container.querySelector("iframe")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Show it anyway" }));
  expect(second.container.querySelector("iframe")).not.toBeNull();
});

test("unavailable localStorage leaves the frame behaving normally without throwing", () => {
  const realStorage = Object.getOwnPropertyDescriptor(window, "localStorage");
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    get() {
      throw new Error("storage disabled");
    },
  });
  try {
    const key = freezeKey("personal", "a3", 1);
    const { container, unmount } = renderFrame({ guardKey: key });
    const iframe = container.querySelector("iframe")!;
    const win = iframe.contentWindow!;
    const posted: unknown[] = [];
    win.postMessage = ((data: unknown) => posted.push(data)) as typeof win.postMessage;

    expect(() => sendFrom(win, { type: "reef:ready" })).not.toThrow();
    expect(posted.length).toBe(1);
    expect(() => unmount()).not.toThrow();
  } finally {
    if (realStorage) Object.defineProperty(window, "localStorage", realStorage);
  }
});

test("keepsData uses /frame/data, forwards validated storage calls, and drops stale show answers", async () => {
  const seenCalls: unknown[] = [];
  let resolveSlow!: (v: { ok: true; result: unknown }) => void;
  const storageBridge = (call: unknown) => {
    seenCalls.push(call);
    return new Promise<{ ok: true; result: unknown }>((resolve) => {
      resolveSlow = resolve;
    });
  };
  const { container } = renderFrame({
    keepsData: true,
    dataEnabled: true,
    storageBridge,
  } as Partial<Parameters<typeof ArtifactFrame>[0]>);
  const iframe = container.querySelector("iframe")!;
  expect(iframe.getAttribute("src")).toBe("https://view.reefwith.me/frame/data");

  const posted: unknown[] = [];
  const win = iframe.contentWindow!;
  win.postMessage = ((data: unknown) => {
    posted.push(data);
  }) as typeof win.postMessage;

  sendFrom(win, { type: "reef:ready" });
  expect(posted[0]).toEqual({
    type: "reef:show",
    show: 1,
    kind: "html",
    source: "<h1>Hello</h1>",
    theme: "light",
    data: true,
  });

  // Valid storage call for show 1 reaches bridge; wrong show is ignored.
  sendFrom(win, { type: "reef:storage", show: 99, id: "bad", op: "get", key: "k", shared: false });
  expect(seenCalls.length).toBe(0);

  sendFrom(win, { type: "reef:storage", show: 1, id: "c1", op: "get", key: "k", shared: false });
  expect(seenCalls.length).toBe(1);

  // Theme change bumps show to 2 BEFORE slow call resolves -> stale answer is never sent back!
  act(() => {
    setTheme("dark");
  });
  expect(posted[1]).toEqual({
    type: "reef:show",
    show: 2,
    kind: "html",
    source: "<h1>Hello</h1>",
    theme: "dark",
    data: true,
  });
  resolveSlow({ ok: true, result: { key: "k", value: "v", shared: false } });
  await Promise.resolve();
  await Promise.resolve();
  expect(posted.length).toBe(2);
});
