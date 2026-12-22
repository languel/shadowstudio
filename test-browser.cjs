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
    // Several drawings: pick, change together, copy, move, delete, and undo back to the start.
    const sheet = () => page.evaluate(() => JSON.stringify(D()));
    const before = await sheet();
    const cell = (i) => page.locator("#cells .cell").nth(i);
    await cell(1).click();
    await cell(3).click({ modifiers: ["Shift"] });
    assert.deepEqual(await page.evaluate(() => range()), [1, 3]);
    await page.keyboard.press("3");
    assert.deepEqual(
      await page.evaluate(() => D().slice(0, 5).map((d) => d.hold === 3)),
      [false, true, true, true, false],
    );
    await page.keyboard.press("ControlOrMeta+c");
    await page.keyboard.press("ControlOrMeta+v");
    await page.waitForFunction((c) => D().length === c, n + 3);
    assert.deepEqual(await page.evaluate(() => range()), [4, 6]);
    await page.evaluate(() => moveTo(4, 6, 1));
    assert.deepEqual(await page.evaluate(() => range()), [1, 3]);
    await page.keyboard.press("Delete");
    await page.waitForFunction((c) => D().length === c, n);
    for (let k = 0; k < 4; k++) await page.keyboard.press("ControlOrMeta+z");
    await page.waitForFunction((b) => JSON.stringify(D()) === b, before);
    await page.waitForSelector("#cells .cell img");
    assert.equal(await page.locator("#tocut, .make, #films, button#project").count(), 0);
    await page.click("#shelf .disc.lib");
    await page.click("#undo");
    assert.deepEqual(errors, []);
    console.log("Browser checks passed", n, "drawings");
  } finally {
    await browser.close();
  }
})();
