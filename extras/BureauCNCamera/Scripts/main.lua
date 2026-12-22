-- CN Camera, UE4SS 4.0. Runs independently of Bureau. Only reflected camera requests.
local source = debug.getinfo(1, "S").source:gsub("^@", ""):gsub("\\", "/")
local root = assert(source:match("^(.*)/[^/]+/[^/]+$"), "Missing Scripts directory")
local function read(name)
    local f = io.open(root .. "/" .. name, "r")
    if not f then return end
    local s = f:read("l")
    f:close()
    return s
end
local last, heartbeat = "", 0
local function publish(s)
    local now = os.time()
    if s == last and now - heartbeat < 3 then return end
    local f = io.open(root .. "/status.txt", "w")
    if f then f:write(s, "\n"); f:close() end
    if last ~= s then print("[CN Camera] " .. s .. "\n") end
    last, heartbeat = s, now
end
local function valid(o) return o and o:IsValid() end
local function reflection(kind, name)
    local obj = StaticFindObject("/Script/SPGameFramework." .. name)
    if not valid(obj) then obj = FindObject(kind, name) end
    assert(valid(obj) and obj:GetFName():ToString() == name, "missing " .. name)
    return obj
end
local function enum(name, key)
    local value
    reflection("Enum", name):ForEachName(function(label, n)
        if label:ToString():match("([^:]+)$") == key then value = n end
    end)
    assert(math.type(value) == "integer" and value >= 0 and value < 256, "missing " .. key)
    return value
end
local function pitchConfig()
    local key, toggle
    reflection("ScriptStruct", "SPCameraBoneOverrideConfig"):ForEachProperty(function(p)
        local n = p:GetFName():ToString()
        local kind = p:GetFullName():match("^(%w+Property)")
        if n == "bPitchLimitOverride" and kind == "BoolProperty" then toggle = true end
        if (n == "PitchLimit" or n == "PitchLimitRange") and kind == "StructProperty"
            and p:GetStruct():GetFName():ToString() == "Vector2D" then key = n end
    end)
    assert(toggle and key, "pitch fields unavailable")
    return {
        ep = enum("EModifyCameraStateAvailableEPID", "VELOCITY_EXPLORE"),
        tag = enum("EStateModifyTag", "BattleFieldModify"),
        config = {bZoomResetEnabled = false, BoneOverrideConfig = {
            bPitchLimitOverride = true, [key] = {X = -89.9, Y = 89.9}
        }}
    }
end

local sys, pc, pawn, handle, reason, spec
local requested, uncertain = false, false
local function releasePitch()
    if handle then
        assert(sys:StopStateEntryPointModify(handle) == true, "pitch release failed")
        handle = nil
    end
end
local function setPitch(on)
    if uncertain then return "restart" end
    if not on then releasePitch(); return "off" end
    if not handle then
        spec = spec or pitchConfig()
        assert(sys.EnableStateEntryPointModify and sys.StopStateEntryPointModify, "no camera request API")
        -- Do not keep submitting overrides if the binding cannot return a usable handle.
        uncertain = true
        local result = sys:EnableStateEntryPointModify(spec.ep, spec.tag, spec.config, 0)
        if type(result) ~= "table" or not next(result) then return "restart" end
        handle, uncertain = result, false
    end
    return "sent"
end
local function setSolid(on)
    -- Use only Bureau's CameraDebugger reason. Do not release another camera's reasons.
    if on or requested then
        reason = reason or enum("ECameraIgnoreDitherReason", "CameraDebugger")
        assert(sys:SetIgnoreDither(on, reason) ~= false, "dither request rejected")
        requested = on
    end
    return on and "sent" or "off"
end
local warnings = {}
local function run(name, fn, ...)
    local ok, result = pcall(fn, ...)
    if ok then warnings[name] = nil; return result end
    if warnings[name] ~= result then
        print("[CN Camera] " .. name .. ": " .. tostring(result) .. "\n")
        warnings[name] = result
    end
    return "error"
end
local retry = 0
local function tick()
    local line = read("switches.txt") or ""
    local a,b = line:match("^([01])([01])$")
    if not a then line,a,b = "00","0","0" end
    if not valid(sys) then
        sys, pc, pawn, handle, requested, uncertain = nil, nil, nil, nil, false, false
    end
    if line == "00" and not handle and not requested and not uncertain then
        publish("00 off off")
        return
    end
    if not valid(sys) or not valid(pc) then
        if os.time() >= retry then
            retry = os.time() + 2
            if not valid(sys) then sys = FindFirstOf("SPCameraGameSystem") end
            if not valid(pc) then pc = FindFirstOf("SPPlayerController") end
        end
    end
    if not valid(sys) then publish(line .. " wait wait"); return end
    local current = valid(pc) and pc.Pawn or nil
    local id = valid(current) and current:GetFullName() or nil
    if pawn ~= id then
        if handle and run("release",releasePitch) == "error" then
            publish(line .. " error " .. run("solid",setSolid,b=="1" and id~=nil))
            return
        end
        pawn = id
    end
    local pitch = run("pitch",setPitch,a=="1" and id~=nil)
    local solid = run("solid",setSolid,b=="1" and id~=nil)
    if not id then
        if a=="1" and pitch=="off" then pitch="wait" end
        if b=="1" and solid=="off" then solid="wait" end
    end
    publish(line .. " " .. pitch .. " " .. solid)
end
LoopInGameThreadWithDelay(250, function()
    if run("tick", tick) == "error" then publish("?? error error") end
    return false
end)

-- Keep the camera independent of optional interface and wardrobe support.
local ok, visuals = pcall(dofile, root .. "/Scripts/visuals.lua")
if ok and type(visuals) == "function" then
    local player, nextSearch = nil, 0
    LoopInGameThreadWithDelay(250, function()
        local needHair = (read("visuals.txt") or ""):sub(3,4):find("1")
        if needHair and not valid(player) and os.time() >= nextSearch then
            nextSearch = os.time() + 2
            player = FindFirstOf("SPPlayerController")
        end
        run("visuals", visuals, root, read, run, player)
        return false
    end)
end
