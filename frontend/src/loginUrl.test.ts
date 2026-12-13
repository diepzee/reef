/**
 * Where a signed-out visitor is sent to sign in.
 *
 * An invitation link is an ordinary app address, so the thing that makes it
 * "land in the space" is simply this: signing in brings a person back to
 * the page they opened. Nothing else travels with them — above all no
 * address to fill in on the sign-in page.
 */

import { expect, test } from "bun:test";

import { loginUrl } from "./loginUrl";

/** A location with the parts a browser has. */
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

test("a space invitation returns to the invitation", () => {
  expect(loginUrl(at("/app/invited/0b9c1a4e-6d1f-4a57-9a43-2f1f6f3f9d10"))).toBe(
    "/api/auth/login?return_to=%2Fapp%2Finvited%2F0b9c1a4e-6d1f-4a57-9a43-2f1f6f3f9d10",
  );
});

test("nothing in the fragment reaches the sign-in address", () => {
  // An address here would be logged with the request, and would let a link
  // fill in somebody else's address on the sign-in page.
  expect(loginUrl(at("/app", "", "#email=nora@example.com"))).toBe("/api/auth/login");
  expect(loginUrl(at("/app/s/team", "", "#email=nora@example.com"))).toBe(
    "/api/auth/login?return_to=%2Fapp%2Fs%2Fteam",
  );
});
