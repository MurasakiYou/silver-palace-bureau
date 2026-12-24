const test = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { offer, download } = require("../src/main/updater");
const hash = crypto.createHash("sha256").update("test").digest("hex");
const release = { tag_name:"v1.10.0", assets:["Setup.exe","portable.zip"].map(suffix => ({
  name:"Silver-Palace-Bureau-" + suffix, size:4, digest:"sha256:" + hash, browser_download_url:"https://example.org"
})) };
test("only stable installer upgrades from this repository", () => {
  const {file} = offer(release,"1.9.9");
  assert.equal(file.name, "Silver-Palace-Bureau-Setup.exe");
  assert.equal(file.url,"https://github.com/MurasakiYou/silver-palace-bureau/releases/download/v1.10.0/" + file.name);
  assert.equal(offer({...release,assets:release.assets.slice(1)},"1.9.9").file,null);
  for (const tag_name of ["v1.9.9","v1.9.8","v2.0.0-beta","v2.0.0/other"]) {
    assert.equal(offer({tag_name},"1.9.9"),null);
  }
  assert.equal(offer({...release,prerelease:true},"1.0.0"),null);
  assert.equal(offer({...release,assets:[]},"1.0.0").file,null);
});
test("rejects truncated, oversized and corrupt downloads", async t => {
  const dir = fs.mkdtempSync(path.join(require("node:os").tmpdir(),"bureau-test-"));
  t.after(() => fs.rmSync(dir,{recursive:true,force:true}));
  const { file } = offer(release,"1.0.0");
  const progress = [];
  const get = data => download(file,path.join(dir,data),n=>progress.push(n),async()=>new Response(data));
  for (const data of ["te","tested","oops"]) await assert.rejects(get(data));
  await get("test");
  assert.equal(progress.at(-1),100);
  assert.equal(fs.readFileSync(path.join(dir,"test"),"utf8"),"test");
});

test("download reports bytes and percent, throttles bursts and flushes completion", async t => {
  const dir = fs.mkdtempSync(path.join(require("node:os").tmpdir(),"bureau-test-"));
  t.after(() => fs.rmSync(dir,{recursive:true,force:true}));
  const progress = [];
  t.mock.method(Date, "now", () => 1000);
  const response = async () => ({ ok:true, body:(async function* () {
    for (const char of "test") yield Buffer.from(char);
  })() });
  await download(offer(release,"1.0.0").file,path.join(dir,"setup"),(...args)=>progress.push(args),response);
  assert.deepEqual(progress,[[25,1],[100,4]]);
});

test("handoff runs hidden from temp with literal Unicode arguments and no command shell", t => {
  const { handoff } = require("../src/main/updater");
  if (!process.env.SystemRoot) {
    process.env.SystemRoot = "C:/Windows";
    t.after(() => delete process.env.SystemRoot);
  }
  const dir = path.join(require("node:os").tmpdir(),"bureau-update-测试 & (a)");
  const { file, latest } = offer(release,"1.0.0");
  const details = { exe:"D:\\安装 & apps\\Bureau's app.exe", latest, language:"zh", logFile:"D:\\日志 1\\bureau.log" };
  const { shell, command, cwd, flags } = handoff(dir,file,details);
  assert.equal(cwd,dir);
  assert.equal(flags,0x08000000); // CREATE_NO_WINDOW
  assert.equal(path.basename(shell),"powershell.exe");
  for (const [key,value] of Object.entries({File:path.join(dir,"install.ps1"),Exe:details.exe,
    LogFile:details.logFile,WindowStyle:"Hidden",Version:latest,Language:"zh",ParentId:process.pid})) {
    assert.ok(command.includes('"-'+key+'" "'+value+'"'));
  }
  assert.doesNotMatch(command,/cmd\.exe|-Command/i);
  assert.throws(()=>handoff(dir,file,{...details,latest:'1.0.0" -bad'}));
});

test("Windows helper loads both languages, waits for authorization and cleans up on busy", {
  skip:process.platform !== "win32", timeout:30000
}, async t => {
  const { prepare } = require("../src/main/updater");
  const dir = fs.mkdtempSync(path.join(require("node:os").tmpdir(),"更新 & Bureau "));
  const before = process.env.TEMP;
  process.env.TEMP = dir;
  t.after(() => {
    process.env.TEMP = before;
    fs.rmSync(dir,{recursive:true,force:true,maxRetries:3});
  });
  t.mock.method(global,"fetch",async()=>new Response("test"));
  const { file, latest } = offer(release,"1.0.0");
  for (const language of ["en","zh"]) {
    const details = {exe:path.join(dir,"missing app.exe"), logFile:path.join(dir,"bureau.log"),latest,language};
    const result = await prepare(file,details,()=>{},async()=>{
      const stage = path.join(dir,fs.readdirSync(dir).find(n=>n.startsWith("bureau-update-")));
      assert.ok(fs.existsSync(path.join(stage,"ready")));
      assert.ok(!fs.existsSync(path.join(stage,"go")));
      return true;
    });
    assert.equal(result,false);
    for (let i=0;i<50 && fs.readdirSync(dir).length;i++) await new Promise(r=>setTimeout(r,100));
    assert.deepEqual(fs.readdirSync(dir,{recursive:true}),[]);
  }
});

test("helper includes localized stages and bounded, logged failure handling", () => {
  const script = fs.readFileSync(path.join(__dirname,"../src/main/install-update.ps1"),"utf8");
  assert.equal(script[0],"\uFEFF"); // Windows PowerShell 5.1
  for (const label of ["Closing","Installing","Restarting","Close","正在关闭","正在安装","正在重启","关闭",
    "Update failed","更新失败","Update timed out","更新超时"]) assert.ok(script.includes(label));
  assert.match(script,/\$setup.ExitCode -ne 0/);
  assert.match(script,/\$seconds -gt 900/);
  assert.match(script,/Write-UpdateLog "failed/);
  assert.match(script,/\$dismiss.Visibility = 'Visible'/);
  assert.doesNotMatch(script,/--force-run|cmd\.exe| -Wait\b/);
});
