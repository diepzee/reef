/** Run outside the view suite's process-global API module mocks. */
import assert from "node:assert/strict";
import { apiGet, apiSend, ApiError } from "../src/api";
let now = 100000;
Date.now = () => now;
let calls = 0;
globalThis.fetch = (async () => {
  calls++;
  return calls === 1 ? new Response(JSON.stringify({error:"rate_limited",detail:"Try later"}), {status:429,headers:{"Retry-After":"12"}})
    : new Response(JSON.stringify({ok:true}));
}) as unknown as typeof fetch;
await assert.rejects(apiGet("/api/workload-test"), ApiError);
for (let i=0; i<3; i++) {
  now += 3000;
  await assert.rejects(apiGet("/api/workload-test"), {retryAfter:12});
}
assert.equal(calls,1);
now += 3000;
assert.deepEqual(await apiGet("/api/workload-test"),{ok:true});
assert.equal(calls,2);
globalThis.fetch = (async () => {calls++;return new Response(JSON.stringify({error:"rate_limited"}),{status:429,headers:{"Retry-After":"60"}});}) as unknown as typeof fetch;
await assert.rejects(apiSend("POST","/api/workload-write",{}),{retryAfter:60});
assert.equal(calls,3);
console.log("cooldown and no write replay verified");
