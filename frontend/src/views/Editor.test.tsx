/**
 * Saving an engram, and what happens when someone else saved it first.
 *
 * The conflict path is the one worth pinning: a 409 must never cost the
 * author their typing. The contract is that the draft is left exactly as
 * written, the latest saved body appears alongside it for comparison, and
 * the expected version advances so the *next* save applies cleanly. Every
 * one of those is silent if it breaks — the save would simply start
 * discarding work — so none of it is checkable without rendering.
 */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { wholeApi } from "../testApi";
import { bodyEditor, writeBody } from "../testEditor";

class FakeApiError extends Error {
  status: number;
  code: string;
  detail?: string;
  constructor(status: number, code: string, detail?: string) {
    super(detail ? `${code}: ${detail}` : code);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

let sent: Array<{ method: string; path: string; body?: unknown }> = [];
let saveResponse: () => unknown = () => ({});
let getResponse: () => unknown = () => ({
  title: "Packing",
  tags: [],
  body: "their text",
  version: 7,
});
let navigated: string[] = [];

mock.module("../api", () => ({
  ...wholeApi,
  ApiError: FakeApiError,
  apiGet: (path: string) => {
    sent.push({ method: "GET", path });
    return Promise.resolve(getResponse());
  },
  apiSend: (method: string, path: string, body?: unknown) => {
    sent.push({ method, path, body });
    return Promise.resolve(saveResponse());
  },
  apiDownload: () => Promise.resolve(),
}));

mock.module("../IndexProvider", () => ({
  useIndex: () => ({ index: null, refresh: () => Promise.resolve() }),
}));

mock.module("react-router-dom", () => ({
  ...require("react-router-dom"),
  useNavigate: () => (to: string) => navigated.push(to),
}));

const { EngramEditor } = await import("./Editor");

function renderEditor(version: number | null = 3, path = "packing.md", space = "trip") {
  render(
    <MemoryRouter>
      <EngramEditor
        space={space}
        path={path}
        mode="edit"
        initialTitle="Packing"
        initialTags={["gear"]}
        initialBody="my text"
        initialVersion={version}
      />
    </MemoryRouter>,
  );
}

/** The most recent PUT the editor made. */
function lastSave() {
  return [...sent].reverse().find((call) => call.method === "PUT");
}

beforeEach(() => {
  sent = [];
  navigated = [];
  saveResponse = () => ({});
  getResponse = () => ({
    title: "Packing",
    tags: [],
    body: "their text",
    version: 7,
  });
});

test("save, conflict reload and navigation preserve the literal resource", async () => {
  const space = "ploeg één?#";
  const path = "folder/vraag?#:%2F.md";
  renderEditor(3, path, space);
  saveResponse = () => { throw new FakeApiError(409, "conflict"); };
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(sent.some((call) => call.method === "GET")).toBe(true));
  saveResponse = () => ({});
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(navigated).toHaveLength(1));
  for (const call of sent) {
    const url = new URL(call.path, "http://localhost");
    expect(decodeURIComponent(url.pathname)).toBe(`/api/engrams/${space}/${path}`);
    expect(url.search).toBe("");
    expect(url.hash).toBe("");
  }
  const url = new URL(navigated[0]!, "http://localhost");
  expect(decodeURIComponent(url.pathname)).toBe(`/s/${space}/engram/${path}`);
  expect(url.search).toBe("");
  expect(url.hash).toBe("");
});

afterEach(cleanup);

test("saving sends the draft with the version it started from", async () => {
  renderEditor(3);
  await writeBody("my edit");
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(navigated).toEqual(["/s/trip/engram/packing.md"]));
  expect(lastSave()!.body).toMatchObject({
    body: "my edit",
    title: "Packing",
    expected_version: 3,
  });
});

test("what is written while a save runs is saved too", async () => {
  let finish: (saved: unknown) => void = () => {};
  let saves = 0;
  saveResponse = () => {
    saves += 1;
    return saves === 1 ? new Promise((done) => { finish = done; }) : { version: 5 };
  };
  renderEditor(3);
  await writeBody("first");
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(saves).toBe(1));
  await writeBody("first and more");
  fireEvent.change(screen.getByLabelText("Tags"), { target: { value: "late" } });
  finish({ version: 4 });
  await waitFor(() => expect(navigated).toEqual(["/s/trip/engram/packing.md"]));
  expect(saves).toBe(2);
  expect(lastSave()!.body).toMatchObject({ body: "first and more", expected_version: 4 });
  expect((lastSave()!.body as { tags: string[] }).tags).toContain("late");
});

test("a second save that fails keeps the text and the new version", async () => {
  let finish: (saved: unknown) => void = () => {};
  let saves = 0;
  saveResponse = () => {
    saves += 1;
    if (saves === 1) return new Promise((done) => { finish = done; });
    if (saves === 2) throw new FakeApiError(500, "error", "try again");
    return { version: 5 };
  };
  renderEditor(null);
  await writeBody("first");
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(saves).toBe(1));
  await writeBody("first and more");
  finish({ version: 1 });
  await waitFor(() => expect(screen.getByText("try again")).toBeDefined());
  expect(navigated).toEqual([]);
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(navigated).toHaveLength(1));
  expect(lastSave()!.body).toMatchObject({ body: "first and more", expected_version: 1 });
});

