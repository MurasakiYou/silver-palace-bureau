-- Optional presentation controls. No asset replacements. Restore only properties we changed.
local function valid(o) return o and o:IsValid() end
local function near(a,b) return math.abs(a-b) < 0.001 end
-- The HUD replaces its info panel after loading screens and animates its
-- opacity on show. Retain the last opacity set by the game, never the UID.
local function readOpacity(w)
    if w.GetRenderOpacity then return w:GetRenderOpacity() end
    return w.RenderOpacity
end
local function opacity(w)
    local old
    local function hide()
        local current = readOpacity(w)
        assert(type(current) == "number", "No HUD opacity")
        if current ~= 0 then
            old = current
            w:SetRenderOpacity(0)
        end
        assert(readOpacity(w) == 0, "HUD opacity rejected")
    end
    hide()
    return function()
        if old and readOpacity(w) == 0 then w:SetRenderOpacity(old) end
    end, hide
end
local function hideInfo(panel, visit)
    local label = panel:GetFullName()
    if label:find("Default__",1,true) or label:find("WidgetTree_Archetype",1,true) then return end
    -- The entire bottom bar includes UID, ping, signal icons and separator.
    -- Do not touch profile screens, nameplates or other HUD widgets.
    local ok = pcall(visit,panel,"info",opacity)
    if ok then return end
    local uid, signal = false, false
    for _,name in ipairs({"Txt_UIDContent", "Txt_UIDDesc", "Img_Line", "WidgetSwitcher_Signal",
                          "Text_Signal_Green", "Text_Signal_Red", "Text_Signal_Yellow",
                          "Image_Signal_Green", "Image_Signal_Red", "Image_Signal_Yellow"}) do
        local found, child = pcall(function() return panel[name] end)
        if found and valid(child) then
            visit(child,name,opacity)
            if name == "Txt_UIDContent" then uid = true end
            if name == "WidgetSwitcher_Signal" then signal = true end
        end
    end
    assert(uid and signal, "Incomplete bottom player info widget")
end
local function enlarge(w)
    local scale = w.RenderTransform.Scale
    local x,y = scale.X,scale.Y
    if x <= 0 or y <= 0 then return end
    w:SetRenderScale({X=x*1.2,Y=y*1.2})
    return function()
        local current = w.RenderTransform.Scale
        if near(current.X,x*1.2) and near(current.Y,y*1.2) then
            w:SetRenderScale({X=x,Y=y})
        end
    end
end

local dialogue = {
    "UMG_Scenario_Dialogue_C", "UMG_Scenario_DialogueB_C",
    "UMG_Scenario_DialogueF1_C", "UMG_Scenario_DialogueF1_2_C"
}
local function widgets(slot, visit)
    if slot == 1 then
        for _,w in pairs(FindAllOf("UMG_Common_BottomPlayerInfo_C") or {}) do
            if valid(w) then hideInfo(w,visit) end
        end
        return
    end
    for _,class in ipairs(dialogue) do
        for _,panel in pairs(FindAllOf(class) or {}) do
            if valid(panel) then
                for _,name in ipairs({"SPRichTextBlock_Hypertext","SPRichTextBlock_Hypertext_1",
                                      "SPRichTextBlock_Hypertext_2"}) do
                    local ok,w = pcall(function() return panel[name] end)
                    if ok and valid(w) then visit(w,name,enlarge) end
                end
            end
        end
    end
end

local tail = {}
for i=1,7 do tail[i] = "dyn_longhair"..i.."_03_m" end
local function hideBone(mesh, name)
    local bone = FName(name)
    if mesh:GetBoneIndex(bone) < 0 or mesh:IsBoneHiddenByName(bone) then return end
    mesh:HideBoneByName(bone,0)
    if mesh:IsBoneHiddenByName(bone) then
        return function() mesh:UnHideBoneByName(bone) end
    end
end
local function hair(slot, pc, visit)
    if not valid(pc) or not valid(pc.Pawn) or not pc:IsLocalController() then return end
    local class = StaticFindObject("/Script/Engine.SkeletalMeshComponent")
    if not valid(class) then return end
    for _,mesh in pairs(pc.Pawn:K2_GetComponentsByClass(class) or {}) do
        if valid(mesh) then
            local material = mesh:GetMaterial(0)
            -- Only accept Munin's default hair. Never modify the body or a different character.
            if valid(material) and material:GetFullName():find("MuninDefault_C_Hair01",1,true) then
                for _,name in ipairs(slot == 3 and tail or {"dyn_wavyhair_01_r"}) do
                    visit(mesh,name,hideBone)
                end
            end
        end
    end
end

local owned = {{},{},{},{}}
local function update(slot, enabled, pc)
    local changed, seen = owned[slot], {}
    local function visit(object, part, apply)
        local id = object:GetFullName() .. ":" .. part
        seen[id] = true
        local entry = changed[id]
        if entry and valid(entry.object) then
            if entry.refresh then entry.refresh() end
            return
        end
        local undo,refresh = apply(object, part)
        if undo then changed[id] = {object=object,undo=undo,refresh=refresh} end
    end
    if enabled then
        if slot <= 2 then widgets(slot,visit) else hair(slot,pc,visit) end
    end
    for id,entry in pairs(changed) do
        if not valid(entry.object) then changed[id] = nil
        elseif not seen[id] then entry.undo(); changed[id] = nil end
    end
    if not enabled then return "off" end
    if not next(changed) then return "wait" end
    return slot == 1 and "hidden" or "sent"
end

local lastStatus, lastWrite, pass = "", 0, 0
local saved = {}
return function(root, read, run, pc)
    local bits = read("visuals.txt") or ""
    if not bits:match("^[01][01][01][01]$") then bits = "0000" end
    local status = {bits}
    pass = pass + 1
    for i=1,4 do
        local on = bits:sub(i,i) == "1"
        if i==1 or pass%4==1 or not on or saved[i]=="off" then
            saved[i] = run("visual"..i,update,i,on,pc)
        end
        status[i+1] = saved[i]
    end
    local line = table.concat(status," ")
    if line == lastStatus and os.time()-lastWrite < 3 then return end
    lastWrite,lastStatus = os.time(),line
    local f = io.open(root.."/visual-status.txt","w")
    if f then f:write(line,"\n");f:close() end
end
