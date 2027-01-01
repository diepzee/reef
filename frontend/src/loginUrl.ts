/**
 * The sign-in address for somebody the app found signed out.
 *
 * Its own module, apart from `api.ts`, so tests can reach it: nearly every
 * view test replaces `api.ts` for the whole `bun test` run.
 */

import { activationReturnPath } from "./activationEntry";

/**
 * Build the sign-in address for somebody who was on `location`.
 *
 * `return_to` is the page to come back to after signing in; the server
 * accepts only a path inside the app and falls back to the app's home. It
 * grants nothing: what a person may see is decided by the address they
 * actually sign in with. The URL fragment is never read or passed on.
 *
 * :param location: where the person is now
 * :returns: the login route, with the return path when there is one
 */
export function loginUrl(location: Pick<Location, "pathname" | "search">): string {
  const path = activationReturnPath(location);
  if (path === "/app" || path === "/app/") return "/api/auth/login";
  return `/api/auth/login?${new URLSearchParams({ return_to: path })}`;
}