test("tags are split and trimmed, and blanks dropped", async () => {
  renderEditor();
  fireEvent.change(screen.getByLabelText("Tags"), {
    target: { value: " gear , , packing " },
  });
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(lastSave()).toBeDefined());
  expect(lastSave()!.body).toMatchObject({ tags: ["gear", "packing"] });
});

test("tags render as removable chips and can be added with Enter", async () => {
  renderEditor();
  expect(screen.getByText("gear")).toBeDefined();
  const input = screen.getByLabelText("Tags");
  fireEvent.change(input, { target: { value: "winter" } });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(screen.getByText("winter")).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Remove tag gear" }));
  expect(screen.queryByText("gear")).toBeNull();
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(lastSave()).toBeDefined());
  expect(lastSave()!.body).toMatchObject({ tags: ["winter"] });
});

test("a conflict keeps the author's text and shows theirs beside it", async () => {
  // The whole point: losing the draft here would lose real writing.
  saveResponse = () => {
    throw new FakeApiError(409, "version_conflict");
  };
  renderEditor(3);
  await writeBody("my unsaved paragraph");
  fireEvent.click(screen.getByText("Save"));

  await waitFor(() => expect(screen.getByText(/Someone saved this engram/)).toBeDefined());
  expect((await bodyEditor()).state.doc.toString()).toBe("my unsaved paragraph");
  expect(screen.getByText(/now v7/)).toBeDefined();
  // Their version is shown for comparison, not merged in.
  expect(screen.getByText("their text")).toBeDefined();
  expect(navigated).toEqual([]);
});

test("after a conflict the next save carries the new version", async () => {
  // Without this the author is stuck: every retry conflicts again.
  let attempt = 0;
  saveResponse = () => {
    attempt += 1;
    if (attempt === 1) throw new FakeApiError(409, "version_conflict");
    return {};
  };
  renderEditor(3);
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(screen.getByText(/Someone saved this engram/)).toBeDefined());

  fireEvent.click(screen.getByText("Save"));
  await waitFor(() => expect(navigated).toEqual(["/s/trip/engram/packing.md"]));
  expect(lastSave()!.body).toMatchObject({ expected_version: 7 });
});

test("a conflict whose latest version cannot be fetched says so", async () => {
  saveResponse = () => {
    throw new FakeApiError(409, "version_conflict");
  };
  getResponse = () => {
    throw new Error("offline");
  };
  renderEditor();
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() =>
    expect(
      screen.getByText(/latest version could not be fetched/),
    ).toBeDefined(),
  );
});

test("a refusal that is not a conflict is shown with its reason", async () => {
  saveResponse = () => {
    throw new FakeApiError(400, "engram_too_large", "an engram may be at most 200000 characters");
  };
  renderEditor();
  fireEvent.click(screen.getByText("Save"));
  await waitFor(() =>
    expect(
      screen.getByText("an engram may be at most 200000 characters"),
    ).toBeDefined(),
  );
});

test("a link opens in a new tab with Ctrl, so the draft survives", async () => {
  const opened: unknown[][] = [];
  const original = window.open;
  window.open = ((...args: unknown[]) => {
    opened.push(args);
    return null;
  }) as typeof window.open;
  try {
    renderEditor();
    await writeBody("See [[family:plan.md]].");
    const link = screen.getByTitle("family:plan.md");
    expect(link.textContent).toBe("family plan");
    fireEvent.mouseDown(link, { ctrlKey: true });
    expect(opened).toEqual([["/app/s/family/engram/plan.md", "_blank", "noopener"]]);
    expect(navigated).toEqual([]);
    expect((await bodyEditor()).state.doc.toString()).toBe("See [[family:plan.md]].");
  } finally {
    window.open = original;
  }
});

test("a link that could run code is not followed", async () => {
  const opened: unknown[] = [];
  const original = window.open;
  window.open = ((url: unknown) => { opened.push(url); return null; }) as typeof window.open;
  try {
    renderEditor();
    await writeBody("[here](javascript:alert(1))");
    fireEvent.mouseDown(screen.getByText("here"), { ctrlKey: true });
    expect(opened).toEqual([]);
  } finally {
    window.open = original;
  }
});

test("an engram that cannot be linked is not offered", async () => {
  const { writeLink } = await import("../liveEditor");
  const offer = (path: string, space = "trip") => writeLink({ space, path, title: "" }, "trip");
  expect(offer("folder/plan.md")).toBe("folder/plan.md");
  expect(offer("plan.md", "family")).toBe("family:plan.md");
  for (const path of ["a#b.md", "a|b.md", "a]].md", "a:b.md", "no-ending"]) expect(offer(path)).toBeNull();
});
