"use strict";
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const run = require("node:util").promisify(require("node:child_process").execFile);
const { pipeline } = require("node:stream/promises");

const repo = "MurasakiYou/silver-palace-bureau";
const home = "https://github.com/" + repo + "/releases";
function offer(json, current, installed) {
  const tag = json.tag_name;
  if (json.draft || json.prerelease || !/^v\d{1,6}\.\d{1,6}\.\d{1,6}$/.test(tag)) return null;
  const latest = tag.slice(1);
  const local = current.split(".").map(Number);
  if (!(latest.split(".").reduce((d,n,i) => d || Number(n) - local[i], 0) > 0)) return null;
  const name = installed ? "Silver-Palace-Bureau-Setup.exe" : "Silver-Palace-Bureau-portable.zip";
  const asset = json.assets?.find(a => a.name === name);
  const ready = /^sha256:[a-f0-9]{64}$/.test(asset?.digest) && Number.isSafeInteger(asset.size) && asset.size > 0 && asset.size < 1024 ** 3;
  return { latest, available:true, url:home + "/tag/" + tag, file:ready ? {
    name, size:asset.size, hash:asset.digest.slice(7), url:home + "/download/" + tag + "/" + name, installed
  } : null };
}

async function download(file, dest, progress, request = fetch) {
  const res = await request(file.url, { signal: AbortSignal.timeout(15 * 60000) });
  if (!res.ok) throw Error("HTTP " + res.status);
  const hash = crypto.createHash("sha256");
  let bytes = 0, last = -1;
  await pipeline(res.body, async function* (stream) {
    for await (const chunk of stream) {
      bytes += chunk.length;
      if (bytes > file.size) throw Error("Unexpected download size");
      hash.update(chunk);
      const percent = Math.floor(bytes * 100 / file.size);
      if (percent !== last) progress(last = percent);
      yield chunk;
    }
  }, fs.createWriteStream(dest, { flags:"wx" }));
  if (bytes !== file.size || hash.digest("hex") !== file.hash) throw Error("Update verification failed");
}

// Stage before quitting. Electron runs the same script again after releasing its file locks.
async function prepare(file, exe, progress) {
  const root = path.dirname(exe);
  const dir = fs.mkdtempSync(path.join(file.installed ? require("node:os").tmpdir() : root, "bureau-update-"));
  try {
    await download(file, path.join(dir, file.name), progress);
    const script = path.join(dir, "install.ps1");
    fs.copyFileSync(path.join(__dirname, "install-update.ps1"), script);
    const shell = path.join(process.env.SystemRoot, "System32", "WindowsPowerShell", "v1.0", "powershell.exe");
    const args = ["-WindowStyle", "Hidden", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
      "-File", script, exe, file.name, file.hash];
    await run(shell, [...args, "-StageOnly"], { cwd:dir, windowsHide:true });
    return { execPath:shell, args, dir };
  } catch (e) {
    fs.rmSync(dir, { recursive:true, force:true, maxRetries:3 });
    throw e;
  }
}
module.exports = { offer, download, prepare };
