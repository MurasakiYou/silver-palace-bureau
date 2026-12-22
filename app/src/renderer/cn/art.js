"use strict";
setLanguage(new URLSearchParams(location.search).get("language"), navigator.language);
window.cartography = (() => {
  const palette = {
    chest:[t("Chests"),"#e8b971","箱"],safe:[t("Safes"),"#ffd675","锁"],
    puzzle:[t("Puzzles"),"#6cded1","谜"],post:[t("Mail"),"#97b7fa","邮"],
    find:[t("Finds"),"#ecafda","藏"],quest:[t("Quests"),"#f18872","事"],plant:[t("Materials"),"#96cf84","采"]
  };
  const phases = { waiting:t("Waiting for game"), search:t("Searching for minimap"), found:t("Tracking"), inactive:t("In background"),
    off:t("Tracking off"), size:t("Use 16:9"), capture:t("Waiting for frame"), automation:t("Paused during automation"),error:t("Tracking unavailable") };
  const glyphs={
    chest:"M-6 -1 V-4 Q-6 -6 -3 -6 H3 Q6 -6 6 -4 V-1 Z M-6 0 V5 H6 V0 M0 -1 V2",
    safe:"M-5 -1 H5 V6 H-5 Z M-3 -1 V-3 A3 3 0 0 1 3 -3 V-1 M0 2 V3",
    puzzle:"M0 -7 L6 0 0 7 -6 0 Z M0 -2 V2 M-2 0 H2",
    post:"M-6 -4 H6 V4 H-6 Z M-6 -4 L0 1 6 -4",
    find:"M-4 -6 H4 L3 -2 5 1 H-5 L-3 -2 Z M0 1 V6",
    quest:"M0 -7 L2 -2 7 0 2 2 0 7 -2 2 -7 0 -2 -2 Z",
    plant:"M-5 4 Q-9 -5 6 -6 Q7 7 -5 4 M-6 6 L2 -2",
    entry:"M-5 5 V-2 A5 5 0 0 1 5 -2 V5 M-7 5 H7 M0 -2 V3 M-2 1 L0 3 2 1",
    check:"M-5 0 L-1 4 6 -4"
  };
  const paths = Object.fromEntries(Object.entries(glyphs).map(([k,p])=>[k,new Path2D(p)]));
  function color(kind){return palette[kind]?.[1] || "#e6ecf8";}
  function marker(c,p,x,y,r,done,selected,count=0) {
    const hue = done ? "#768894" : color(p.kind);
    c.save();c.translate(x,y);
    c.fillStyle=selected ? "#fff2c6" : "#0c1825";c.strokeStyle=selected?"#fff5df":hue;
    c.lineWidth=selected?1.9:1.25;
    if(selected){
      c.beginPath();c.arc(0,0,r+4,0,2*Math.PI);c.stroke();
      c.shadowColor="#ffe3a1";c.shadowBlur=11;
    }
    c.beginPath();c.arc(0,0,r,0,2*Math.PI);c.fill();c.stroke();c.shadowBlur=0;
    c.fillStyle=c.strokeStyle=selected?"#102231":hue;
    if(count>1){
      c.font="bold "+Math.round(r*1.03)+"px Segoe UI, sans-serif";c.textAlign="center";c.textBaseline="middle";c.fillText(count,0,.5);
    }else{
      c.scale(r/10,r/10);c.lineJoin="round";c.lineCap="round";c.lineWidth=1.5;c.stroke(paths[done?"check":p.kind]);
    }
    c.restore();
  }
  function self(c,x,y,angle,recent=false) {
    c.save();c.translate(x,y);c.rotate(-angle*Math.PI/180);
    c.fillStyle=recent?"#e7d9b21b":"#99fff82b";c.strokeStyle=recent?"#d2c59c":"#7df2e5";
    c.beginPath();c.arc(0,0,13,0,Math.PI*2);c.fill();c.lineWidth=1.3;c.stroke();
    c.fillStyle=recent?"#e8d398":"#e6ffff";c.strokeStyle="#0a2a39";c.lineWidth=1.7;
    c.beginPath();c.moveTo(0,-11);c.lineTo(7,7);c.lineTo(0,4);c.lineTo(-7,7);c.closePath();c.fill();c.stroke();c.restore();
  }
  function fitCanvas(canvas) {
    const w=canvas.clientWidth,h=canvas.clientHeight,d=Math.min(window.devicePixelRatio||1,2);
    if (canvas.width!==Math.round(w*d) || canvas.height!==Math.round(h*d)) {
      canvas.width=Math.round(w*d);canvas.height=Math.round(h*d);
    }
    const c=canvas.getContext("2d");c.setTransform(d,0,0,d,0,0);
    c.clearRect(0,0,w,h);return {w,h,c};
  }
  function bearing(dx,dy){return [t("N"),t("NE"),t("E"),t("SE"),t("S"),t("SW"),t("W"),t("NW")][(Math.round(Math.atan2(dx,-dy)*4/Math.PI)+8)%8];}
  function desc(p){return p.title && p.title.length<=21 ? p.title : p.name;}
  function icon(kind){return '<svg viewBox="-9 -9 18 18" aria-hidden="true"><path d="'+glyphs[kind]+'"/></svg>';}
  return {palette,phases,marker,self,fitCanvas,bearing,color,desc,icon};
})();
