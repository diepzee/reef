/**
 * Where a signed-out visitor is sent to sign in.
 *
 * An invitation link is an ordinary app address, so the thing that makes it
 * "land in the space" is simply this: signing in brings a person back to
 * the page they opened. The address in the link's fragment is only a hint
 * for the sign-in page.
 */

import { expect, test } from "bun:test";

import { loginUrl } from "./loginUrl";

/** A location with just the parts `loginUrl` reads. */
function at(pathname: string, search = "", hash = "") {
  return { pathname, search, hash };
}

test("the app home needs no return path", () => {
  expect(loginUrl(at("/app"))).toBe("/api/auth/login");
  expect(loginUrl(at("/app/"))).toBe("/api/auth/login");
});

test("any other page is where sign-in comes back to", () => {
  expect(loginUrl(at("/app/s/team", "?tab=files"))).toBe(
    "/api/auth/login?return_to=%2Fapp%2Fs%2Fteam%3Ftab%3Dfiles",
  );
});

test("a space invitation returns to the space and hints the address", () => {
  const url = loginUrl(
    at("/app/invited/0b9c1a4e-6d1f-4a57-9a43-2f1f6f3f9d10", "", "#email=nora@example.com"),
  );
  const params = new URL(url, "http://localhost").searchParams;
  expect(params.get("return_to")).toBe(
    "/app/invited/0b9c1a4e-6d1f-4a57-9a43-2f1f6f3f9d10",
  );
  expect(params.get("login_hint")).toBe("nora@example.com");
});

test("an invitation to reef itself only hints the address", () => {
  expect(loginUrl(at("/app", "", "#email=nora@example.com"))).toBe(
    "/api/auth/login?login_hint=nora%40example.com",
  );
});

test("a plus sign in the address survives the trip", () => {
  const url = loginUrl(at("/app", "", "#email=a%2Bb@example.com"));
  expect(new URL(url, "http://localhost").searchParams.get("login_hint")).toBe(
    "a+b@example.com",
  );
});

test("the fragment never ends up in the return path", () => {
  const url = loginUrl(at("/app/s/team", "", "#email=nora@example.com"));
  expect(new URL(url, "http://localhost").searchParams.get("return_to")).toBe(
    "/app/s/team",
  );
});

test("an unrelated fragment is not mistaken for a hint", () => {
  expect(loginUrl(at("/app/s/team/engram/a.md", "", "#heading"))).toBe(
    "/api/auth/login?return_to=%2Fapp%2Fs%2Fteam%2Fengram%2Fa.md",
  );
});
