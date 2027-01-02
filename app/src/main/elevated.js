// Start helper.exe as administrator. The game runs elevated, so anything that sends it input must too:
// Start-Process -Verb RunAs (one Windows prompt, none if the Bureau itself runs as administrator).
"use strict";

const { execFile } = require("node:child_process");
const path = require("node:path");

const quote = (s) => String(s).replace(/'/g, "''");
const arg = (s) => (/[\s"]/.test(s) ? `"${s}"` : s);

// Resolves to the new process id, or 0 when the prompt was declined or the start failed (reason in log).
function startElevated(exe, args, log = () => {}, onError = () => {}) {
  const ps = `$p = Start-Process -Verb RunAs -WindowStyle Hidden -PassThru -FilePath '${quote(exe)}' ` +
    `-WorkingDirectory '${quote(path.dirname(exe))}' -ArgumentList '${quote(args.map(arg).join(" "))}'; $p.Id`;
  const powershell = path.join(process.env.SystemRoot || "C:\\Windows", "System32", "WindowsPowerShell", "v1.0", "powershell.exe");
  return new Promise((resolve) => {
    execFile(powershell, ["-NoProfile", "-NonInteractive", "-Command", ps], { windowsHide: true, timeout: 120000 }, (err, stdout, stderr) => {
      const pid = parseInt(stdout, 10);
      if (err || !pid) onError(err, stderr);
      if (err || !pid) log(`start failed: ${(stderr || (err && err.message) || "no pid").trim()}`);
      resolve(err ? 0 : pid || 0);
    });
  });
}

module.exports = { startElevated };
