"""Optional camera-relative room guidance for Hilbert's Hotel."""
from lupa import lua54

ORIGINAL = """
local C, TagParamTemplate, TagQueueItemTemplate, TagInfoWrapTemplate, WorldDataClass, TickHandleNum
function C:OnCoreTick(DeltaTime)
  if not self.bInBigMap then
    for i = 1, TickHandleNum do
      self:HandleDequeueTag(self.TagQueue)
    end
  end
  if self.TagWhitelistQueue:Length() > 0 then
    local Num = self.bInBigMap and self.TagWhitelistQueue:Length() or 1
    for i = 1, Num do
      self:HandleDequeueTag(self.TagWhitelistQueue)
    end
  end
  if self.bNeedUpdate then
    self.bNeedUpdate = false
    self.Delegate_MapDataUpdated:Broadcast()
  end
  if self.bChangeUpdate then
    self.bChangeUpdate = false
    self:RebuildBigMapGrid()
  end
end
"""

HILBERT_EXPORT = r"""
  local hilbertOk, hilbertErr = pcall(function()
    if self.BureauHilbertCooldown then
      local remaining = self.BureauHilbertCooldown - DeltaTime
      self.BureauHilbertCooldown = remaining > 0 and remaining or nil
    end
    local elapsed = (self.BureauHilbertElapsed or 0) + DeltaTime
    self.BureauHilbertElapsed = elapsed
    if elapsed < 0.2 then return end
    self.BureauHilbertElapsed = elapsed < 0.4 and elapsed - 0.2 or 0

    local cur = _SP.ModuleManager and _SP.ModuleManager.CurrentModule
    local modules = cur and cur.SubModules
    local wanted = modules and modules.WantedPosterGameplay
    local data = _SP.DataManager
    local modes = data and data.DataEnumTypeConfig and data.DataEnumTypeConfig.WantedModeType
    local active = wanted and modes and modes.HilbertHotel and wanted:GetWantedMode() == modes.HilbertHotel
    if not active and not self.BureauHilbertActive then return end
    local seq = (self.BureauHilbertSeq or 0) + 1
    local function save(lines)
      local loader = _SP.LoadManager
      local body = table.concat(lines, "\n").."\nEnd\t"..#lines
      if loader:SaveStringToFile("LocalCache/BureauHilbertNav.txt", body, _SP.PathUtil.DirectoryType.Saved,
                                 loader.EncodingOptions.ForceUTF8WithoutBOM) ~= false then
        self.BureauHilbertSeq, self.BureauHilbertActive = seq, active or false
      end
    end
    if not active then
      save({"BureauHilbertNav\t1\t"..seq.."\tnone"})
      return
    end
    if _SP.SceneManager:IsLoading() or _SP.SceneManager:IsReturningToStartUp() then return end
    local system = wanted:GetGameplaySystem()
    local gameplay = system and system:GetGameplay()
    if not gameplay or not modules.RoleManager then return end
    local px, py, pz = modules.RoleManager:GetCurrentCharacterFeetLocation()
    local world = _SP.GetWorld()
    local camera = world and UE.UGameplayStatics.GetPlayerCameraManager(world, 0)
    local forward = camera and camera:GetActorForwardVector()
    if not px or not py or not pz or not forward then return end

    local function bit(value) return value and 1 or 0 end
    local function sortedKeys(rows)
      local keys = {}
      for id in pairs(rows) do keys[#keys+1] = id end
      table.sort(keys)
      return keys
    end
    local function xyz(v)
      if v then return v.X or v.x, v.Y or v.y, v.Z or v.z end
    end
    local step = gameplay:GetCurrentStepInfo() or {}
    local lines = {string.format("BureauHilbertNav\t1\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%.1f\t%.1f\t%.1f\t%.5f\t%.5f",
      seq, step.Step or 0, step.Status or 0, step.EventID or 0, bit(gameplay:IsInBattle()),
      bit(gameplay:IsInFightWorldState()), bit(gameplay:IsInTransmit()), bit(gameplay:AreGameplayRoomsReady()),
      px, py, pz, forward.X or forward.x, forward.Y or forward.y)}

    local tables = data.DBConfig.TableType
    local events = data:GetTable(tables.P_WantedPosterEventTable)
    local manager = gameplay.RogueTransmitManager
    local records = manager and manager.RecordsByNPCID or {}
    for _, id in ipairs(sortedKeys(records)) do
      local record = records[id]
      local target = record.TargetEventID or 0
      local event = events[target]
      -- The manager retains failed portal registrations even when no point was found.
      local point = record.SourcePointData or {}
      local rot = point.Rot or {}
      local x, y, z = xyz(point.Pos)
      local ex, ey = xyz(point.DoorTriggerExtent)
      lines[#lines+1] = string.format("D\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%.1f\t%.1f\t%.1f\t%.1f\t%.1f\t%.1f",
        id, target, event and event.WantedEventType or 0, bit(record.bPortalCreated),
        bit(manager:ShouldEnablePortal(record)), bit(record.bConsumed), bit(manager.SelectedNPCID == id),
        x or 0, y or 0, z or 0, rot.Yaw or rot.yaw or 0, ex or 0, ey or 0)
    end

    local actors = modules.InteractingObjectSubModule
    local npcTable = data:GetTable(tables.P_WantedPosterNPC)
    local npcs = gameplay.InstanceIDToNPCData or {}
    for _, instance in ipairs(sortedKeys(npcs)) do
      local npc = npcs[instance]
      local row = npcTable[npc.NPCTableID]
      local interact = npc.InteractingObjectInstanceID or 0
      -- Re-entry and rechallenge can spawn a starter that was hidden by default.
      local visible = row and row.Appearance and row.Appearance ~= 0
      local x, y, z = xyz(actors and interact > 0 and actors:GetInteractingObjectActorLocation(interact))
      if not x or not y or not z or (x == 0 and y == 0 and z == 0) then x, y, z = xyz(npc.Position) end
      lines[#lines+1] = string.format("N\t%d\t%d\t%d\t%d\t%d\t%.1f\t%.1f\t%.1f",
        instance, npc.NPCTableID, row and row.NPCType or 0, interact, bit(visible), x or 0, y or 0, z or 0)
    end

    local ui = actors and actors:GetSubModuleSystem("UIActionSystem")
    local ids, seen, selected = {}, {}, 0
    for _, row in ipairs(ui and ui:GetShowDataList() or {}) do
      -- The K2 list retains outgoing prompts until the animation finishes.
      if not row.NeedRemove and (not row.State or row.State < ui.SubModuleConfig.ShowState.OutStart)
          and row.InstanceID and row.InstanceID > 0 and not seen[row.InstanceID] then
        seen[row.InstanceID] = true
        ids[#ids+1] = row.InstanceID
        if ui:IsUIActionInstanceIDCurrentSelected(row.InstanceID) then selected = row.InstanceID end
      end
    end
    lines[#lines+1] = "U\t"..selected.."\t"..#ids.."\t"..table.concat(ids, ",")
    save(lines)
  end)
  if not hilbertOk then
    pcall(function()
      if self.BureauHilbertCooldown then return end
      self.BureauHilbertCooldown = 30
      local loader = _SP.LoadManager
      loader:SaveStringToFile("LocalCache/BureauHilbertError.txt", "BureauHilbertNav: "..tostring(hilbertErr),
                             _SP.PathUtil.DirectoryType.Saved, loader.EncodingOptions.ForceUTF8WithoutBOM)
    end)
  end
"""


