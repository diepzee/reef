/**
 * The sign-in address for somebody the app found signed out.
 *
 * Its own module, apart from `api.ts`, so tests can reach it: nearly every
 * view test replaces `api.ts` for the whole `bun test` run.
 */

/**
 * Build the sign-in address for somebody who was on `location`.
 *
 * `return_to` is the page to come back to after signing in; the server
 * accepts only a path inside the app and falls back to the app's home.
 * `login_hint` comes from an invitation link's `#email=` fragment and only
 * fills in the address on the sign-in page. Neither grants anything: what a
 * person may see is decided by the address they actually sign in with.
 *
 * :param location: where the person is now
 * :returns: the login route, with the two parameters when they apply
 */
export function loginUrl(
  location: Pick<Location, "pathname" | "search" | "hash">,
): string {
  const params = new URLSearchParams();
  const path = location.pathname + location.search;
  if (path !== "/app" && path !== "/app/") params.set("return_to", path);
  const hint = new URLSearchParams(location.hash.replace(/^#/, "")).get("email");
  if (hint) params.set("login_hint", hint);
  const query = params.toString();
  return query ? `/api/auth/login?${query}` : "/api/auth/login";
}
