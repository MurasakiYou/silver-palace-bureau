"use strict";
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { setTimeout: delay } = require("node:timers/promises");
const { pipeline } = require("node:stream/promises");

const repo = "MurasakiYou/silver-palace-bureau";
const home = "https://github.com/" + repo + "/releases";
function offer(json, current) {
  const tag = json.tag_name;
  if (json.draft || json.prerelease || !/^v\d{1,6}\.\d{1,6}\.\d{1,6}$/.test(tag)) return null;
  const latest = tag.slice(1);
  const local = current.split(".").map(Number);
  if (!(latest.split(".").reduce((d,n,i) => d || Number(n) - local[i], 0) > 0)) return null;
  const name = "Silver-Palace-Bureau-Setup.exe";
  const asset = json.assets?.find(a => a.name === name);
  const ready = /^sha256:[a-f0-9]{64}$/.test(asset?.digest) && Number.isSafeInteger(asset.size) && asset.size > 0 && asset.size < 1024 ** 3;
  return { latest, available:true, url:home + "/tag/" + tag, file:ready ? {
    name, size:asset.size, hash:asset.digest.slice(7), url:home + "/download/" + tag + "/" + name
  } : null };
}

async function download(file, dest, progress, request = fetch) {
  const res = await request(file.url, { signal: AbortSignal.timeout(15 * 60000) });
  if (!res.ok) throw Error("HTTP " + res.status);
  const hash = crypto.createHash("sha256");
  let bytes = 0, last = 0;
  await pipeline(res.body, async function* (stream) {
    for await (const chunk of stream) {
      bytes += chunk.length;
      if (bytes > file.size) throw Error("Unexpected download size");
      hash.update(chunk);
      const percent = Math.floor(bytes * 100 / file.size);
      const now = Date.now();
      if (now - last >= 125 || bytes === file.size) {
        progress(percent, bytes);
        last = now;
      }
      yield chunk;
    }
  }, fs.createWriteStream(dest, { flags:"wx" }));
  if (bytes !== file.size || hash.digest("hex") !== file.hash) throw Error("Update verification failed");
}

function handoff(dir, file, { exe, latest, language, logFile }) {
  const shell = path.join(process.env.SystemRoot, "System32", "WindowsPowerShell", "v1.0", "powershell.exe");
  const args = ["-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-STA", "-ExecutionPolicy", "Bypass",
    "-File", path.join(dir, "install.ps1"), "-Exe", exe, "-Name", file.name, "-Digest", file.hash,
    "-Version", latest, "-Language", language, "-LogFile", logFile, "-ParentId", String(process.pid)];
  // All arguments are file paths, switches or validated values. None may end
  // with a slash or contain quotes. No shell interprets the command line.
  const command = [shell, ...args].map(arg => {
    if (typeof arg !== "string" || /["\0]|\\$/.test(arg)) throw Error("Invalid update argument");
    return '"' + arg + '"';
  }).join(" ");
  return { shell, command, cwd:dir, flags:0x08000000 }; // CREATE_NO_WINDOW
}

// Node can terminate its children on exit, and detached console processes
// can create a new console. Launch directly without either behavior.
function launch({ shell, command, cwd, flags }) {
  const koffi = require("koffi");
  const kernel = koffi.load("kernel32.dll");
  const create = kernel.func("bool __stdcall CreateProcessW(str16, void *, void *, void *, bool, uint32_t, void *, str16, void *, _Out_ void *)");
  const close = kernel.func("bool __stdcall CloseHandle(uintptr_t)");
  const wait = kernel.func("uint32_t __stdcall WaitForSingleObject(uintptr_t, uint32_t)");
  const wide = koffi.sizeof("uintptr_t") === 8;
  const startup = Buffer.alloc(wide ? 104 : 68); // STARTUPINFOW.cb
  startup.writeUInt32LE(startup.length);
  const info = Buffer.alloc(wide ? 24 : 16); // PROCESS_INFORMATION
  const line = Buffer.from(command + "\0", "utf16le");
  if (!create(shell, line, null, null, false, flags, null, cwd, startup, info)) throw Error("Cannot start update helper");
  const handle = wide ? info.readBigUInt64LE(0) : info.readUInt32LE(0);
  close(wide ? info.readBigUInt64LE(8) : info.readUInt32LE(4));
  return { exited: () => wait(handle, 0) === 0, close: () => close(handle) };
}

async function prepare(file, details, progress, busy) {
  const dir = fs.mkdtempSync(path.join(require("node:os").tmpdir(), "bureau-update-"));
  let child, committed = false;
  try {
    await download(file, path.join(dir, file.name), progress);
    fs.copyFileSync(path.join(__dirname, "install-update.ps1"), path.join(dir, "install.ps1"));
    child = launch(handoff(dir, file, details));
    // Keep the drawer open during verification and WPF startup.
    const deadline = Date.now() + 60000;
    while (!fs.existsSync(path.join(dir, "ready"))) {
      if (child.exited()) throw Error("Update helper exited");
      if (Date.now() > deadline) throw Error("Update window timed out");
      await delay(100);
    }
    if (await busy()) return false;
    fs.writeFileSync(path.join(dir, "go"), "");
    committed = true;
    return true;
  } finally {
    child?.close();
    if (!committed && child && fs.existsSync(dir)) {
      fs.writeFileSync(path.join(dir, "cancel"), "");
    } else if (!committed) {
      fs.rmSync(dir, { recursive:true, force:true, maxRetries:5 });
    }
  }
}
module.exports = { offer, download, handoff, prepare };
