"""Build the exploration marker mod: the nearest unfinished one-time finds get the quest-style world marker.

Covers chests, lost packages, mini-games (POI tasks) and locked Cognito Pins. The game loads which of the first three
are done for every district of the current city at login, so they work city-wide; pins only while on the minimap.

The marker shows direction, height and distance, also through walls. It patches the minimap's Refresh and uses
the game's own navigation points (type Default, which the game neither saves nor sends to the server).

It also saves what is left per district to the game's Saved/LocalCache/BureauExploration.txt for the Bureau's checklist.

While <game>/SilverPalace/Saved/Bureau/chestMarkers.off exists, the running game hides them (the Bureau's switch writes it).

  python -m builder.chest_markers
"""

from lupa import lua54
from builder.lua_patch import build, off_check, replace_function

COUNT = 5  # markers at once; some spots have 25 chests alone within 80 m
NEAR = 10000  # cm; when nothing is this close, only the single nearest find in the city is marked

# The game's function as decompiled, after the script's own top-level locals; %s is where the new lines go.
FUNCTION = """local C = {}
local MiniMapEnum = _SP.DataManager.DataEnumTypeConfig.MapType.MiniMap
local BigMapEnum = _SP.DataManager.DataEnumTypeConfig.MapType.BigMap
local ResetTable = _SP.SPUtil.ResetTable
local SPUILib = UE.USPUIFunctionLibrary
function C:Refresh(DeltaTime, MapPos, ViewSize)
  self.ViewSize = ViewSize
  if self.bMapViewRefreshed then
    self.MapView:ArrangeBackground()
  end
  for IconObject, _ in pairs(self.TickQueue) do
    IconObject:OnTick(DeltaTime)
  end
  self.MapDuctMgr:OnTick(DeltaTime)
  if self.PendingCreatePoolNum > 0 then
    return
  end
  local bNeedRefreshTag = self.bMapViewRefreshed or self.bMapDataUpdated
  if self.MapType == BigMapEnum then
    bNeedRefreshTag = true
  end
  if bNeedRefreshTag then
    self.bMapViewRefreshed = false
    self.bMapDataUpdated = false
    self.MapTileMgr:OnRefreshUpdate(MapPos.X, MapPos.Y, ViewSize.X, ViewSize.Y)
    self:RefreshTrackTag()
    self:RefreshTagByMapPos(MapPos, ViewSize)
  end
  self.IndoorUIMgr:OnTick(DeltaTime, ViewSize, bNeedRefreshTag)
  self.MapTileMgr:OnTick(DeltaTime)
  self:HandleTagWrapRelease()
  self:CheckTagPoolNumAndExpansion()
  if self.WaitHandle then
    self:HandleWaiting()
  end
%s end
return C
"""
# Icons: 101033 chest, 72 lost package, 7 locked Cognito Pin. Collection status: 0 locked, 1 can be collected, 2+ done.
# The mini-game being played already has the game's own marker. The stealth and soft-guidance markers share Default's
# exclusive group, and setting one kind removes the other, so these markers wait while one of those is on screen.
ADDED = """
  self.ChestTime = (self.ChestTime or 0) + DeltaTime
  if self.MapType ~= MiniMapEnum or self.ChestTime < 0.5 then
    return
  end
  self.ChestTime = 0
  pcall(function()
    local Enum = _SP.DataManager.DataEnumTypeConfig
    local Type = Enum.NavType.Default
    local Main = _SP.ModuleManager.CurrentModule
    local NavModule = Main.SubModules.NavigationSubModule
    local Nav = NavModule and NavModule.SubSystems.Navigation
    if not Nav or (Nav.CurMutexGroupMap[Nav:GetMutexGroup(Type)] or Type) ~= Type then
      return
    end
    local Finds, Keep = {}, {}
    local Hidden, Left = HIDDEN, nil
    self.ListTime = (self.ListTime or 10) + 0.5
    if self.ListTime >= 10 and Nav.CurPlayerPos.X ~= 0 then
      self.ListTime, Left = 0, {}
    end
    local function Count(District, Kind, Open, Total)
      local Key = District .. "\\t" .. Kind
      local Row = Left[Key] or {0, 0}
      Left[Key] = {Row[1] + Open, Row[2] + Total}
    end
    if Nav.CurPlayerPos.X ~= 0 and (Left or not Hidden) then
      local Player, Region = Nav.CurPlayerPos, Nav.WorldRegionModule
      local Here, Same = Region:GetCurrentWorldID(), {}
      setmetatable(Same, {__index = function(_, World)
        Same[World] = Region:IsWorldBelongSame(Here, World)
        return Same[World]
      end})
      local function Add(ID, Icon, X, Y, Z, World, Locked)
        local DX, DY, DZ = X - Player.X, Y - Player.Y, Z - Player.Z
        local Dist = DX * DX + DY * DY + DZ * DZ
        if not Hidden and Same[World] and not (Locked and Dist > NEAR * NEAR) then
          Finds[#Finds + 1] = {ID = ID, Icon = Icon, X = X, Y = Y, Z = Z, World = World, Dist = Dist}
        end
      end

      local Collect = Main:GetSubModule("CollectionObjectSystem")
      local Items = Collect and Collect.SubSystems.WorldCollectionSystem
      if Items and Items.WorldCollectObjTable then
        if self.FindItems ~= Items then
          self.FindItems, self.FindIDs = Items, {}
          for ID, Data in pairs(Items.WorldCollectObjTable) do
            local Config = Items.CollectionObjectTable[Data.TemplateID]
            local Icon = Config and (Config.IconID == 3 and 101033 or Config.IconID == 2 and 72)
            local World = Icon and Region:GetWorldID(Data.ClientBlockID)
            if World then
              self.FindIDs[ID] = {Icon = Icon, World = World, Block = Data.BlockID}
            end
          end
        end
        local Synced = Collect.SubSystems.CollectionSystem.SyncedCollectionMapIDs
        for ID, Find in pairs(self.FindIDs) do
          local Item = Items:GetStaticItemInfo(ID)
          local Open = Item and Synced[Find.Block] and Item.status < 2
          if Left and Synced[Find.Block] and Same[Find.World] then -- the game drops the Item once it is collected
            Count(Find.Block, Find.Icon == 72 and "Lost packages" or "Chests", Open and 1 or 0, 1)
          end
          if Open then
            Add(ID, Find.Icon, Item.location.x, Item.location.y, Item.location.z, Find.World, Item.status == 0)
          end
        end
      end

      local TaskModule = Main:GetSubModule("POITaskModule")
      local Tasks = TaskModule and TaskModule.SubSystems.POITask
      if Tasks and Tasks.TaskInfoSystem then
        self.FindPlaces = self.FindPlaces or {}
        for ID, Icon in pairs(Tasks.UnlockPOITaskTable) do
          local Place = self.FindPlaces[ID]
          if Place == nil then
            local Task = not Tasks:IsHuntPOITask(ID) and Tasks:GetPOITaskUIData(ID)
            local X, Y, Z = string.match(Task and Task.POI_Point or "", "([^,]+),([^,]+),([^,]+)")
            Place = Z and Task.WorldID and {X = tonumber(X), Y = tonumber(Y), Z = tonumber(Z), World = Task.WorldID,
              District = Task.SubregionID, Name = Task.task_name} or false
            self.FindPlaces[ID] = Place
          end
          if Place and Icon > 0 and ID ~= TaskModule:GetCurActivePOITaskID()
            and not Tasks.TaskInfoSystem:IsTaskFinished(Enum.EGameTaskType.POIQuest, ID) then
            Add(ID, Icon, Place.X, Place.Y, Place.Z, Place.World)
            if Left and Place.District and Place.Name and Same[Place.World] then
              Count(Place.District, _SP.MultiLanguageManager:GetLanguageTransData(Place.Name), 1, 0)
            end
          end
        end
      end

      for ID, Icon in pairs(self.TagWidgetTable[Enum.MapTagType.Teleport] or {}) do
        local Tag = Icon.TagInfoWrap.TagInfo
        if Tag.IconID == 7 then
          Add(ID, 7, Tag.LocationX, Tag.LocationY, Tag.LocationZ, Tag.MapID)
        end
      end
      table.sort(Finds, function(A, B) return A.Dist < B.Dist end)
    end
    for i = 1, math.min(#Finds, COUNT) do
      if i == 1 or Finds[i].Dist <= NEAR * NEAR then
        Keep[Finds[i].ID] = Finds[i]
      end
    end
    for ID, Point in pairs(Nav.NavPoints[Type] or {}) do
      if Point.FindIcon and (not Keep[ID] or Keep[ID].Icon ~= Point.FindIcon) then
        Nav:RemoveNavigationPoint(Type, ID, true)
      end
    end
    for ID, Find in pairs(Keep) do
      if not Nav:GetNavPointInfo(Type, ID) then
        local Param = Nav:GetNavParam()
        Param.WorldID = Find.World
        Param.LocationX, Param.LocationY, Param.LocationZ = Find.X, Find.Y, Find.Z
        Param.IconPath = self.MapUIModule:GetIconPath(Find.Icon)
        Param.bAutoExitNav = false
        Param.bDisableNewLog = true
        Nav:SetNavigationPoint(Type, ID, Param)
        Nav:GetNavPointInfo(Type, ID).FindIcon = Find.Icon
      end
    end
    if Left and next(Left) then
      local Lines = {}
      for Key, Row in pairs(Left) do
        local ID, Kind = string.match(Key, "(%d+)\\t(.*)")
        local District = _SP.DataManager:GetTableRowByID(_SP.DataManager.DBConfig.TableType.C_SubRegionData, tonumber(ID))
        if District then
          local Name = _SP.MultiLanguageManager:GetLanguageTransData(District.NameID)
          Lines[#Lines + 1] = table.concat({Name, Kind, Row[1], Row[2]}, "\\t")
        end
      end
      table.sort(Lines)
      local List = table.concat(Lines, "\\n")
      if List ~= self.SavedList then
        self.SavedList = List
        _SP.LoadManager:SaveStringToFile("LocalCache/BureauExploration.txt", List, _SP.PathUtil.DirectoryType.Saved, _SP.LoadManager.EncodingOptions.ForceUTF8WithoutBOM)
      end
    end
  end)
""".replace("COUNT", str(COUNT)).replace("NEAR", str(NEAR)).replace("HIDDEN", off_check("chestMarkers"))


