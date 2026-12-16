const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const page = await browser.newPage({
      viewport: { width: 1440, height: 900 },
    });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("response", (r) => {
      if (r.status() >= 400) errors.push(r.url());
    });
    await page.goto(process.argv[2] || "http://127.0.0.1:8937/");
    await page.waitForSelector("#cells .cell");
    const count = () => page.locator("#cells .cell").count();
    const n = await count();
    assert(n > 1);
    assert(
      await page.evaluate(
        () =>
          Object.keys(S.rig).length > 0 &&
          document.querySelector("#view").toDataURL().length > 10000,
      ),
    );
    await page.click("#shoot");
    assert.equal(await count(), n + 1);
    await page.click("#undo");
    assert.equal(await count(), n);
    await page.click("#ib");
    assert.equal(await count(), n + 3);
    await page.click("#undo");
    await page.click("#play");
    await page.waitForFunction(() => S.playAt > 0);
    await page.click("#play");
    await page.fill("#note", "Browser check");
    await page.press("#note", "Enter");
    await page.reload();
    await page.waitForSelector("#cells .cell");
    assert(
      await page.evaluate(() => D().some((d) => d.note === "Browser check")),
    );
    await page.click("#shelf .disc.lib");
    await page.click("#undo");
    assert.deepEqual(errors, []);
    console.log("Browser checks passed", n, "drawings");
  } finally {
    await browser.close();
  }
})();
