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
