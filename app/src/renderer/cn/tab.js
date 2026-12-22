"use strict";
window.cnView = (() => {
  const by=id=>document.getElementById(id);
  let stats=null,mode=false,mounted=false,failed=false,subscribed=false;
  let cn=true;
  const txt=(zh,en)=>cn?zh:en;
  const states={
    off:["已暂停","Paused"], waiting:["等待游戏","Waiting for game"], automation:["自动游玩中暂停","Paused during automation"],
    search:["等待地面小地图","Waiting for minimap"],found:["地面跟随","Following"],inactive:["等待游戏前台","In background"],
    size:["需要 16:9","Use 16:9"],capture:["等待画面","Waiting for frame"],error:["定位服务不可用","Reader unavailable"]
  };
  const classes={
    chest:["宝箱","Chests"],puzzle:["谜题与道具","Puzzles"],safe:["保险箱","Lockboxes"],post:["邮筒与包裹","Mail"],
    find:["收藏与图钉","Collectibles"],quest:["事件与委托","Events"],plant:["采集物","Materials"]
  };
  const label=(id,title,sub)=>'<label class="toggle native-row"><span class="native-copy"><span class="native-title">'+title+
    '</span><span class="native-desc">'+sub+'</span></span><input type="checkbox" id="'+id+'"><i class="track"></i></label>';
  function display(data) {
    if(data)stats=data;
    if(!stats||!mounted)return;
    const lens=stats.lens;
    const messages={missing:"CN Camera is not installed",idle:"Waiting for game",pending:"Waiting for script",
      wait:"Waiting for character",sent:"Request sent",off:"Off",error:"Check UE4SS log",restart:"Restart game"};
    for (const [id,key,num] of [["cnPitch","pitch",0],["cnSolid","solid",1]]) {
      const box=by(id), badge=by(id+"State");
      box.checked=!!lens?.[key];box.disabled=!lens?.installed;
      const state=lens?.state[num]||"missing";
      badge.textContent=t(messages[state]);
      badge.className="pill "+(state==="sent"?"on":state==="error"||state==="restart"?"err":"pending");
    }
    by("cnLensNote").textContent=lens?.installed?t("Uses UE4SS. Turning both options off does not unload it."):"";
    const phase=stats.enabled?stats.phase:"off";
    by("cnSignal").textContent=txt(...(states[phase]||states.waiting));
    by("cnSignal").className="pill "+(phase==="found"?"on":phase==="error"?"err":"pending");
    by("cnLive").checked=stats.enabled;by("cnHud").checked=stats.hud;
    by("cnHud").disabled=!stats.enabled;
    by("cnSide").textContent=stats.side==="right"?txt("浮窗在右","Right side"):txt("浮窗在左","Left side");
    by("cnAlign").textContent=stats.rotate===false?txt("固定北向","North up"):txt("随小地图转动","Rotate with map");
    by("cnCount").textContent=stats.done+" / "+stats.total+txt(" 已收集"," collected");
    by("cnKey").textContent=stats.hot?"Alt + M":txt("打开地图","Open map");
    by("cnKeys").textContent=stats.hot?txt("游戏中按 Alt + M 开关地图，按 Esc 返回。","Alt + M opens the map in game. Esc closes it.")
      :txt("在这里打开地图，或在游戏前台按 Alt + M。按 Esc 返回。","Use this button or Alt + M in game if available.");
    by("cnKinds").querySelectorAll("button").forEach(b=>{
      b.classList.toggle("active",stats.kinds.includes(b.dataset.key));
      b.setAttribute("aria-pressed",String(stats.kinds.includes(b.dataset.key)));
    });
  }
  function problem(){
    failed=true;
    if (by("cnSignal"))by("cnSignal").textContent=txt("地图加载失败","Guide unavailable");
  }
  function send(key,value){window.cnGuide.set(key,value).then(display).catch(problem);}
  function open(kind="all") {window.cnGuide.open(kind).catch(problem);}
  function mount(){
    if(mounted) return;
    const section=document.createElement("section");section.id="cnPanel";
    section.innerHTML='<button id="cnEnter"><span class="cnHead">'+txt("国服探索地图","CN field map")+
      ' <em class="pill" id="cnSignal"></em></span><span id="cnCount"></span><strong id="cnKey"></strong></button>'+
      '<div class="cnJump"><button class="flat" data-type="chest">'+txt("探索宝箱","Chests")+
      '</button><button class="flat" data-type="puzzle">'+txt("谜题点位","Puzzles")+
      '</button><button class="flat" data-type="codes">'+txt("保险箱密码","Safe codes")+'</button></div>'+
      '<p id="cnKeys"></p>'+
      label("cnLive",txt("地面自动定位","City tracking"),txt("只读取游戏前台的小地图。自动游玩时暂停，地下请手动选层。","Uses the visible minimap. Pauses for bots. Choose underground floors manually."))+
      label("cnHud",txt("附近点位浮窗","Nearby markers"),txt("显示未收集的目标与附近密码，点击可穿透。","Shows pins and nearby safe codes. Clicks pass through."))+
      '<div id="cnSub"><b>'+txt("浮窗筛选","Overlay filters")+'</b><button class="flat" id="cnAlign"></button><button class="flat" id="cnSide"></button></div>'+
      '<div id="cnKinds"></div>'+
      '<div id="cnCamera"><b>'+t("Camera and characters")+'</b>'+
      label("cnPitch",t("Free camera pitch"),t("Exploration pitch up to ±89.9°. Keeps your zoom and field of view."))+
      label("cnSolid",t("Solid characters"),t("Keep characters and NPCs visible at close range, including observe view."))+
      '<small id="cnLensNote"></small></div>';
    for (const [id,key] of [["cnPitch","pitch"],["cnSolid","solid"]]) {
      const box=section.querySelector("#"+id);
      const badge=document.createElement("em");
      badge.id=id+"State";badge.className="pill";
      box.parentElement.querySelector(".native-title").append(badge);
      box.onchange=async()=>{
        box.disabled=true;
        try { display(await window.cnGuide.camera(key,box.checked)); }
        catch { display(stats);by("cnLensNote").textContent=t("Could not save camera options"); }
      };
    }
    by("view-gameplay").querySelector("h3").after(section);
    for(const [id,v] of Object.entries(classes)){
      const b=document.createElement("button");b.dataset.key=id;b.textContent=txt(...v);
      b.onclick=()=>{if(!stats)return;const k=new Set(stats.kinds);k.has(id)?k.delete(id):k.add(id);send("kinds",[...k]);};
      by("cnKinds").append(b);
    }
    by("cnLive").onchange=e=>send("enabled",e.target.checked);
    by("cnHud").onchange=e=>send("hud",e.target.checked);
    by("cnAlign").onclick=()=>send("rotate",stats?.rotate===false);
    by("cnSide").onclick=()=>send("side",stats?.side==="right"?"left":"right");
    by("cnEnter").onclick=()=>open();
    section.querySelectorAll("[data-type]").forEach(b=>b.onclick=()=>open(b.dataset.type));
    mounted=true;display(stats);
    window.cnGuide.init().then(display).catch(problem);
    if(!subscribed){window.cnGuide.onChange(display);subscribed=true;}
  }
  function sync(s, lang, native, modded, launching, switchView){
    const active=!!window.cnGuide && s.cnClient && !native.auroraMode;
    const changed=mode!==active;
    if(mounted && cn!==(lang==="zh")){
      by("cnPanel").remove();mounted=false;
    }
    mode=active;cn=lang==="zh";
    document.body.classList.toggle("cnActive",active);
    if(!active)return changed;
    mount();
    if(failed)problem();
    if(modded || launching || s.stale || s.lastError || !native.gameFound) return changed;
    by("folder").textContent=txt("国服客户端","CN client");
    if(Object.values(native.mods || {}).some(m=>m.staged)) return changed;
    by("loadoutTitle").textContent=txt("国服玩法","CN gameplay");
    const chips=by("chips");
    if(!chips.querySelector("[data-cn]")){
      chips.replaceChildren();
      for(const [kind,name] of [["all",txt("探索地图","Map")],["puzzle",txt("谜题点位","Puzzles")],["codes",txt("保险箱密码","Safe codes")]]){
        const b=document.createElement("button");b.dataset.cn=kind;b.textContent=name;b.onclick=()=>{switchView("gameplay");open(kind);};
        chips.append(b);
      }
    }
    by("footPatch").textContent=txt("国服 · 标准启动","CN · Standard Launch");
    return changed;
  }
  return {sync,isActive:()=>mode};
})();
