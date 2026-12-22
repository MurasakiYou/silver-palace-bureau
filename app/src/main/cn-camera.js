"use strict";
// Local file protocol for the optional CN Camera companion. Never loads a DLL.
const fs = require("node:fs");
const path = require("node:path");
function camera(dir, playing, key, value) {
  const missing = {installed:false, pitch:false, solid:false, state:["missing","missing"]};
  if (!dir) return missing;
  const root = path.join(dir,"SilverPalace","Binaries","Win64","ue4ss","Mods","BureauCNCamera");
  if (!fs.existsSync(path.join(root,"Scripts","main.lua"))) return missing;
  const file = path.join(root,"switches.txt");
  let bits = fs.readFileSync(file,"utf8").trim();
  if (!/^[01]{2}$/.test(bits)) throw Error("Invalid CN camera settings");
  if (key !== undefined) {
    if (!["pitch","solid"].includes(key) || typeof value !== "boolean") throw Error("Invalid camera option");
    bits = key === "pitch" ? Number(value)+bits[1] : bits[0]+Number(value);
    fs.writeFileSync(file+".tmp",bits+"\n",{flag:"w"});
    fs.renameSync(file+".tmp",file);
  }
  let state = [playing?"pending":"idle",playing?"pending":"idle"];
  if (playing) {
    try {
      const status = path.join(root,"status.txt");
      const age = Date.now()-fs.statSync(status).mtimeMs;
      const [ack,a,b] = fs.readFileSync(status,"utf8").trim().split(" ");
      if (age>=-1 && age<8500 && (ack===bits || ack==="??") &&
          [a,b].every(v=>["sent","wait","error","restart","off"].includes(v))) state=[a,b];
    } catch { /* still waiting for the companion */ }
  }
  return {installed:true,pitch:bits[0]==="1",solid:bits[1]==="1",state};
}
module.exports = {camera};
