/**
 * The post-logout landing page. Deliberately outside AppShell: it must not
 * fetch `/api/me`, whose 401 handling would bounce straight back into
 * `/api/auth/login` and undo the sign-out.
 */

import { useLocation } from "react-router-dom";

import { FrondGlyph } from "../components/ReefMark";

export default function SignedOut() {
  const location = useLocation();
  const params = new URLSearchParams(location.search);
  const deleted = params.get("deleted") === "1";
  const signIn = new URLSearchParams({ reauth: "1" });
  const returnTo = params.get("return_to");
  if (returnTo) signIn.set("return_to", returnTo);

  return (
    <main className="signed-out">
      <div className="lockup-c" aria-label="reef">
        <FrondGlyph color="var(--ink)" accent="var(--accent)" size={22} />
        <span>reef</span>
      </div>
      <h1>{deleted ? "Your data was deleted" : "Signed out"}</h1>
      <p>
        {deleted
          ? "Your reef account and private data are gone. Shared spaces remain with their other members."
          : "Your session has ended on this device."}
      </p>
      <a className="button" href={deleted ? "/" : `/api/auth/login?${signIn}`}>
        {deleted ? "Return home" : "Sign in"}
      </a>
    </main>
  );
}
