/**
 * Where an invitation link lands, for the invited person and for anyone else.
 *
 * The invited person is taken to the space under their own name for it.
 * Anybody else is told the invitation is for another address — and nothing
 * more, because this page is never told anything more: the server answers
 * "not found" for a space the reader is not in, exactly as for one that
 * does not exist.
 */

import { afterEach, beforeEach, expect, mock, test } from "bun:test";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { MeContext } from "../useMe";

const SPACE_ID = "0b9c1a4e-6d1f-4a57-9a43-2f1f6f3f9d10";

const ME = {
  person_id: "11111111-1111-4111-8111-111111111111",
  email: "other@example.com",
  display_name: "Other",
  avatar: null,
  view_origin: null,
};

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

let asked: string[] = [];
let navigated: Array<{ to: string; replace?: boolean }> = [];
let answer: () => unknown = () => ({ space: "trip" });

// Every mock of `../api` must present its whole surface — see the note in
// src/views/NewEngram.test.tsx.
mock.module("../api", () => ({
  ApiError: FakeApiError,
  apiGet: (path: string) => {
    asked.push(path);
    try {
      return Promise.resolve(answer());
    } catch (error) {
      return Promise.reject(error);
    }
  },
  apiSend: () => Promise.resolve({}),
  apiDownload: () => Promise.resolve(),
}));

// Mocked rather than left to the router: another test file's mock of
// `useNavigate` stays in place for the whole `bun test` run, so a real
// navigation cannot be relied on here.
mock.module("react-router-dom", () => ({
  ...require("react-router-dom"),
  useNavigate: () => (to: string, options?: { replace?: boolean }) =>
    navigated.push({ to, replace: options?.replace }),
}));

const { default: Invited } = await import("./Invited");

/** Open the invitation link, as the signed-in person. */
function open(hash = "") {
  return render(
    <MeContext.Provider value={{ me: ME as never, setAvatar: () => {} }}>
      <MemoryRouter initialEntries={[`/invited/${SPACE_ID}${hash}`]}>
        <Routes>
          <Route path="/invited/:spaceId" element={<Invited />} />
        </Routes>
      </MemoryRouter>
    </MeContext.Provider>,
  );
}

beforeEach(() => {
  asked = [];
  navigated = [];
  answer = () => ({ space: "trip" });
});

afterEach(cleanup);

test("the invited person lands in the space", async () => {
  open();
  await waitFor(() => expect(navigated).toEqual([{ to: "/s/trip", replace: true }]));
  expect(asked).toEqual([`/api/invited/${SPACE_ID}`]);
});

test("they land under their own name for it, whatever that is", async () => {
  answer = () => ({ space: "trip 2" });
  open();
  await waitFor(() =>
    expect(navigated).toEqual([{ to: "/s/trip%202", replace: true }]),
  );
});

test("another address is told so, and shown which one they are using", async () => {
  answer = () => {
    throw new FakeApiError(404, "not_found");
  };
  open();
  await waitFor(() =>
    expect(screen.getByText("This invitation is for another address")).toBeDefined(),
  );
  expect(screen.getByText("other@example.com")).toBeDefined();
  expect(navigated).toEqual([]);
});

test("the refusal shows nothing about the space", async () => {
  answer = () => {
    throw new FakeApiError(404, "not_found");
  };
  const { container } = open();
  await waitFor(() =>
    expect(screen.getByText("This invitation is for another address")).toBeDefined(),
  );
  expect(container.textContent).not.toContain("trip");
  expect(container.textContent).not.toContain(SPACE_ID);
});

test("a signed-out visitor sees no refusal while sign-in takes over", async () => {
  answer = () => {
    throw new FakeApiError(401, "unauthenticated");
  };
  open();
  await Promise.resolve();
  expect(screen.queryByText("This invitation is for another address")).toBeNull();
  expect(screen.getByText("Opening your invitation…")).toBeDefined();
  expect(navigated).toEqual([]);
});

test("a server error is not mistaken for somebody else's invitation", async () => {
  answer = () => {
    throw new FakeApiError(500, "error");
  };
  open();
  await waitFor(() =>
    expect(screen.getByText("Could not open this invitation")).toBeDefined(),
  );
  expect(screen.queryByText("This invitation is for another address")).toBeNull();
  expect(navigated).toEqual([]);
});

test("a dropped connection gets the same neutral state, and a retry", async () => {
  answer = () => {
    throw new TypeError("Failed to fetch");
  };
  open();
  await waitFor(() =>
    expect(screen.getByText("Could not open this invitation")).toBeDefined(),
  );
  expect(screen.queryByText("This invitation is for another address")).toBeNull();

  answer = () => ({ space: "trip" });
  fireEvent.click(screen.getByText("Try again"));
  await waitFor(() => expect(navigated).toEqual([{ to: "/s/trip", replace: true }]));
  expect(asked.length).toBeGreaterThan(1);
});
