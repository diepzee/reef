/** Optional real-backend synthetic journey. No routes are mocked. */
import { chromium } from "@playwright/test";
const input = JSON.parse(await Bun.stdin.text());
const browser = await chromium.launch({headless: true, ...(process.env.REEF_TEST_CHROME ? {executablePath: process.env.REEF_TEST_CHROME} : {})});
const context = await browser.newContext();
const base = input.origin;
await context.addCookies([{name: "reef_session", value: input.cookie, url: base, httpOnly: true, sameSite: "Lax"}]);
const page = await context.newPage();
const failed: {path:string,status:number}[] = [];
page.on("response", response => { if(response.url().includes("/api/") && response.status() >= 400) failed.push({path:new URL(response.url()).pathname,status:response.status()}); });
try {
  await page.goto(`${base}/app`);
  await page.getByRole("navigation", {name:"Add to Reef"}).getByRole("link", {name:"Add files"}).click();
  await page.getByRole("combobox", {name:"Space"}).selectOption("personal");
  const choose = page.waitForEvent("filechooser");
  await page.getByRole("button", {name:"Choose files", exact:true}).click();
  await (await choose).setFiles({name:"workload-synthetic.txt",mimeType:"text/plain",buffer:Buffer.from("Violet lantern returns to shelf seven.")});
  await page.getByRole("button", {name:"Add 1 file"}).click();
  await page.getByRole("heading", {name:/1 file added/}).waitFor();
  // Pending extraction causes the actual three-second polling path.
  await page.waitForTimeout(6500);
  await page.getByRole("link", {name:"back to Home", exact:true}).click();
  await page.goto(`${base}/app/?list=all`);
  await page.getByRole("button", {name:/workload-synthetic.txt/}).first().click();
  await page.getByRole("complementary", {name:"Preview of workload-synthetic.txt"}).waitFor();
  await page.getByRole("button", {name:"Close preview"}).click();
  await page.goto(`${base}/app/connect?entry=home`);
  await page.getByRole("heading", {name:"Get started with reef"}).waitFor();
  await page.waitForTimeout(8500); // Actual four-second Connect polling.
  const second=await context.newPage();
  await second.goto(`${base}/app`);
  await second.getByRole("navigation", {name:"Add to Reef"}).waitFor();
  await page.screenshot({path:input.screenshot});
  if(failed.length) throw new Error(JSON.stringify(failed));
  console.log(JSON.stringify({journey:"Home/AddFiles/pending polling/preview/Connect/second tab",api_errors:failed,real_backend:true}));
} finally { await browser.close(); }
