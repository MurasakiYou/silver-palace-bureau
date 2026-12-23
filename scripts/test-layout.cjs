const { app, BrowserWindow } = require("electron");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
app.setPath("userData", fs.mkdtempSync(path.join(app.getPath("temp"), "bureau-layout-")));
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
app.whenReady().then(async () => {
  const win = new BrowserWindow({ width: 1320, height: 800, show: false, frame: false, webPreferences: { backgroundThrottling: false } });
  const run = source => win.webContents.executeJavaScript(source);
  await win.loadFile(path.join(__dirname, "../app/src/renderer/index.html"));
  await run('setLanguage("zh"); switchView("automation"); document.querySelectorAll("#view-automation details").forEach(d => d.open = true)');
  await wait(850); // Let the entry transforms finish before focusing the checkboxes.
  for (const id of ["hilbertSpendVitality", "gambitClaim", "coffeeDaily", "coffeeFloor"]) {
    const [x, y] = await run(`(() => {
      const input = document.getElementById("${id}");
      input.disabled = false;
      const main = document.querySelector("main"), label = input.closest("label");
      main.scrollTop += label.getBoundingClientRect().top - 400;
      const row = label.getBoundingClientRect();
      return [Math.round(row.right - 25), Math.round(row.y + row.height / 2)];
    })()`);
    for (const type of ["mouseDown", "mouseUp"]) win.webContents.sendInputEvent({ type, x, y, button: "left", clickCount: 1 });
    await wait(180);
    assert.equal(await run("document.activeElement.id"), id);
    assert.equal(await run("backdrop.scrollTop"), 0);
    assert.ok(Math.abs(await run("drawer.getBoundingClientRect().top")) <= 1);
    console.log("PASS", id);
  }
  app.quit();
}).catch(error => { console.error(error); app.exit(1); });
