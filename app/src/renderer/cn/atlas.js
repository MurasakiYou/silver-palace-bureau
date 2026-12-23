"use strict";
(async () => {
  const api=window.atlas;
  const { palette, phases, marker, self, fitCanvas, color, icon, desc, bearing }=window.cartography;
  const q=id=>document.getElementById(id);
  const {db,base,prefs:initial,signal,last:recent}=await api.init();
  let prefs=initial,done=new Set(initial.done),pose=signal,last=recent;
  const points=db.points, byId=new Map(points.map(p=>[p.id,p]));
  const canvas=q("map");
  const entries=db.entries.map(e=>({...e,x:e.xy[0],y:e.xy[1],kind:"entry",layer:"city",sub:t("Underground entrances")}));
  let layer="city", district="", kind="all", subtype="", codeOnly=false, word="";
  let list=[],selected=null,hits=[],focus=null,drawId=0,noticeTimer=null;
  let page=0, rows=[],view={x:3072,y:2048,s:1},scene=new Image();
  const cap=(n,min,max)=>Math.max(min,Math.min(max,n));
  const set=(id,text)=>q(id).textContent=text;
  const opt=(s,v,target)=>s.add(new Option(target,v));
  function message(text){
    clearTimeout(noticeTimer);set("notice",text);q("notice").hidden=false;
    noticeTimer=setTimeout(()=>q("notice").hidden=true,2700);
  }
  async function save(key,value){
    try {
      const next=await api.set(key,value);
      if (next) refreshPrefs(next);
    } catch {message(t("Could not save map preferences."));}
  }
  const chosen = p => p.layer===layer && (!district || p.sub===district);
  const matches = p => (!word || p.match.includes(word)) && (prefs.showDone || !done.has(p.id)) &&
    (kind==="all" || p.kind===kind) && (!subtype || p.tag===subtype) && (!codeOnly || !!p.code);
  for (const p of points) {
    p.match=[p.id,p.sub,p.title,p.name,p.note,p.code,db.layers[p.layer].name].join(" ").toLowerCase();
  }
  for(const [id,item] of Object.entries(db.layers))opt(q("floor"),id,item.name);
  opt(q("region"),"",t("All districts"));
  for(const r of Object.keys(db.regions))opt(q("region"),r,r);
  for(const [k,[name,hue]] of Object.entries({...palette,entry:[t("Underground entrances"),"#e0e7eb"]})){
    const b=document.createElement("button");b.dataset.kind=k;b.style.setProperty("--tint",hue);
    b.innerHTML=icon(k)+"<span></span><small></small>";
    b.querySelector("span").textContent=name;
    b.onclick=()=>{
      if(k==="entry"&&layer!=="city") load("city");
      kind=kind===k?"all":k;subtype="";codeOnly=false;selectNone();rebuild(true);
    };
    q("kinds").append(b);
  }
  function narrow() {
    q("subtype").replaceChildren();
    opt(q("subtype"),"",kind==="entry"?t("Pick an entrance for floors"):t("All types"));
    const tags=new Map();
    for(const p of points){
      if(kind!=="all" && p.kind!==kind)continue;
      if (p.tag==="chest_safe") tags.set(p.tag,t("Safes and lockboxes"));
      else tags.set(p.tag,p.name);
    }
    for(const [key,title] of tags)opt(q("subtype"),key,title);
    if(!tags.has(subtype))subtype="";
    q("subtype").value=subtype;
    q("subtype").disabled=kind==="entry" || codeOnly;
  }
  function levelToScreen(p) {
    return [(p.x-view.x)*view.s+canvas.clientWidth/2,(p.y-view.y)*view.s+canvas.clientHeight/2];
  }
  function isFresh(){return pose.phase==="found"&&last;}
  function focusPoint(){
    if(layer==="city"&&last)return last;
    return view;
  }
  function regionName(x,y) {
    for(const [name,polygon] of Object.entries(db.regions)) {
      let inside=false;
      for(let i=0,j=polygon.length-1;i<polygon.length;j=i++){
        const [x1,y1]=polygon[i],[x2,y2]=polygon[j];
        if((y1>y)!==(y2>y)&&x<(x2-x1)*(y-y1)/(y2-y1)+x1)inside=!inside;
      }
      if(inside)return name;
    }
    return t("City");
  }
  function cameraBounds() {
    const l=db.layers[layer];
    return l.bounds||[0,0,l.w,l.h];
  }
  function fitScale(){
    const [,,w,h]=cameraBounds();
    return Math.max(.03,Math.min(canvas.clientWidth/w,canvas.clientHeight/h));
  }
  function contain(){
    const l=db.layers[layer];
    view.s=cap(view.s,fitScale()*.9,6);
    view.x=cap(view.x,0,l.w);
    view.y=cap(view.y,0,l.h);
  }
  function fit(){
    const [x,y,w,h]=cameraBounds();
    view={x:x+w/2,y:y+h/2,s:fitScale()*.98};focus=null;
    if(district && layer==="city"){
      const poly=db.regions[district]||[];
      if(poly.length){
        const X=poly.map(p=>p[0]),Y=poly.map(p=>p[1]);
        const a=Math.min(...X),b=Math.max(...X),c=Math.min(...Y),d=Math.max(...Y);
        view={x:(a+b)/2,y:(c+d)/2,s:Math.min(canvas.clientWidth/(b-a+150),canvas.clientHeight/(d-c+150))};
      }
    }
    contain();schedule();
  }
  function center(p,scale) {
    view.x=p.x;view.y=p.y;view.s=Math.max(view.s,scale || .99);contain();schedule();
  }
  function zoom(f,px=canvas.clientWidth/2,py=canvas.clientHeight/2) {
    const old=view.s;
    view.s=cap(old*f,fitScale()*.9,6);
    view.x+=(px-canvas.clientWidth/2)*(1/old-1/view.s);
    view.y+=(py-canvas.clientHeight/2)*(1/old-1/view.s);
    focus=null;contain();schedule();
  }
  function load(next) {
    if(!db.layers[next])return;
    layer=next;q("floor").value=layer;district=q("region").value="";
    q("region").disabled=layer!=="city";
    scene=new Image();
    scene.onload=schedule;scene.onerror=()=>message(t("Could not read the map image."));
    scene.src=base+db.layers[layer].pic;
    selectNone();fit();
  }
  function rebuild(reset=false) {
    if(reset)narrow();
    const allHere=points.filter(chosen);
    const left=allHere.filter(p=>!done.has(p.id));
    const counts={};
    for(const p of prefs.showDone?allHere:left)counts[p.kind]=(counts[p.kind]||0)+1;
    counts.entry=layer==="city"?entries.length:0;
    for(const el of q("kinds").children){
      const k=el.dataset.kind;
      el.classList.toggle("chosen",k===kind);
      el.setAttribute("aria-pressed",String(k===kind));
      el.querySelector("small").textContent=counts[k]||"0";
    }
    q("codes").classList.toggle("on",codeOnly);
    q("codes").setAttribute("aria-pressed",String(codeOnly));
    q("showDone").checked=prefs.showDone;
    q("pinned").hidden=!prefs.pin;
    q("float").classList.toggle("on",prefs.hud&&prefs.enabled);
    q("float").textContent=prefs.enabled&&prefs.hud?t("Overlay on"):t("Overlay off");
    set("progress",t("This floor ")+(allHere.length-left.length)+" / "+allHere.length+t(" · All floors ")+done.size+" / "+points.length);
    document.querySelector(".meter i").style.width=(100*done.size/points.length)+"%";
    list=allHere.filter(matches);
    if(layer==="city" && (kind==="entry" || kind==="all" && !subtype && !codeOnly)){
      list.push(...entries.filter(e=>(!district||e.name.includes(district))&&(!word||e.name.includes(word)||e.id.toLowerCase().includes(word))));
    }
    const globalSearch=(word||codeOnly)&&!district&&kind!=="entry";
    rows=globalSearch ? points.filter(matches) : list.slice();
    const origin=focusPoint();
    const distance=p=>Math.hypot(p.x-origin.x,p.y-origin.y)+(p.layer===layer?0:100000);
    rows.sort((a,b)=>distance(a)-distance(b));
    q("results").replaceChildren();q("results").scrollTop=0;page=0;
    set("count",(globalSearch?t("All floors "):last && layer==="city"?t("Closest "):t("This floor "))+rows.length);
    if(!rows.length) {
      const el=document.createElement("div");el.className="empty";el.textContent=t("No matches. Try another floor or clear your filters.");q("results").append(el);
    }
    more();schedule();
  }
  function more() {
    const end=Math.min(page+36,rows.length);
    for(;page<end;page++) {
      const p=rows[page],b=document.createElement("button");
      b.dataset.id=p.id;b.style.setProperty("--tint",color(p.kind));b.classList.toggle("current",p===selected);
      b.innerHTML=icon(done.has(p.id)?"check":p.kind)+"<span></span><strong></strong>";
      const name=b.querySelector("span"),label=document.createElement("em");
      name.textContent=desc(p);
      label.textContent=(p.layer==="city"?p.sub:db.layers[p.layer].name)+"  ·  "+p.id;
      name.appendChild(label);b.querySelector("strong").textContent=p.code || (prefs.pin===p.id?"◆":"");
      b.onclick=()=>choose(p,true);
      q("results").append(b);
    }
  }
  q("results").onscroll=()=>{ const a=q("results");if(a.scrollTop+a.clientHeight>a.scrollHeight-150)more(); };
  function selectNone(){
    selected=null;q("info").hidden=true;q("hint").hidden=false;
    q("tip").hidden=true;q("preview").hidden=true;
    for(const b of q("results").querySelectorAll(".current"))b.classList.remove("current");
    schedule();
  }
  function showDetails(p){
    const indoor=p.layer!=="city",isEntry=p.kind==="entry",complete=done.has(p.id);
    set("ref",[indoor?db.layers[p.layer].name:p.sub,p.id,p.pending?t("Unconfirmed"):""].filter(Boolean).join("  ·  "));
    set("title",p.title || p.name);set("digits",p.code||"");q("digits").hidden=!p.code;
    let note=p.note || "";
    if(p.code)note=note.replace(/[\s,，。]*密码[是为\s：:]*\d{4}/,"").replace(/^[，。]/,"");
    if (p.area)note=t("Approximate area. ")+note;
    if (p.kind==="puzzle"&&!note) note=p.tag==="gather_electrocore"?t("Short-lived Electrified Core pickup."):t("Puzzle location. Check the game for its current state.");
    if(p.kind==="safe"&&!note&&!p.code)note=t("No confirmed code. Check the prompt in game.");
    if(isEntry)note=t("Open the underground map, then choose a floor on the left.");
    if(!note&&indoor)note=t("Tracking is unavailable underground. Use the city map for the corresponding area.");
    set("note",note);
    q("note").hidden=!note;
    q("photo").hidden=!p.pic;
    if(p.pic)q("thumb").src=base+"refs/"+p.pic;
    set("pin",isEntry?t("Underground"):indoor?t("Surface"):prefs.pin===p.id?t("Unpin"):t("Pin"));
    q("pin").disabled=complete&&!indoor;
    set("done",complete?t("Undo"):t("Mark found"));q("done").hidden=isEntry;
    q("info").hidden=false;q("hint").hidden=true;
  }
  function choose(p,move=false) {
    if(!p)return;
    if(p.layer!==layer){load(p.layer);rebuild(true);}
    selected=p;focus=null;
    showDetails(p);
    q("results").querySelectorAll("button[data-id]").forEach(b=>b.classList.toggle("current",b.dataset.id===p.id));
    if(move){center(p,1.05); if(canvas.clientWidth<800)view.x=cap(p.x-146/view.s,0,db.layers[layer].w);}
    else {
      const [x,y]=levelToScreen(p);
      if(x<385 && y>canvas.clientHeight-q("info").offsetHeight-32){center(p,view.s);if(canvas.clientWidth<800)view.x=cap(p.x-146/view.s,0,db.layers[layer].w);}
    }
    schedule();
  }
  function showLocation(){
    if(!last)return;
    if(layer!=="city"){load("city");rebuild();}
    selectNone();focus="me";center(last,1.2);
    if(!isFresh())message(t("Last surface location. Return to the game to resume tracking."));
  }
  function onPose(next){
    pose=next;
    if(next.phase==="found") last={...next,at:Date.now()};
    set("signal",isFresh()?regionName(last.x,last.y)+t(" · Located"):(last?t("Last location · ")+regionName(last.x,last.y):phases[next.phase]||t("Waiting for minimap")));
    q("signal").classList.toggle("lit",!!isFresh());
    q("follow").disabled=!last;
    set("follow",isFresh()?t("◎ Recenter"):t("◎ Last position"));
    if(isFresh()&&focus==="me"&&layer==="city")center(last,view.s);
    schedule();
  }
  function refreshPrefs(value) {
    if (!value||prefs===value)return;
    prefs=value;done=new Set(prefs.done);
    if(selected)showDetails(selected);rebuild();
  }
  function launch(filter) {
    word=q("search").value="";district=q("region").value="";subtype="";
    codeOnly=filter==="codes";kind=codeOnly?"safe":palette[filter]?filter:"all";
    load("city");rebuild(true);
    if(filter==="all"&&prefs.pin)choose(byId.get(prefs.pin),true);
    else if(last){focus="me";center(last,.92);}
  }
  function schedule(){
    if(!drawId)drawId=requestAnimationFrame(draw);
  }
  function draw() {
    drawId=0;
    const {w,h,c}=fitCanvas(canvas);
    if(!w||!h)return;
    c.fillStyle="#0c1823";c.fillRect(0,0,w,h);
    const [x0,y0]=levelToScreen({x:0,y:0});
    const entry=db.layers[layer];
    if(scene.complete && scene.naturalWidth>0){
      c.drawImage(scene,x0,y0,entry.w*view.s,entry.h*view.s);
      c.fillStyle="rgba(4,14,26,.23)";c.fillRect(0,0,w,h);
    }
    hits=[];
    const overview=layer==="city" && !district && list.length>85 && view.s<.27;
    const visible=overview?[]:list.filter(p=>p!==selected && p.id!==prefs.pin);
    if(layer==="city" && view.s<.63) {
      c.save();c.textAlign="center";c.lineJoin="round";
      for(const [name,poly] of Object.entries(db.regions)){
        const p=poly.map(([x,y])=>levelToScreen({x,y}));
        c.beginPath();
        for (const [x,y] of p)c.lineTo(x,y);
        c.closePath();c.strokeStyle=district===name?"#f8d796b0":"#edd69850";
        c.setLineDash([5,6]);c.lineWidth=1.2;c.stroke();c.setLineDash([]);
        if(!overview)continue;
        const x=p.reduce((n,v)=>n+v[0],0)/p.length,y=p.reduce((n,v)=>n+v[1],0)/p.length;
        const pins=list.filter(o=>o.kind==="entry"?o.name.startsWith(name):o.sub===name);
        if(!pins.length)continue;
        const label = name+"  "+pins.length;
        const fs=cap(Math.round(w/75),10,14);
        c.font='600 '+fs+'px "Microsoft YaHei UI",sans-serif';
        const rx=c.measureText(label).width/2+fs*.8,ry=fs+2;
        c.shadowColor="#07111ccc";c.shadowBlur=9;
        c.setLineDash([]);c.fillStyle="#0b1a29ec";c.strokeStyle="#e3bd78d9";c.lineWidth=1;
        c.beginPath();c.roundRect(x-rx,y-ry,rx*2,ry*2,4);c.fill();c.stroke();
        c.shadowBlur=0;c.fillStyle="#f5deaf";c.fillText(label,x,y+fs*.34);
        hits.push({district:name,pins,x,y,rx,ry});
      }
      c.restore();
    }

    const bins=new Map();
    const grid=view.s<.22?62:view.s<.42?45:view.s<.75?28:view.s<1.45?19:10;
    for(const p of visible) {
      const [x,y]=levelToScreen(p);
      if(x<-20 || y<-20 || x>w+20 || y>h+20)continue;
      const k=Math.floor(x/grid)+":"+Math.floor(y/grid);
      if(!bins.has(k))bins.set(k,[]);
      bins.get(k).push(p);
    }
    for(const pins of bins.values()) {
      const p=pins[0],cluster=pins.length>1;
      const x=pins.reduce((n,i)=>n+levelToScreen(i)[0],0)/pins.length;
      const y=pins.reduce((n,i)=>n+levelToScreen(i)[1],0)/pins.length;
      const r=cluster?Math.min(16,10+Math.log2(pins.length)):view.s<.45?8.2:10.2;
      marker(c,p,x,y,r,done.has(p.id),false,pins.length);
      hits.push({pins,x,y,r:r+3});
    }
    const target=byId.get(prefs.pin);
    if(target&&target.layer===layer&&last){
      const [a,b]=levelToScreen(last),[x,y]=levelToScreen(target);
      c.save();c.beginPath();c.moveTo(a,b);c.lineTo(x,y);c.setLineDash([5,6]);
      c.lineWidth=2;c.strokeStyle="#f8e4a9";c.stroke();c.restore();
    }
    if(layer==="city" && last){
      const [x,y]=levelToScreen(last);self(c,x,y,last.angle,!isFresh());
    }
    for(const p of new Set([target,selected])){
      if(!p || p.layer!==layer) continue;
      const [x,y]=levelToScreen(p);
      marker(c,p,x,y,12.5,done.has(p.id),true);
      hits.push({pins:[p],x,y,r:17});
    }
  }
  function hit(x,y){
    return hits.slice().reverse().find(m=>m.district ? Math.abs(m.x-x)<m.rx && Math.abs(m.y-y)<m.ry : Math.hypot(m.x-x,m.y-y)<=m.r);
  }
  let down=null;
  canvas.onpointerdown=e=>{
    if(e.button!==0)return;
    down={x:e.offsetX,y:e.offsetY,a:view.x,b:view.y,moved:false};
    canvas.setPointerCapture(e.pointerId);q("tip").hidden=true;
  };
  canvas.onpointermove=e=>{
    const x=e.offsetX,y=e.offsetY;
    if (down) {
      if(!down.moved && Math.hypot(x-down.x,y-down.y)<4)return;
      down.moved=true;focus=null;
      view.x=down.a-(x-down.x)/view.s;view.y=down.b-(y-down.y)/view.s;
      canvas.classList.add("drag");contain();schedule();return;
    }
    const target=hit(x,y);q("tip").hidden=!target;
    canvas.style.cursor=target?"pointer":"grab";
    if(target){
      const p=target.pins[0];
      set("tip",target.pins.length>1?target.pins.length+t(" points · click to expand"):desc(p)+" · "+(p.code||p.id));
      q("tip").style.left=Math.max(4,Math.min(x+14,canvas.clientWidth-q("tip").offsetWidth-8))+"px";
      q("tip").style.top=Math.max(8,y-46)+"px";
    }
  };
  canvas.onpointerup=e=>{
    if(!down)return;
    const wasMove=down.moved;down=null;
    canvas.classList.remove("drag");canvas.style.cursor="grab";
    if(wasMove)return;
    const target=hit(e.offsetX,e.offsetY);
    if(!target) {selectNone();return;}
    if(target.district){selectNone();district=target.district;q("region").value=district;rebuild();fit();return;}
    if(target.pins.length>1){
      selectNone();
      const mid={x:view.x+(target.x-canvas.clientWidth/2)/view.s,y:view.y+(target.y-canvas.clientHeight/2)/view.s};
      if(view.s>=5.9){
        rows=target.pins;q("results").replaceChildren();page=0;more();
        set("count",t("At this location ")+rows.length);message(t("Pick a point in the list"));choose(rows[0]);return;
      }
      center(mid,view.s*2.8);
    }else choose(target.pins[0]);
  };
  canvas.onpointercancel=()=>{down=null;canvas.classList.remove("drag");};
  canvas.onmouseleave=()=>{q("tip").hidden=true;};
  canvas.addEventListener("wheel",e=>{
    e.preventDefault();q("tip").hidden=true;
    zoom(Math.exp(-cap(e.deltaY,-250,250)*.0025),e.offsetX,e.offsetY);
  },{passive:false});
  q("in").onclick=()=>zoom(1.45);q("out").onclick=()=>zoom(1/1.45);
  q("fit").onclick=()=>{selectNone();district=q("region").value="";rebuild();fit();};
  q("floor").onchange=e=>{load(e.target.value);if(kind==="entry")kind="all";rebuild(true);};
  q("region").onchange=e=>{district=e.target.value;selectNone();rebuild();fit();};
  q("follow").onclick=showLocation;q("dismiss").onclick=selectNone;
  q("subtype").onchange=e=>{subtype=e.target.value;selectNone();rebuild();};
  q("all").onclick=()=>{
    kind="all";codeOnly=false;subtype="";district=q("region").value="";word=q("search").value="";
    selectNone();rebuild(true);fit();
  };
  q("codes").onclick=()=>{
    codeOnly=!codeOnly;kind=codeOnly?"safe":"all";subtype="";
    selectNone();rebuild(true);
  };
  q("search").oninput=e=>{word=e.target.value.trim().toLowerCase();selectNone();rebuild();};
  q("showDone").onchange=e=>save("showDone",e.target.checked);
  q("pinned").onclick=()=>choose(byId.get(prefs.pin),true);
  q("float").onclick=async ()=>{
    const wanted=!(prefs.enabled&&prefs.hud);
    if(!prefs.enabled)await save("enabled",true);
    await save("hud",wanted);
  };
  q("pin").onclick=async ()=>{
    if(!selected)return;
    if(selected.kind==="entry"){
      kind="all";codeOnly=false;subtype="";word=q("search").value="";
      load(selected.floor);rebuild(true);return;
    }
    if(selected.layer!=="city"){
      const street=selected.street;
      load("city");kind="entry";codeOnly=false;subtype="";word=q("search").value="";rebuild(true);
      center({x:street[0],y:street[1]},.89);
      message(t("Back on the surface. Door icons mark sewer entrances."));return;
    }
    const next=prefs.pin===selected.id?"":selected.id;
    await save("pin",next);
    if(prefs.pin===next)message(next?t("Pinned. The overlay shows directions on the surface."):t("Unpinned"));
  };
  q("done").onclick=async ()=>{
    const p=selected;
    if(!p || p.kind==="entry")return;
    await save("item",p.id);
    message(done.has(p.id)?t("Found · undo in details"):t("Marked as remaining"));
  };
  q("photo").onclick=()=>{
    if(selected?.pic){
      q("largepic").src=base+"refs/"+selected.pic;
      set("caption",desc(selected)+"　·　"+selected.id+"　　Gucia Library / 五号");
      q("preview").hidden=false;
    }
  };
  q("preview").onclick=()=>q("preview").hidden=true;
  q("close").onclick=()=>api.close();
  document.addEventListener("keydown",e=>{
    if(e.key==="Escape"){
      if(!q("preview").hidden){q("preview").hidden=true;return;}
      if(document.activeElement===q("search")&&q("search").value)return;
      api.close();return;
    }
    if(e.target.matches("input,select"))return;
    if(e.key==="+"||e.key==="=")zoom(1.25);
    if(e.key==="-")zoom(.8);
    if(e.key==="/"){e.preventDefault();q("search").focus();}
  });
  window.addEventListener("resize",()=>{contain();schedule();});
  api.onSettings(next=>refreshPrefs(next));
  api.onPose(onPose);api.onJump(launch);
  onPose(pose);launch(new URLSearchParams(location.search).get("kind")||"all");
})().catch(e=>{
  document.getElementById("signal").textContent=t("Could not load map");
  console.error(e);
});