def patch(original):
    return replace_function(original, FUNCTION % "", FUNCTION % ADDED)


def check(script):
    """Run the patched script in Lua 5.4 against stand-ins for the game's objects."""
    lua = lua54.LuaRuntime()
    lua.execute("""
    local nop = function() end
    pcall = function(f) return true, f() end  -- errors must fail this check
    Nav = {
      CurMutexGroupMap = {}, CurPlayerPos = {X = 1, Y = 0, Z = 0}, NavPoints = {[1] = {[77] = {}}},
      GetMutexGroup = function() return 1 end,
      GetNavParam = function() return {} end,
      GetNavPointInfo = function(s, t, id) return s.NavPoints[t][id] end,
      SetNavigationPoint = function(s, t, id, p) s.NavPoints[t][id] = p end,
      RemoveNavigationPoint = function(s, t, id) s.NavPoints[t][id] = nil end,
      WorldRegionModule = {
        GetCurrentWorldID = function() return 100 end,
        GetWorldID = function(_, block) return block // 1000 end,
        IsWorldBelongSame = function(_, a, b) return a == b end,
      },
    }
    Status, Tasks, Done, Gone = {}, {}, {}, {}
    local Places = {}
    local Items = {WorldCollectObjTable = {}, CollectionObjectTable = {[200] = {IconID = 3}, [3002] = {IconID = 2}, [9] = {}}}
    function Items:GetStaticItemInfo(id)
      local d = self.WorldCollectObjTable[id]
      return not Gone[id] and {status = Status[id], block_id = d.BlockID, location = {x = d.PosX, y = 0, z = d.PosZ}}
    end
    function Item(id, template, x, z, block)
      Status[id] = 1
      Items.WorldCollectObjTable[id] = {TemplateID = template, PosX = x, PosZ = z, BlockID = block, ClientBlockID = block}
    end
    function Task(id, x, icon)
      Tasks[id], Places[id] = icon, {POI_Point = x .. ".5,0,0", WorldID = 100, SubregionID = 100001, task_name = 500 + id % 2}
    end
    local Modules = {
      CollectionObjectSystem = {SubSystems = {WorldCollectionSystem = Items, CollectionSystem = {SyncedCollectionMapIDs = {[100001] = true}}}},
      POITaskModule = {GetCurActivePOITaskID = function() return Playing end, SubSystems = {POITask = {
        UnlockPOITaskTable = Tasks, IsHuntPOITask = function(_, id) return id == 39 end,
        GetPOITaskUIData = function(_, id) return Places[id] end,
        TaskInfoSystem = {IsTaskFinished = function(_, _, id) return Done[id] end},
      }}},
    }
    _SP = {
      SPUtil = {}, ModuleManager = {CurrentModule = {SubModules = {NavigationSubModule = {SubSystems = {Navigation = Nav}}},
        GetSubModule = function(_, name) return Modules[name] end}},
      DataManager = {DataEnumTypeConfig = {MapType = {BigMap = 1, MiniMap = 2}, NavType = {Default = 1},
        EGameTaskType = {POIQuest = 2}, MapTagType = {Teleport = 16}},
        DBConfig = {TableType = {C_SubRegionData = "C_SubRegionData"}},
        GetTableRowByID = function(_, t, id) return t == "C_SubRegionData" and id == 100001 and {NameID = 7} or nil end},
      MultiLanguageManager = {GetLanguageTransData = function(_, id) return ({[7] = "Boutique", [500] = "Maze", [501] = "Grid"})[id] end},
      PathUtil = {DirectoryType = {Saved = "S"}, CombinePathByType = function(p) return p end},
      LoadManager = {EncodingOptions = {ForceUTF8WithoutBOM = 4},
        SaveStringToFile = function(_, path, s, dir, enc) List, Saves = s, (Saves or 0) + 1 end},
    }
    UE = {UBlueprintPathsLibrary = {FileExists = function() return Off end}}
    View = {
      MapType = 2, TickQueue = {}, PendingCreatePoolNum = 0, TagWidgetTable = {[16] = {}},
      MapDuctMgr = {OnTick = nop}, IndoorUIMgr = {OnTick = nop}, MapTileMgr = {OnTick = nop},
      HandleTagWrapRelease = nop, CheckTagPoolNumAndExpansion = nop,
      MapUIModule = {GetIconPath = function(_, id) return "icon" .. id end},
    }
    function Pin(id, x, icon)
      View.TagWidgetTable[16][id] = {TagInfoWrap = {TagInfo = {MapID = 100, IconID = icon, LocationX = x, LocationY = 0, LocationZ = 0}}}
    end
    function Shown(time)
      Class.Refresh(View, time or 1, nil, nil)
      local ids = {}
      for id in pairs(Nav.NavPoints[1]) do ids[#ids + 1] = id end
      table.sort(ids)
      return table.concat(ids, ",")
    end""")
    g = lua.globals()
    g.Class = lua.eval('function(code) return assert(load(code, "x", "b"))() end')(script)
    g.Item(11, 200, 100, 900, 100001)  # chest high above
    g.Item(12, 3002, 200, 0, 100001)  # lost package
    g.Item(13, 9, 10, 0, 100001)  # some plant
    g.Item(14, 200, 20, 0, 100002)  # chest in a district whose status is unknown
    g.Item(15, 200, 5000, 0, 100001)  # sixth nearest
    g.Item(16, 200, 90000, 0, 100001)  # far away
    g.Item(17, 200, 80000, 0, 100001)  # nearer, but locked
    g.Status[17] = 0
    g.Task(31, 300, 73)  # undiscovered mini-game
    g.Task(32, 400, 101040)  # nightmare
    g.Task(39, 5, 12)  # bounty hunt
    g.Pin(51, 500, 7)  # locked Cognito Pin
    g.Pin(52, 1, 8)  # unlocked
    assert g.Shown(0.1) == "77"  # twice a second is enough
    assert g.Shown() == "11,12,31,32,51,77"  # 77 is another system's
    assert g.List == "Boutique\tChests\t4\t4\nBoutique\tGrid\t1\t0\nBoutique\tLost packages\t1\t1\nBoutique\tMaze\t1\t0"
    points = g.Nav.NavPoints[1]
    assert points[12].WorldID == 100 and points[12].IconPath == "icon72" and points[31].LocationX == 300.5
    g.Status[12] = 2  # collected
    g.Gone[12] = True
    assert g.Shown() == "11,15,31,32,51,77"
    g.Tasks[31] = 13  # discovered: the icon follows
    assert g.Shown() == "11,15,31,32,51,77" and points[31].IconPath == "icon13"
    g.Playing = 31
    assert g.Shown() == "11,15,32,51,77"
    g.Done[31] = g.Done[32] = True
    g.Status[11] = g.Status[15] = 2
    g.View.TagWidgetTable[16] = None
    assert g.Shown() == "16,77"  # nothing near: the nearest one anywhere that can be opened
    g.Off = True  # switched off in the Bureau
    assert g.Shown() == "77"
    assert g.Saves == 1
    for _ in range(20):
        g.Shown()
    assert g.Saves == 2 and g.List == "Boutique\tChests\t2\t4\nBoutique\tLost packages\t0\t1"  # still saved while hidden
    g.Off = False
    assert g.Shown() == "16,77"
    g.Nav.CurMutexGroupMap[1] = 30  # soft guidance is showing
    g.Status[16] = 2
    assert g.Shown() == "16,77"
    g.Nav.CurMutexGroupMap[1] = None
    assert g.Shown() == "77"


if __name__ == "__main__":
    build("ChestMarkers", "chest-markers", "lt_Common_MapUI_MapViewMgr", patch, check, "v6")
