"use strict";
(async()=>{
  const api=window.atlas;
  const {marker,self,fitCanvas,desc,bearing}=window.cartography;
  const $=id=>document.getElementById(id), canvas=$("map");
  const {db,base,prefs:initial,signal}=await api.init();
  let prefs=initial, pos=signal, points=[], chosen=null,frame=0;
  const live=db.points.filter(p=>p.layer==="city"&&!p.pending);
  const image=new Image();
  image.onload=request;image.src=base+"map.webp";
  function filter(){
    const known=new Set(prefs.done),muted=new Set(prefs.muted);
    points=live.filter(p=>prefs.kinds.includes(p.kind)&&!known.has(p.id)&&!muted.has(p.tag));
    chosen=live.find(p=>p.id===prefs.pin&&!known.has(p.id))||null;
    request();
  }
  function request(){if(!frame)frame=requestAnimationFrame(render);}
  function render(){
    frame=0;
    if(pos.phase!=="found"||!prefs.enabled||!prefs.hud||!image.naturalWidth){$("hud").hidden=true;return;}
    $("hud").hidden=false;
    const {c,w,h}=fitCanvas(canvas);
    const scale=w/393, cx=w/2, cy=h/2;
    const distance=p=>Math.hypot(p.x-pos.x,p.y-pos.y);
    const closest=points.map(p=>({d:distance(p),p})).sort((a,b)=>a.d-b.d);
    // A locked chest may be next door to a combination safe.
    const nearSafe=closest.find(i=>i.p.kind==="safe"&&i.d<48)?.p;
    const best=chosen||nearSafe||closest[0]?.p;
    const angle=prefs.rotate!==false?pos.angle:0;
    const a=angle*Math.PI/180, ct=Math.cos(a),st=Math.sin(a);
    const project=(p)=>[(p.x-pos.x)*ct-(p.y-pos.y)*st,(p.x-pos.x)*st+(p.y-pos.y)*ct];
    c.save();c.translate(cx,cy);c.rotate(a);
    c.drawImage(image,-pos.x*scale,-pos.y*scale,image.naturalWidth*scale,image.naturalHeight*scale);
    c.restore();
    $("arrow").style.transform="rotate("+angle+"deg)";
    c.fillStyle="#07121c52";c.fillRect(0,0,w,h);
    const top=closest.filter(i=>i.p!==best && i.d<260).slice(0,4);
    const seen=[[cx,cy]].map(([x,y])=>({x,y}));
    for(const {p} of top) {
      const [dx,dy]=project(p), x=cx+scale*dx, y=cy+scale*dy;
      if(x<7||x>w-7||y<7||y>h-7||seen.some(q=>Math.hypot(q.x-x,q.y-y)<18))continue;
      seen.push({x,y});marker(c,p,x,y,Math.max(7,w*.039),false,false);
    }
    if(best) {
      const [dx,dy]=project(best);
      const max=Math.max(Math.abs(dx*scale)/(cx-17),Math.abs(dy*scale)/(cy-17),1);
      const x=cx+dx*scale/max,y=cy+dy*scale/max;
      c.save();c.strokeStyle="#fff1bc";c.shadowColor="#061123";c.shadowBlur=3;
      c.lineWidth=1.8;c.setLineDash([4,4]);c.beginPath();c.moveTo(cx,cy);c.lineTo(x,y);c.stroke();c.restore();
      marker(c,best,x,y,Math.max(8,w*.043),false,true);
      const dir = prefs.rotate===false ? bearing(dx,dy) :
        [t("↑"),t("↗"),t("→"),t("↘"),t("↓"),t("↙"),t("←"),t("↖")][(Math.round(Math.atan2(dx,-dy)*4/Math.PI)+8)%8];
      const direction=distance(best)<17?t("Arrived"):dir+(max>1?t(" · Outside map"):"");
      $("direction").textContent=(chosen?t("Target"):t("Nearby"))+" · "+direction;
      $("pass").textContent=best.code||"";
      $("target").textContent=desc(best)+" · "+best.id;
    } else {
      $("direction").textContent=t("Surface");$("pass").textContent="";
      $("target").textContent=t("Nothing nearby");
    }
    self(c,cx,cy,pos.angle-angle);
  }
  api.onPose(p=>{pos=p;request();});
  api.onSettings(s=>{prefs=s;filter();});
  window.addEventListener("resize",request);
  filter();
})();
