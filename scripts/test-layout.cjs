if (!process.versions.electron) {
  const { spawnSync } = require("node:child_process");
  delete process.env.ELECTRON_RUN_AS_NODE;
  const result = spawnSync(require("../app/node_modules/electron"), [__filename], { stdio: "inherit" });
  process.exit(result.status ?? 1);
}
const { app, BrowserWindow } = require("electron");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
app.setPath("userData", fs.mkdtempSync(path.join(app.getPath("temp"), "bureau-layout-")));
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
app.whenReady().then(async () => {
  const win = new BrowserWindow({ width: 1320, height: 800, show: false, frame: false, webPreferences: { backgroundThrottling: false } });
  const run = source => win.webContents.executeJavaScript(source);
  for (const lang of ["en", "zh"]) {
    await win.loadFile(path.join(__dirname, "../app/src/renderer/index.html"));
    await run(`offers = ${JSON.stringify(require("../app/src/main/curio.json"))}; start("${lang}")`);
    for (const view of ["interface", "gameplay", "wardrobe", "automation", "compendium", "settings"]) {
      await run(`switchView("${view}"); document.querySelectorAll(".view.active details").forEach(d => d.open = true)`);
      await wait(350);
      const issues = await run(`(() => {
        const problems = [];
        const check = () => {
          for (const el of document.querySelectorAll(".view.active, .view.active .routine-fields, .view.active .routine-fields *")) {
            if (el.clientWidth && el.scrollWidth > el.clientWidth + 2 && el.tagName !== "OPTION")
              problems.push(el.id || el.tagName);
          }
        };
        if (activeView === "automation") {
          for (const option of $("routineMode").options) {
            $("routineMode").value = option.value;
            selectRoutine();
            if (!$("routineHelp").textContent || !option.label) problems.push(option.value);
            if (LANG === "zh" && !ZH[routineHelp[option.value]]) problems.push(option.value);
            check();
          }
          if ($("routineOffer").length !== 19 || !$("routineCost").textContent) problems.push("offers");
        }
        if (activeView === "compendium") {
          kitPins = [];
          for (let i = 0; i < 20; i++) {
            $("kitIndex").selectedIndex = i;
            $("kitLevel").selectedIndex = 19;
            renderKit();
            if (i < 4) $("kitPin").click();
            if (i === 4 && !$("kitPin").disabled) problems.push("team limit");
            if (!$("kitTip").textContent || !$("kitValues").children.length) problems.push(i);
            check();
          }
        }
        if (activeView === "compendium") {
          $("kitTeam").firstChild.click();
          if ($("kitIndex").selectedIndex !== 0) problems.push("team jump");
          $("kitPin").click();
          if ($("kitTeam").children.length !== 3) problems.push("unpin");
          localStorage.removeItem("kitPins");
        }
        if (LANG === "zh") {
          for (const el of document.querySelectorAll(".view.active .routine-fields option, .view.active .routine-fields label span, .view.active .routine-fields p, .view.active .routine-fields button, .view.active #kitValues dd, .view.active #kitValues dt"))
            if (/[a-z]{3}/i.test(el.textContent)) problems.push(el.textContent);
        }
        check();
        return [...new Set(problems)];
      })()`);
      assert.deepEqual(issues, [], lang + " " + view + " " + issues.join(", "));
      console.log("PASS", lang, view);
    }
  }
  await run('setLanguage("zh"); switchView("automation"); document.querySelectorAll("#view-automation details").forEach(d => d.open = true)');
  await wait(850); // Let the entry transforms finish before focusing the checkboxes.
  for (const id of ["hilbertSpendVitality", "coffeeDaily", "coffeeFloor"]) {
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
  // Use the real preload and language buttons with an offline host.
  const { ipcMain } = require("electron");
  const live = new BrowserWindow({ show: false, webPreferences: {
    preload: path.join(__dirname, "../app/src/preload/preload.js"), backgroundThrottling: false,
  } });
  live.webContents.on("console-message", event => console.log(event.message, event.lineNumber));
  const evaluate = source => live.webContents.executeJavaScript(source);
  const ready = () => new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error("Language test timed out")), 10000);
    ipcMain.once("bureau:ready", () => { clearTimeout(timeout); resolve(); });
  });
  const settings = { language: "en" };
  ipcMain.handle("bureau:get-meta", () => ({ settings, offers: require("../app/src/main/curio.json") }));
  ipcMain.handle("bureau:save-settings", (_, patch) => {
    Object.assign(settings, patch);
    if (patch.language) live.webContents.reload();
  });
  ipcMain.handle("markers:legend", () => []);
  ipcMain.handle("session:get", () => null);
  ipcMain.handle("native-mods:get-state", () => null);
  for (const channel of ["coffee:get",
    "combat:get", "hilbert:get", "gambit:get", "routine:get"]) ipcMain.handle(channel, () => ({}));
  await Promise.all([ready(), live.loadFile(path.join(__dirname, "../app/src/renderer/index.html"))]);
  const selection = `[$("routineMode").value, $("routineTarget").value, $("routineOffer").value,
    $("routineQuantity").value, $("kitIndex").selectedIndex, $("kitLevel").value]`;
  for (const [mode, language] of [["craft", "zh"], ["curio", "en"]]) {
    const expected = await evaluate(`
      $("routineMode").value = "${mode}"; selectRoutine();
      $("routineTarget").value = "Test material"; $("routineOffer").selectedIndex = 3;
      $("routineQuantity").value = "7"; $("kitIndex").selectedIndex = 4; $("kitLevel").value = "10";
      ${selection}`);
    await Promise.all([ready(), evaluate(`document.querySelector('[data-lang="${language}"]').click()`)]);
    assert.equal(await evaluate("LANG"), language);
    assert.deepEqual(await evaluate(selection), expected);
    console.log("PASS language reload", mode, "quantity 7, kit level 10");
  }
  await Promise.all([ready(), live.loadFile(path.join(__dirname, "../app/src/renderer/index.html"))]);
  assert.deepEqual(await evaluate('[$("routineMode").value, $("routineQuantity").value, $("kitLevel").value]'), ["rewards", "1", "1"]);
  app.quit();
}).catch(error => { console.error(error); app.exit(1); });
