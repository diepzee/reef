import { expect, test } from "bun:test";

test("GET polling honors Retry-After locally, then resumes without replaying writes", async () => {
  // Bun module mocks persist across files and may canonicalize import queries.
  // A fresh process imports production api.ts and executes every assertion.
  const child = Bun.spawn([process.execPath, "run", new URL("../e2e/api-workload.check.ts", import.meta.url).pathname], {stdout:"pipe",stderr:"pipe"});
  const [code, stdout, stderr] = await Promise.all([child.exited, new Response(child.stdout).text(), new Response(child.stderr).text()]);
  expect(code, stderr).toBe(0);
  expect(stdout).toContain("cooldown and no write replay verified");
});
