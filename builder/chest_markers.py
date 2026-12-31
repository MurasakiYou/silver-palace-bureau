"""Build the exploration marker mod: the nearest unfinished one-time finds get the quest-style world marker.

Covers selected static collections, Compendium conversations, mini-games (POI tasks) and locked Cognito Pins.
Pins are available only while on the minimap.

The marker shows direction, height and distance, also through walls. It patches the minimap's Refresh and uses
the game's own navigation points (type Default, which the game neither saves nor sends to the server).

It also saves what is left per district to the game's Saved/LocalCache/BureauExploration.txt for the Bureau's checklist.

While <game>/SilverPalace/Saved/Bureau/chestMarkers.off exists, the running game hides them (the Bureau's switch writes it).

  python -m builder.chest_markers
"""

import json
from lupa import lua54
from builder.gift_guide import GAME, load
from builder.lua_patch import build, off_check, replace_function
from builder.ui_pak import Pak

COUNT = 5  # markers at once; some spots have 25 chests alone within 80 m
NEAR = 10000  # cm; when nothing is this close, only the single nearest find in the city is marked


def unplaced():
    """Collection IDs in the game's table that no scene file places, so the game never spawns them."""
    pak, placed = Pak(GAME / "Content/Paks/pakchunk0-Project-WindowsClient.pak"), set()
    for f in pak.files:
        if "/CollectionObjectEditMode/" in f and f.endswith("_WB.json"):
            placed.update(json.loads(pak.read(f).decode("utf-8-sig"))["instanceIds"])
    table = {dict(row)[1] for row in load(["p_worldcollectobjtable"])["p_worldcollectobjtable"]}
    missing = sorted(table - placed)
    assert len(missing) < 50, f"{len(missing)} of {len(table)} unplaced: the scene files moved or changed format"
    return missing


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
    local function Count(District, Kind, Open, Total, Sewer)
      local Key = (Sewer and "1" or "0") .. "\\t" .. District .. "\\t" .. Kind
      local Row = Left[Key] or {0, 0}
      Left[Key] = {Row[1] + Open, Row[2] + Total}
    end
    if Nav.CurPlayerPos.X ~= 0 and (Left or not Hidden) then
      local Player, Region = Nav.CurPlayerPos, Nav.WorldRegionModule
      local Here, Same = Region:GetCurrentWorldID(), {}
      local Host = Region.GetCurrentHostWorldID and Region:GetCurrentHostWorldID() or 0
      if Host == 0 then Host = Here end
      local Layer = (self.QueryMapID and self.QueryMapID ~= 0) and self.QueryMapID or Here
      setmetatable(Same, {__index = function(_, World)
        Same[World] = Region:IsWorldBelongSame(Here, World)
        return Same[World]
      end})
      local Off = FILTERS
      -- Indoor reports nil outdoors. Only a successful call can establish that state.
      -- Sewers already isolate by World == Layer, so gate negative floors only on the host (surface) layer.
      local Ready, Floors, PlayerFloor = pcall(function()
        if Hidden or Layer ~= Host then return end
        local Area = Main:GetSubModule("AreaControl")
        local Sys = Area and Area.AreaControlSys
        local Controller = Sys and Sys.SPSystemFunctionController
        if not Controller or Sys.bConfigLoaded ~= true or not Area.CheckIsInRegionByID then return end
        local Indoor = Main:GetSubModule("IndoorModule")
        if not Indoor or not Indoor.GetCurrentFloorID then return end
        local Current = Indoor:GetCurrentFloorID()
        if Current ~= nil and type(Current) ~= "number" then return end
        local Cache = self.FindFloors
        if not Cache or Cache.Controller ~= Controller or Cache.Area ~= Area or Cache.Layer ~= Layer then
          Cache = {Controller = Controller, Area = Area, Layer = Layer, Volumes = {}, Points = {}, Tick = 0}
          local DM = _SP.DataManager
          for _, Row in pairs(DM:GetTable(DM.DBConfig.TableType.C_FloorTable)) do
            if Row.FloorNum < 0 and type(Row.ID) == "number" then
              for _, Instance in ipairs(Row.InstanceIDList) do
                table.insert(Cache.Volumes, {Instance = Instance, Floor = Row.ID})
              end
            end
          end
          if #Cache.Volumes == 0 then return end
          self.FindFloors = Cache
        end
        Cache.Tick = Cache.Tick + 1
        return Cache, Current
      end)
      if not Ready or not Floors then
        self.FindFloors, Floors = nil, nil
      end
      local function Basement(ID, X, Y, Z)
        local Hit = Floors.Points[ID]
        if Hit and Hit.X == X and Hit.Y == Y and Hit.Z == Z and (Hit.Floor or Hit.Retry > Floors.Tick) then
          return Hit.Floor
        end
        local Floor
        for _, Volume in ipairs(Floors.Volumes) do
          local Inside = Floors.Area:CheckIsInRegionByID(X, Y, Z, Volume.Instance)
          if type(Inside) ~= "boolean" then return end
          if Inside then
            Floor = Volume.Floor
            break
          end
        end
        -- Native volumes can arrive late. Spread outdoor retries over 20-30 seconds.
        Floors.Points[ID] = {X = X, Y = Y, Z = Z, Floor = Floor, Retry = Floors.Tick + 40 + (tonumber(ID) or 0) % 20}
        return Floor
      end
      local function Add(Category, ID, Icon, X, Y, Z, World, Locked, Objects, UID)
        if Off[Category] then return end
        if not (World and X and Y and Z) then return end
        local DX, DY, DZ = X - Player.X, Y - Player.Y, Z - Player.Z
        local Dist = DX * DX + DY * DY + DZ * DZ
        if not Hidden and World == Layer and not (Locked and Dist > NEAR * NEAR) then
          if Category == "curations" then
            local Obj = Objects and Objects[UID]
            if Locked or not Obj or Obj.IsDeActive or Obj.CollectStatus ~= 1
              or not Obj.IsServerUnlocked or Obj.CanLockAndUnlock == false then return end
            local Handle = Obj.InteractingObjectHandle
            if not Handle or (Handle.InteractingObjectInstanceID or 0) <= 0 then return end
          elseif Icon == 101033 then
            local Obj = Objects and Objects[UID]
            if Obj and Obj.CollectStatus and Obj.CollectStatus >= 2 then return end
          end
          if Floors then
            local OK, Floor = pcall(Basement, ID, X, Y, Z)
            if OK and Floor and Floor ~= PlayerFloor then return end
          end
          Finds[#Finds + 1] = {ID = ID, Icon = Icon, X = X, Y = Y, Z = Z, World = World, Dist = Dist}
        end
      end

      local Collect = Main:GetSubModule("CollectionObjectSystem")
      local Curations = Left and {}
      local Items = Collect and Collect.SubSystems.WorldCollectionSystem
      if Items and Items.WorldCollectObjTable and Items.CollectionObjectTable then
        if self.FindItems ~= Items then
          self.FindItems, self.FindIDs = Items, {}
          local Icons = {[301] = 52, [302] = 101033, [203] = 101033} -- postbox, Festive Chest, Fine Chest
          for Template = 2010304, 2010328 do Icons[Template] = 120 end -- paintings
          for Template = 2010204, 2010223 do Icons[Template] = 120 end -- records
          -- Placed objects whose fixed drop grants a Classical Curation (Compendium type 102).
          local Entries = {
            [40000] = 1020001, [40001] = 1020002, [40002] = 1020003, [40003] = 1020004, [40011] = 1020005,
            [40013] = 1020009, [40018] = 1020006, [40022] = 1020007, [40023] = 1020008, [40058] = 1020011,
            [40059] = 1020012, [40060] = 1020013, [40061] = 1020014, [40062] = 1020015, [40073] = 1020016,
            [40074] = 1020017, [40075] = 1020018, [40077] = 1020034, [40078] = 1020035, [40082] = 1020040,
            [40083] = 1020041, [40084] = 1020019, [40090] = 1020024, [40091] = 1020025, [40092] = 1020026,
            [40093] = 1020027, [40094] = 1020028, [40095] = 1020029, [40096] = 1020030, [40097] = 1020031,
            [40099] = 1020033, [40100] = 1020036, [40104] = 1020039, [40108] = 1020045, [40109] = 1020046,
            [40113] = 1020047, [40115] = 1020049, [40118] = 1020051, [40127] = 1020055, [40128] = 1020056,
            [40131] = 1020057, [40132] = 1020058, [40133] = 1020059, [40134] = 1020060, [40135] = 1020061,
            [40136] = 1020062, [40140] = 1020066, [40141] = 1020067,
          }
          for Template in pairs(Entries) do Icons[Template] = 101037 end
          local Categories = {[301] = "postboxes", [302] = "balloons"}
          local Kinds = {postboxes = "Postboxes", paintings = "Paintings", records = "Records"}
          local Unplaced = UNPLACED -- table rows the game never spawns
          for ID, Data in pairs(Items.WorldCollectObjTable) do
            local Config = Items.CollectionObjectTable[Data.TemplateID]
            local Kind = Config and ((Config.IconID == 3 or Config.CollectionType == 1) and "Chests" or Config.IconID == 2 and "Lost packages")
            local Icon = Icons[Data.TemplateID] or (Kind and (Kind == "Chests" and 101033 or 72))
            local World = Icon and Data.ClientBlockID and Region:GetWorldID(Data.ClientBlockID)
            if World and not Unplaced[ID] then
              local Category = Categories[Data.TemplateID] or (Icon == 72 and "packages")
                or (Icon == 101037 and "curations")
                or (Icon == 120 and (Data.TemplateID >= 2010304 and "paintings" or "records")) or "chests"
              -- Postboxes also have CollectionType 1. Count each only under its own category.
              Kind = Kinds[Category] or Kind
              self.FindIDs[ID] = {Category = Category, Icon = Icon, Kind = Kind, Entry = Entries[Data.TemplateID],
                World = World, Block = Data.BlockID}
            end
          end
        end
        local System = Collect.SubSystems.CollectionSystem
        local Synced = System and System.SyncedCollectionMapIDs or {}
        for ID, Find in pairs(self.FindIDs) do
          local Item = Items:GetStaticItemInfo(ID)
          local Open = Item and Synced[Find.Block] and Item.status and Item.status < 2
          if Left and Synced[Find.Block] and Same[Find.World] then -- collected items may disappear
            if Find.Entry then
              Curations[Find.Entry] = Find
            elseif Find.Kind then
              Count(Find.Block, Find.Kind, Open and 1 or 0, 1, Find.World ~= Host)
            end
          end
          if Open and Item.location then
            Add(Find.Category, ID, Find.Icon, Item.location.x, Item.location.y, Item.location.z, Find.World,
              Item.status == 0, Items.CollectionObjList, Item.uniq_id or ID)
          end
        end
      end

      self.FindNPCs = self.FindNPCs or {
        [611305001] = 1030001, [611305003] = 1030002, [731305015] = 1030003,
        [731305018] = 1030004, [731305020] = 1030005, [63120505701] = 1030006,
        [741305003] = 1030007, [681305025] = 1030008, [681305028] = 1030009,
        [741305001] = 1020048, -- grants a Classical Curation
      }
      -- Count unlocks, not loaded NPCs or interactable shelves.
      if Left then
        pcall(function()
          local Book = Main:GetSubModule("Compendium")
          if not (Book and Book:IsCompendiumDataReady()) then return end
          for Entry, Find in pairs(Curations) do
            Count(Find.Block, "Classical Curations", Book:IsCompendiumUnlocked(Entry) and 0 or 1, 1, Find.World ~= Host)
          end
          local NPCs = Main:GetSubModule("FunctionalNPCModule")
          local Gossip = _SP.DataManager.DBConfig.TableType.C_GossipTable
          for ID, Entry in pairs(self.FindNPCs) do
            local District, Kind
            if Entry == 1020048 then
              local Row = NPCs and NPCs:GetNPCRowConfigByID(ID)
              District, Kind = Row and Row.MapID, "Classical Curation · NPC"
            else
              local Row = Gossip and _SP.DataManager:GetTableRowByID(Gossip, Entry)
              District, Kind = Row and Row.SubRegionID, "Words on the Street · NPC"
            end
            local World = District and Region:GetWorldID(District)
            if World and Same[World] then
              Count(District, Kind, Book:IsCompendiumUnlocked(Entry) and 0 or 1, 1, World ~= Host)
            end
          end
        end)
      end

      -- NPC positions can load later than the Compendium. Retry without blocking other markers.
      if not Hidden then
        pcall(function()
          local Book = Main:GetSubModule("Compendium")
          local NPCs = Main:GetSubModule("FunctionalNPCModule")
          if not (Book and NPCs and Book:IsCompendiumDataReady()) then return end
          local TalkIcon = "/Game/UI/Common/Atlas/Icon/Navigation_Hud/T_Navigation_Hud_Dialogue_Special.T_Navigation_Hud_Dialogue_Special"
          for ID, Entry in pairs(self.FindNPCs) do
            local Instances = NPCs.SubSystems.FunctionalNPC.FunctionalNPCInstances
            local NPC = Instances and Instances[ID]
            local Handle = NPC and NPC.InteractingObjectHandle
            local ObjectID = Handle and Handle.InteractingObjectInstanceID
            if ObjectID and ObjectID > 0 and not Book:IsCompendiumUnlocked(Entry) then
              local Row = NPCs:GetNPCRowConfigByID(ID)
              local Pos = Row and Row.Position
              if Pos then
                Add(Entry == 1020048 and "curationTalk" or "gossip", ID, TalkIcon, Pos.x, Pos.y, Pos.z, NPCs:GetNPCWorldID(ID))
              end
            end
          end
        end)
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
            local Category = Icon == 73 and "unknown" or Icon == 101040 and "nightmares"
              or Icon == 14 and "explore" or "games"
            Add(Category, ID, Icon, Place.X, Place.Y, Place.Z, Place.World)
            if Left and Place.District and Place.Name and Same[Place.World] then
              Count(Place.District, _SP.MultiLanguageManager:GetLanguageTransData(Place.Name), 1, 0, Place.World ~= Host)
            end
          end
        end
      end

      for ID, Icon in pairs(self.TagWidgetTable[Enum.MapTagType.Teleport] or {}) do
        local Tag = Icon.TagInfoWrap.TagInfo
        if Tag.IconID == 7 then
          Add("pins", ID, 7, Tag.LocationX, Tag.LocationY, Tag.LocationZ, Tag.MapID)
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
        Param.IconPath = type(Find.Icon) == "string" and Find.Icon or self.MapUIModule:GetIconPath(Find.Icon)
        Param.bAutoExitNav = false
        Param.bDisableNewLog = true
        Nav:SetNavigationPoint(Type, ID, Param)
        Nav:GetNavPointInfo(Type, ID).FindIcon = Find.Icon
      end
    end
    if Left and next(Left) then
      local Lines = {}
      for Key, Row in pairs(Left) do
        local SewerFlag, ID, Kind = string.match(Key, "([01])\\t(%d+)\\t(.*)")
        local District = _SP.DataManager:GetTableRowByID(_SP.DataManager.DBConfig.TableType.C_SubRegionData, tonumber(ID))
        if District then
          local Name = _SP.MultiLanguageManager:GetLanguageTransData(District.NameID)
          if SewerFlag == "1" then Name = Name .. " (Sewer)" end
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
""".replace("FILTERS", "{" + ", ".join(
    f"{key} = {off_check('marker_' + key)}"
    for key in "chests balloons postboxes packages curations paintings records gossip curationTalk unknown nightmares explore games pins".split()
) + "}").replace("COUNT", str(COUNT)).replace("NEAR", str(NEAR)).replace("HIDDEN", off_check("chestMarkers"))


def patch(original):
    ids = "{" + ", ".join(f"[{i}] = true" for i in unplaced()) + "}"
    return replace_function(original, FUNCTION % "", FUNCTION % ADDED.replace("UNPLACED", ids))


def check(script):
    """Run the patched script in Lua 5.4 against stand-ins for the game's objects."""
    lua = lua54.LuaRuntime()
    lua.execute("""
    local nop = function() end
    local protected = pcall
    pcall = function(f, ...)
      if ExpectFailure then return protected(f, ...) end
      return true, f(...)  -- unexpected errors must fail this check
    end
    Nav = {
      CurMutexGroupMap = {}, CurPlayerPos = {X = 1, Y = 0, Z = 0}, NavPoints = {[1] = {[77] = {}}},
      GetMutexGroup = function() return 1 end,
      GetNavParam = function() return {} end,
      GetNavPointInfo = function(s, t, id) return s.NavPoints[t][id] end,
      SetNavigationPoint = function(s, t, id, p) s.NavPoints[t][id] = p end,
      RemoveNavigationPoint = function(s, t, id) s.NavPoints[t][id] = nil end,
      WorldRegionModule = {
        GetCurrentWorldID = function() return 100 end,
        GetCurrentHostWorldID = function() return 100 end,
        GetWorldID = function(_, block) return block // 1000 end,
        IsWorldBelongSame = function(_, a, b) return (a == 100 or a == 103) and (b == 100 or b == 103) end,
      },
    }
    Status, Tasks, Done, Gone = {}, {}, {}, {}
    local Places = {}
    local Items = {WorldCollectObjTable = {}, CollectionObjectTable = {[200] = {IconID = 3, CollectionType = 1}, [999] = {CollectionType = 1}, [3002] = {IconID = 2, CollectionType = 0}, [9] = {CollectionType = 0}}}
    Items.CollectionObjectTable[301] = {CollectionType = 1}
    Objects = {}
    Items.CollectionObjList = Objects
    function Items:GetStaticItemInfo(id)
      local d = self.WorldCollectObjTable[id]
      return not Gone[id] and {status = Status[id], block_id = d.BlockID, location = {x = d.PosX, y = 0, z = d.PosZ}}
    end
    function Item(id, template, x, z, block, client_block)
      Status[id] = 1
      Objects[id] = {CollectStatus = 1}
      Items.WorldCollectObjTable[id] = {TemplateID = template, PosX = x, PosZ = z, BlockID = block, ClientBlockID = client_block or block}
    end
    function Task(id, x, icon, world, district)
      Tasks[id], Places[id] = icon, {POI_Point = x .. ".5,0,0", WorldID = world or 100, SubregionID = district or 100001, task_name = 500 + id % 2}
    end
    NPCs, Unlocked, Instances, Disabled = {}, {}, {}, {}
    Modules = {
      Compendium = {
        IsCompendiumDataReady = function() return Ready end,
        IsCompendiumUnlocked = function(_, entry) return Unlocked[entry] end,
      },
      FunctionalNPCModule = {
        SubSystems = {FunctionalNPC = {FunctionalNPCInstances = Instances}},
        GetNPCRowConfigByID = function(_, id) return NPCs[id] end,
        GetNPCWorldID = function(_, id) return NPCs[id].World end,
      },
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
        DBConfig = {TableType = {C_SubRegionData = "C_SubRegionData", C_GossipTable = "C_GossipTable"}},
        GetTableRowByID = function(_, t, id)
          if t == "C_GossipTable" and id == 1030001 then return {SubRegionID = 100001} end
          return t == "C_SubRegionData" and (id == 100001 or id == 103001) and {NameID = 7} or nil
        end},
      MultiLanguageManager = {GetLanguageTransData = function(_, id) return ({[7] = "Boutique", [500] = "Maze", [501] = "Grid"})[id] end},
      PathUtil = {DirectoryType = {Saved = "S"}, CombinePathByType = function(p) return p end},
      LoadManager = {EncodingOptions = {ForceUTF8WithoutBOM = 4},
        SaveStringToFile = function(_, path, s, dir, enc) List, Saves = s, (Saves or 0) + 1 end},
    }
    UE = {UBlueprintPathsLibrary = {FileExists = function(path) return Off or Disabled[path:match("marker_(%w+)%.off$")] end}}
    View = {
      MapType = 2, QueryMapID = 100, TickQueue = {}, PendingCreatePoolNum = 0, TagWidgetTable = {[16] = {}},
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
    g.Item(104207, 200, 5, 0, 100001)  # in the table but never placed: no marker, not counted
    g.Item(14, 200, 20, 0, 100002)  # chest in a district whose status is unknown
    g.Item(15, 999, 5000, 4000, 100001)  # sixth nearest: sky balloon chest (CollectionType=1, IconID=nil)
    g.Item(16, 200, 90000, 0, 100001)  # far away
    g.Item(17, 200, 80000, 0, 100001)  # nearer, but locked
    g.Status[17] = 0
    for id, template in enumerate((301, 40000, 2010304, 2010223, 302, 203), 21):
        g.Item(id, template, id * 10, 0, 100001)
        g.Gone[id] = True
    g.Item(27, 40051, 1, 0, 100001)  # task-only book
    g.Item(28, 301, 2, 0, 100002)  # unsynced
    g.Item(29, 2010328, 20000, 0, 100001)
    g.Status[29] = 0  # locked, outside the radius
    g.Item(18, 200, 2, -500, 100001, 103001)  # sewer chest directly underfoot (World 103, Block 100001)
    g.Item(19, 2010204, 20000, 0, 100001, 103001)  # distant sewer record
    g.Item(41, 40000, 20, 0, 100001)  # same entry as 22
    g.Item(42, 40141, 20, 0, 100001, 103001)
    g.Item(43, 40001, 20, 0, 100002)  # unsynced
    g.Gone[41] = g.Gone[42] = True
    g.Task(31, 300, 73)  # undiscovered mini-game
    g.Task(32, 400, 101040)  # nightmare
    g.Task(33, 3, 73, 103, 103001)  # sewer mini-game directly underfoot (World 103)
    g.Task(39, 5, 12)  # bounty hunt
    g.Pin(51, 500, 7)  # locked Cognito Pin
    g.Pin(52, 1, 8)  # unlocked
    assert g.Shown(0.1) == "77"  # twice a second is enough
    assert g.Shown() == "11,12,31,32,51,77"  # 77 is another system's; sewer 18 & 33 excluded on ground!
    sewer = ("Boutique (Sewer)\tChests\t1\t1\nBoutique (Sewer)\tGrid\t1\t0\n"
             "Boutique (Sewer)\tRecords\t1\t1")
    missing = "Boutique\tPaintings\t1\t2\nBoutique\tPostboxes\t0\t1\nBoutique\tRecords\t0\t1\n"
    assert g.List == (
        "Boutique\tChests\t4\t4\nBoutique\tGrid\t1\t0\nBoutique\tLost packages\t1\t1\nBoutique\tMaze\t1\t0\n"
        + missing + sewer
    )
    points = g.Nav.NavPoints[1]
    assert points[31].IconPath == "icon73"
    assert points[12].WorldID == 100 and points[12].IconPath == "icon72" and points[31].LocationX == 300.5
    baseline, checklist = g.Shown(), g.List
    lua.execute("""
    Sys = {SPSystemFunctionController = {}, bConfigLoaded = false}
    Calls, Reads = 0, 0
    Modules.AreaControl = {
      AreaControlSys = Sys,
      CheckIsInRegionByID = function(_, x, y, z, instance)
        Calls = Calls + 1
        if Broken == "region" then error("region unavailable") end
        assert(instance ~= 99)
        if not Loaded then return false end
        if instance == 42 then return y == 0 and z == 0 and (x == 200 or x == 300.5) end
        if instance == 64 then return x == 2 and y == 0 and z == -500 end
        return false
      end,
    }
    Modules.IndoorModule = {GetCurrentFloorID = function()
      if Broken == "indoor" then error("indoor unavailable") end
      return Current
    end}
    _SP.DataManager.DBConfig.TableType.C_FloorTable = 42
    function _SP.DataManager:GetTable(t)
      assert(t == 42)
      Reads = Reads + 1
      if Broken == "table" then error("table unavailable") end
      return {{ID = 10101, FloorNum = 1, InstanceIDList = {99}},
              {ID = 11901, FloorNum = -100, InstanceIDList = {41, 42}},
              {ID = 11601, FloorNum = -100, InstanceIDList = {61}},
              {ID = 11604, FloorNum = -103, InstanceIDList = {64}}}
    end
    """)
    assert g.Shown() == baseline and g.Calls == 0
    g.Sys.bConfigLoaded = True
    assert g.Shown() == baseline and g.Calls > 0
    g.Loaded = True
    for _ in range(60):
        g.Shown()
    surface = "11,15,32,51,77"  # rooftop and street stay visible, basement package and POI disappear
    g.View.ListTime = 10
    assert g.Shown() == surface and g.List == checklist and g.Saves == 1
    calls = g.Calls
    g.Current = 11901
    assert g.Shown() == baseline
    g.Current = 10302
    assert g.Shown() == surface and g.Calls == calls and g.Reads == 1
    # Multi-level sewer (Layer ~= Host): standing on Level 1 (11601) must still show Level 4 chest 18 (11604)
    g.View.QueryMapID, g.Current = 103, 11601
    assert g.Shown() == "18,33,77" and points[18].WorldID == 103
    g.View.QueryMapID, g.Current = 100, None
    assert g.Shown() == surface
    for name in ("IndoorModule", "AreaControl"):
        module = g.Modules[name]
        g.Modules[name] = None
        assert g.Shown() == baseline
        g.Modules[name] = module
        assert g.Shown() == surface
    for failure in ("indoor", "table", "region"):
        g.ExpectFailure, g.Broken, g.View.FindFloors = True, failure, None
        assert g.Shown() == baseline
        g.ExpectFailure, g.Broken = False, None
        assert g.Shown() == surface
    g.Modules.AreaControl = None
    assert g.Shown() == baseline
    for category, target in [("chests", 11), ("packages", 12), ("unknown", 31), ("nightmares", 32), ("pins", 51)]:
        g.Disabled[category] = True
        assert str(target) not in g.Shown().split(",") and points[77]
        g.Disabled[category] = None
        assert str(target) in g.Shown().split(",")
    assert g.Saves == 1
    g.View.ListTime = 0  # start a fresh checklist interval after exercising filters
    # Stepping into Sewer 103 switches QueryMapID to 103: ground markers vanish, ONLY sewer 18 & 33 appear!
    g.View.QueryMapID = 103
    assert g.Shown() == "18,33,77" and points[18].WorldID == 103 and points[33].WorldID == 103
    g.View.QueryMapID = 100
    assert g.Shown() == "11,12,31,32,51,77"
    g.Status[12] = 2  # collected
    g.Gone[12] = True
    assert g.Shown() == "11,15,31,32,51,77"
    g.Tasks[31] = 13  # discovered: the icon follows
    assert g.Shown() == "11,15,31,32,51,77" and points[31].IconPath == "icon13"
    for icon, key in [(13, "games"), (14, "explore")]:
        g.Tasks[31] = icon
        g.Disabled[key] = True
        assert g.Shown() == "11,15,32,51,77"
        g.Disabled[key] = None
        assert g.Shown() == "11,15,31,32,51,77"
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
    assert g.Saves == 2 and g.List == (
        "Boutique\tChests\t2\t4\nBoutique\tLost packages\t0\t1\n"
        + missing + sewer
    )  # still saved while hidden
    g.Off = False
    assert g.Shown() == "16,77"
    g.Nav.CurMutexGroupMap[1] = 30  # soft guidance is showing
    g.Status[16] = 2
    assert g.Shown() == "16,77"
    g.Nav.CurMutexGroupMap[1] = None
    assert g.Shown() == "77"

    for id in range(21, 27):
        g.Gone[id] = False
    g.NPCs[611305001] = lua.eval("{World = 100, Position = {x = 10, y = 20, z = 30}}")
    g.NPCs[741305001] = lua.eval("{World = 100, MapID = 100001}")
    g.NPCs[63120505701] = lua.eval("{World = 101, Position = {x = 1, y = 0, z = 0}}")
    assert g.Shown() == "21,23,24,25,26,77"  # no interaction at the curation coordinates
    g.Disabled.postboxes = g.Disabled.paintings = g.Disabled.records = True
    g.View.ListTime = 10
    assert g.Shown() == "25,26,77"
    assert g.List == (
        "Boutique\tChests\t1\t4\nBoutique\tLost packages\t0\t1\n"
        "Boutique\tPaintings\t2\t2\nBoutique\tPostboxes\t1\t1\nBoutique\tRecords\t1\t1\n" + sewer
    )
    g.Disabled.postboxes = g.Disabled.paintings = g.Disabled.records = None
    book = g.Objects[22]
    book.IsServerUnlocked = True
    book.InteractingObjectHandle = lua.eval("{InteractingObjectInstanceID = 1}")
    assert g.Shown() == "21,22,23,24,25,77"  # Compendium not ready
    for field, value in (("IsDeActive", True), ("CollectStatus", 2), ("IsServerUnlocked", False),
                         ("CanLockAndUnlock", False), ("InteractingObjectHandle", None)):
        old = book[field]
        book[field] = value
        assert g.Shown() == "21,23,24,25,26,77"
        book[field] = old
    g.Status[22] = 0
    assert g.Shown() == "21,23,24,25,26,77"
    g.Status[22] = 1
    assert g.Shown() == "21,22,23,24,25,77"
    assert [points[i].IconPath for i in range(21, 26)] == ["icon52", "icon101037", "icon120", "icon120", "icon101033"]
    g.Ready = True
    g.Off = True
    g.View.ListTime = 10
    assert g.Shown() == "77"  # no loaded NPCs; hidden markers don't hide mapped unlocks
    assert g.List == (
        "Boutique\tChests\t1\t4\nBoutique\tClassical Curation · NPC\t1\t1\nBoutique\tClassical Curations\t1\t1\n"
        "Boutique\tLost packages\t0\t1\nBoutique\tPaintings\t2\t2\nBoutique\tPostboxes\t1\t1\n"
        "Boutique\tRecords\t1\t1\nBoutique\tWords on the Street · NPC\t1\t1\n"
        "Boutique (Sewer)\tChests\t1\t1\nBoutique (Sewer)\tClassical Curations\t1\t1\n"
        "Boutique (Sewer)\tGrid\t1\t0\nBoutique (Sewer)\tRecords\t1\t1"
    )
    g.Off = False
    assert g.Shown() == "21,22,23,24,25,77"  # coordinates alone do not mean an NPC is present
    for key, target in zip(("postboxes", "curations", "paintings", "records", "balloons"), range(21, 26)):
        g.Disabled[key] = True
        assert str(target) not in g.Shown().split(",") and points[26]
        g.Disabled[key] = None
    for npc in (611305001, 741305001):
        g.Instances[npc] = lua.eval("{InteractingObjectHandle = {InteractingObjectInstanceID = 1}}")
    assert g.Shown() == "21,22,23,24,77,611305001"
    talk = points[611305001]
    assert talk.IconPath == "/Game/UI/Common/Atlas/Icon/Navigation_Hud/T_Navigation_Hud_Dialogue_Special.T_Navigation_Hud_Dialogue_Special"
    assert (talk.LocationX, talk.LocationY, talk.LocationZ) == (10, 20, 30)
    g.Status[21], g.Gone[22] = 2, True
    g.NPCs[741305001].Position = lua.eval("{x = 40, y = 0, z = 0}")
    assert g.Shown() == "23,24,25,77,611305001,741305001"
    assert points[741305001].IconPath == talk.IconPath
    g.Disabled.gossip = True
    assert g.Shown() == "23,24,25,26,77,741305001"
    g.Disabled.gossip, g.Disabled.curationTalk = None, True
    assert g.Shown() == "23,24,25,26,77,611305001"
    g.Disabled.curationTalk = None
    g.Instances[611305001] = None
    assert g.Shown() == "23,24,25,26,77,741305001"
    g.Off = True
    assert g.Shown() == "77"
    g.Off = False
    g.Unlocked[1030001] = g.Unlocked[1020048] = g.Unlocked[1020001] = True
    for _ in range(20):
        assert g.Shown() == "23,24,25,26,77"
    assert points[26].IconPath == "icon101033"
    # Two independent chests 10 cm apart. One opens while the other unloads.
    g.Objects[25].CollectStatus = 2
    g.Objects[26].IsDeActive = True
    assert g.Shown() == "23,24,26,77"
    g.Objects[26] = None  # not spawned yet, or not during a fight: stays marked up close
    assert g.Shown() == "23,24,26,77"
    g.Status[26] = 0  # locked chest remains marked even before spawning
    assert g.Shown() == "23,24,26,77"
    g.Objects[26] = lua.eval("{CollectStatus = 0, IsDeActive = true}")
    assert g.Shown() == "23,24,26,77" and points[26].IconPath == "icon101033"
    g.Objects[26].CollectStatus = 2
    assert g.Shown() == "23,24,77"
    g.Objects[26] = lua.eval("{CollectStatus = 1}")
    g.Status[26] = 1
    assert g.Shown() == "23,24,26,77"
    assert g.List == (
        "Boutique\tChests\t1\t4\nBoutique\tClassical Curation · NPC\t0\t1\nBoutique\tClassical Curations\t0\t1\n"
        "Boutique\tLost packages\t0\t1\nBoutique\tPaintings\t2\t2\nBoutique\tPostboxes\t0\t1\n"
        "Boutique\tRecords\t1\t1\nBoutique\tWords on the Street · NPC\t0\t1\n"
        "Boutique (Sewer)\tChests\t1\t1\nBoutique (Sewer)\tClassical Curations\t1\t1\n"
        "Boutique (Sewer)\tGrid\t1\t0\nBoutique (Sewer)\tRecords\t1\t1"
    )


if __name__ == "__main__":
    build("ChestMarkers", "chest-markers", "lt_Common_MapUI_MapViewMgr", patch, check, "v18")
