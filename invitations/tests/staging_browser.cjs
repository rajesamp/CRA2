const { chromium } = require(process.env.CRA2_PLAYWRIGHT_MODULE || "playwright");
const assert = require("node:assert/strict");
const { performance } = require("node:perf_hooks");

async function runIntake(browser, origin) {
  async function context(owner = false) {
    const ctx = await browser.newContext({
      ignoreHTTPSErrors: true,
      serviceWorkers: "block",
      extraHTTPHeaders: owner ? {"x-fixture-owner": "true"} : {},
    });
    await ctx.route("**/*", route => new URL(route.request().url()).origin === origin.origin
      ? route.continue() : route.abort());
    return ctx;
  }
  const ownerContext = await context(true);
  const applicantContext = await context();
  try {
    const owner = await ownerContext.newPage();
    const applicant = await applicantContext.newPage();
    owner.setDefaultTimeout(8000);
    applicant.setDefaultTimeout(8000);
    const pairs = 6;
    const samples = {with_link: [], control: []};
    for (let i = 0; i < pairs; i++) {
      for (const show of (i % 2 ? [true, false] : [false, true])) {
        await owner.goto(origin.origin + "/start?request_access=" + show, {waitUntil: "domcontentloaded"});
        assert.equal(await owner.getByRole("link", {name: "Request access"}).count(), show ? 1 : 0);
        const began = performance.now();
        await owner.getByRole("link", {name: "Sign in with Google", exact: true}).click();
        const start = owner.waitForResponse(response =>
          new URL(response.url()).pathname === "/auth/start" && response.request().method() === "POST");
        await owner.getByRole("button", {name: "Sign in with Google", exact: true}).click();
        const response = await start;
        assert.equal(response.status(), 303, "owner sign-in POST origin was " + response.request().headers().origin);
        await owner.getByRole("heading", {name: "Google sign-in fixture"}).waitFor();
        samples[show ? "with_link" : "control"].push(Math.round(performance.now() - began));
      }
    }
    await owner.getByRole("link", {name: "Continue as test owner"}).click();
    await owner.getByRole("heading", {name: "Enrolled owner verified"}).waitFor();
    await owner.getByRole("link", {name: "Owner review"}).click();
    assert.equal(await owner.getByRole("button", {name: "Approve", exact: true}).count(), 0);

    assert.equal((await applicant.goto(origin.origin + "/review")).status(), 403);
    await applicant.goto(origin.origin + "/start");
    await applicant.getByRole("link", {name: "Request access"}).click();
    assert.equal(await applicant.getByRole("button", {name: "Submit request"}).count(), 0);
    await applicant.getByRole("button", {name: "Sign in with Google"}).click();
    await applicant.getByRole("link", {name: "Continue as test applicant"}).click();
    const confirmation = applicant.getByRole("button", {name: "Submit request"});
    await confirmation.waitFor();
    await owner.reload();
    assert.equal(await owner.getByRole("button", {name: "Approve", exact: true}).count(), 0);
    await confirmation.click();
    await applicant.getByRole("heading", {name: "Request received"}).waitFor();
    assert.equal((await applicant.goto(origin.origin + "/review")).status(), 403);
    await owner.reload();
    const approve = owner.getByRole("button", {name: "Approve", exact: true});
    assert.equal(await approve.count(), 1);
    await approve.click();
    await owner.getByText("applicant@example.test · approved").waitFor();
    console.log(JSON.stringify({unit: "ms", n: pairs, scope: "headless loopback Chrome with signed fixture", ...samples}));
  } finally {
    await applicantContext.close();
    await ownerContext.close();
  }
}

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
    if (process.argv[3] === "--intake") {
      await runIntake(browser, origin);
      return;
    }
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