def check(script):
    vm = lua54.LuaRuntime()
    vm.globals().code = script
    vm.execute("""
      _SP = {MakeClass=function() return {} end,CommonDefine={LuaFilePath={}},SPUtil={},
             DataManager={DataEnumTypeConfig={MapType={}}}}
      local C = assert(load(code,"map","b"))()
      local S = {bInBigMap=true,TagWhitelistQueue={Length=function() return 0 end}}
      local saves = 0
      _SP = {PathUtil={DirectoryType={Saved=1}},LoadManager={EncodingOptions={},
        SaveStringToFile=function(_,path,body)
          assert(path=="LocalCache/BureauHilbertNav.txt" and body:find("none"))
          saves=saves+1 return true
        end}}
      C.OnCoreTick(S,0.2)
      assert(saves==0)
      S.BureauHilbertActive=true
      C.OnCoreTick(S,0.2)
      C.OnCoreTick(S,0.2)
      assert(saves==1)
    """)


if __name__ == "__main__":
    from builder.lua_patch import build, replace_function
    patched = ORIGINAL.rstrip()[:-3] + HILBERT_EXPORT + "end"
    build("HilbertNav", "hilbert-nav", "s_CSM_M_Map",
          lambda b: replace_function(b, ORIGINAL, patched), check, "v1")
