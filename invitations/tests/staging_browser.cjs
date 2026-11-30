const { chromium } = require(process.env.CRA2_PLAYWRIGHT_MODULE || "playwright");
const assert = require("node:assert/strict");

async function rehearse(page) {
  await page.getByRole("link", {name:"Request access", exact:true}).click();
  assert.equal(new URL(page.url()).pathname, "/request-access");
  await page.getByRole("heading", {name:"Request access"}).waitFor();
  await page.getByText("recipient@example.test").waitFor();
  assert.equal(await page.locator(".wrap").evaluate(node => getComputedStyle(node).display), "grid");
  await page.getByRole("button", {name:"Submit synthetic request"}).click();
  await page.getByText("Request status: requested").waitFor();
  await page.getByRole("button", {name:"Approve synthetic request"}).click();
  await page.getByText("Synthetic deliveries: 0").waitFor();
  await page.getByRole("button", {name:"Send synthetic invitation"}).click();
  await page.getByText("Synthetic deliveries: 1").waitFor();
  await page.getByText("Real deliveries: 0 · External grants: 0").waitFor();
  const code = await page.locator("code").textContent();
  await page.getByLabel("Simulated actor").selectOption({ label: "Other applicant" });
  await page.getByLabel("Invitation code").fill(code);
  const rejection = page.waitForResponse(response => response.url().endsWith("/redeem"));
  await page.getByRole("button", {name:"Redeem synthetic invitation"}).click();
  assert.equal((await rejection).status(), 409);
  await page.goBack();
  await page.getByLabel("Simulated actor").selectOption({ label: "Recipient" });
  await page.getByLabel("Invitation code").fill(code);
  await page.getByRole("button", {name:"Redeem synthetic invitation"}).click();
  await page.getByRole("link", {name:"Check simulated recipient access"}).click();
  await page.getByRole("heading", {name:"Simulated recipient access granted"}).waitFor();
  await page.getByRole("link", {name:"Return to rehearsal"}).click();
  await page.getByRole("button", {name:"Revoke synthetic access"}).click();
  await page.getByRole("link", {name:"Check simulated recipient access"}).click();
  await page.getByRole("heading", {name:"Simulated recipient access denied"}).waitFor();
  await page.getByRole("link", {name:"Return to rehearsal"}).click();
  await page.getByText("Real deliveries: 0 · External grants: 0").waitFor();
}

async function main() {
  const origin = new URL(process.argv[2]);
  assert.equal(origin.hostname, "127.0.0.1");
  assert.equal(origin.protocol, "https:");
  const browser = await chromium.launch({
    channel: "chrome",
    args: ["--disable-background-networking", "--no-proxy-server",
      `--host-resolver-rules=MAP accounts.google.com 127.0.0.1:${origin.port}, MAP * ~NOTFOUND, EXCLUDE 127.0.0.1`],
  });
  try {
    const context = await browser.newContext({ignoreHTTPSErrors:true, serviceWorkers:"block"});
    const allowed = new Set([origin.origin,"https://accounts.google.com"]);
    await context.route("**/*", route => allowed.has(new URL(route.request().url()).origin)
      ? route.continue() : route.abort());
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    assert.equal((await page.goto(origin.origin+"/owner")).status(),403);
    await page.goto(origin.origin);
    if (process.argv[3] === "--rehearsal") {
      await page.getByRole("link", {name:"Request access", exact:true}).click();
      assert.equal(new URL(page.url()).pathname, "/request-access");
      await page.getByRole("heading", {name:"Request access"}).waitFor();
      assert.equal(await page.getByRole("button", {name:"Submit synthetic request"}).count(), 0);
    }
    await page.getByRole("button",{name:"Sign in with Google"}).click();
    assert.equal(new URL(page.url()).origin,"https://accounts.google.com");
    await page.getByRole("link",{name:"Continue as test owner"}).click();
    await page.getByRole("heading",{name:"Enrolled owner verified"}).waitFor();
    assert.equal((await page.goto(origin.origin+"/owner")).status(),200);
    await page.goto(origin.origin);
    if (process.argv[3] === "--rehearsal") {
      await rehearse(page);
      await page.goto(origin.origin);
    }
    await page.getByText("End identity session").click();
    assert.equal((await page.goto(origin.origin+"/owner")).status(),403);
  } finally {
    await browser.close();
  }
}

main().catch(error => {console.error(error.message); process.exitCode=1;});
