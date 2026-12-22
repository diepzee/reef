import { setTimeout as sleep } from "node:timers/promises";

/** Reset once. Only readiness is safe to retry. */
export async function resetTestAccount(url: string, token: string, timeout: number, interval = 2000) {
  const base = url.replace(/\/$/, "").replace(/\/mcp$/, "") + "/api/test-account/";
  const started = performance.now();
  const elapsed = () => (performance.now() - started) / 1000;
  const request = async (action: "reset" | "ready") => {
    const response = await fetch(base + action, {
      method: action === "reset" ? "POST" : "GET",
      headers: { Authorization: "Bearer " + token },
      redirect: "error",
      signal: AbortSignal.timeout(60000),
    });
    if (response.status >= 500) throw new Error();
    const body = await response.json();
    if (!body || typeof body !== "object" || Array.isArray(body)) throw new Error();
    if (response.status !== 200)
      return { error: typeof body.error === "string" ? body.error : "server_error" };
    return { body };
  };
  try {
    const report = await request("reset");
    if ("error" in report) return report;
    while (true) {
      const check = await request("ready");
      if ("error" in check) return check;
      if (check.body.ready) break;
      if (elapsed() >= timeout) return { error: "not_ready" };
      await sleep(interval);
    }
    const keys = ["fixture_version", "engrams", "files", "services", "reef_version"];
    return {
      reset: true,
      ...Object.fromEntries(keys.map((k) => [k, report.body[k] ?? null])),
      seconds: Math.round(elapsed() * 10) / 10,
    };
  } catch {
    return { error: "server_error" };
  }
}
