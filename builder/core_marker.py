"""Build the puzzle item marker mod: while a puzzle runs, every item you still have to carry somewhere gets the
quest-style world marker.

Items: Electrified Cores (Grid Shutdown, Mislocked Electric Gate Override; gold crystal icon), the scattered objects of
Streetscape Recreation, the shards of Ruins Restoration and the Voltacells of Spinotrode Reactivation (the mini-game
icon). The marker shows distance and direction, also through walls, follows the item and goes once the item is in
place. It runs from the navigation save system's OnCoreTick, which ticks in every in-world mode, and uses navigation
type Default, which the game neither saves nor sends. The Bureau's switch (mod id coreMarker) works live.

  python -m builder.core_marker
"""

from lupa import lua54
from builder.gift_guide import load
from builder.lua_patch import build, off_check, replace_function

# Item state loaders (c_interactingobjecttypetable) -> map icon: 123 gold crystal for the two core kinds, 13 the
# mini-game diamond for ornaments (Streetscape objects, Spinotrode Voltacells) and stained-glass shards.
ICONS = {70001: 123, 24120121: 123, 80002: 13, 80023: 13}
EMPTY = 80000  # an invisible ornament: Streetscape fills its unused slots with it

# The game's function as decompiled, after the script's own top-level locals; %s is where the new lines go.
FUNCTION = """local C = {}
local CheckSaveInterval = 1
local NavPoolTypeParam = {_type = "map"}
function C:OnCoreTick(DeltaTime)
%s  if self.WaitHandle then
    self.WaitHandle:OnWaitingOver()
    self.WaitHandle = nil
    self.bNeedSave = false
    self.bRecoveringPoint = true
    self:HandleRecoverNavPoint()
    self.bNeedSave = true
    self.bRecoveringPoint = false
    return
  end
  if self.bNewSaveNav then
    self.bNewSaveNav = false
    _SP.GameSettingSystem:SaveCustomCommonSetting()
    return
  end
  self.AccTime = self.AccTime + DeltaTime
  if self.AccTime < CheckSaveInterval then
    return
  end
  self.AccTime = 0
  self:HandleSaveNavPoint()
end
return C
"""
# An item is done once it reaches its configured finish state; items without one (Voltacells) are marked only while
# in their start state. Items whose finish spot is their start spot never move and are skipped. Default shares its
# exclusive group with the stealth and soft-guidance markers, so this waits while one of those is on screen. No marker
# within 5 m: you are there, or holding the item.
# Collective Nightmares (and other worlds without a C_WorldData row) have no map config, so no minimap: the exploration
# markers, a minimap hook, never run there. Their chests and lost packages are marked here instead, under that switch.
ADDED = """
  self.CoreTime = (self.CoreTime or 0) + DeltaTime
  if self.CoreTime >= 0.1 then
    self.CoreTime = 0
    pcall(function()
      local Type = _SP.DataManager.DataEnumTypeConfig.NavType.Default
      local Nav, Main = self.NavSys, _SP.ModuleManager.CurrentModule
      if (Nav.CurMutexGroupMap[Nav:GetMutexGroup(Type)] or Type) ~= Type then
        return
      end
      local Cores, Player, Icons = {}, Nav.CurPlayerPos, FIND
      local function Mark(ID, X, Y, Z, Icon)
        if (X - Player.X) ^ 2 + (Y - Player.Y) ^ 2 + (Z - Player.Z) ^ 2 > 500 ^ 2 then
          Cores[ID] = {X, Y, Z, Icon}
        end
      end
      local Puzzles = Main:GetSubModule("PuzzleModule")
      local Active = Puzzles and Puzzles.SubSystems.PuzzleManager.ActivePuzzles or {}
      if next(Active) and not HIDDEN then
        local Disabled = {[123] = CORES_OFF, [13] = PIECES_OFF}
        for _, Puzzle in pairs(Active) do
          for _, Object in pairs(Puzzle.PuzzleObjects or {}) do
            local Icon = Icons[Object.InteractingObjectID]
            if Icon and not Disabled[Icon] then
              local State, Todo = Object:GetState()
              if Object.FinishStateConfigValid then
                local A, B = Object.ActiveTransform.Translation, Object.FinishedTransform.Translation
                Todo = State ~= Object.FinishState and (A.X - B.X) ^ 2 + (A.Y - B.Y) ^ 2 + (A.Z - B.Z) ^ 2 > 100
              else
                Todo = State == Object.ActivateState
              end
              local ID, Place = Object:GetInteractingObjectInstanceID(), Object:GetTransform()
              if Todo and ID and Place then
                local At = Place.Translation
                Mark(ID, At.X, At.Y, At.Z, Icon)
              end
            end
          end
        end
      end
      local Collect, MapUI = Main:GetSubModule("CollectionObjectSystem"), Main:GetSubModule("MapUISubModule")
      local Items = Collect and Collect.SubSystems.WorldCollectionSystem
      if Items and Items.WorldCollectObjTable and MapUI and not MapUI.MapConfig and not CHESTS_OFF then
        local Region = Nav.WorldRegionModule
        local Here, Synced = Region:GetCurrentWorldID(), Collect.SubSystems.CollectionSystem.SyncedCollectionMapIDs
        if self.ChestWorld ~= Here then
          self.ChestWorld, self.Chests = Here, {}
          for ID, Data in pairs(Items.WorldCollectObjTable) do
            local Config = Items.CollectionObjectTable[Data.TemplateID]
            local Icon = Config and (Config.IconID == 3 and 101033 or Config.IconID == 2 and 72)
            if Icon and Region:GetWorldID(Data.ClientBlockID) == Here then
              self.Chests[ID] = {Icon, Data.BlockID}
            end
          end
        end
        local Disabled = {[101033] = BOXES_OFF, [72] = PAGES_OFF}
        for ID, Chest in pairs(self.Chests) do
          local Item = Synced[Chest[2]] and Items:GetStaticItemInfo(ID)
          if not Disabled[Chest[1]] and Item and Item.status < 2 then -- the game drops an item once it is collected
            Mark(ID, Item.location.x, Item.location.y, Item.location.z, Chest[1])
          end
        end
      end
      for ID, Point in pairs(Nav.NavPoints[Type] or {}) do
        if Point.bCoreMarker and not Cores[ID] then
          Nav:RemoveNavigationPoint(Type, ID, true)
        end
      end
      for ID, At in pairs(Cores) do
        local Point = Nav:GetNavPointInfo(Type, ID)
        if Point then
          Point.UIWorldLocation.X, Point.UIWorldLocation.Y, Point.UIWorldLocation.Z = At[1], At[2], At[3]
        else
          local Param = Nav:GetNavParam()
          Param.WorldID = Nav.WorldRegionModule:GetCurrentWorldID()
          Param.LocationX, Param.LocationY, Param.LocationZ = At[1], At[2], At[3]
          Param.IconPath = _SP.DataManager:GetTableRowByID(_SP.DataManager.DBConfig.TableType.C_MapIconTable, At[4]).IconPath
          Param.bAutoExitNav = false
          Param.bDisableNewLog = true
          Nav:SetNavigationPoint(Type, ID, Param)
          Nav:GetNavPointInfo(Type, ID).bCoreMarker = true
        end
      end
    end)
  end
"""
for token, flag in {
    "HIDDEN": "coreMarker", "CHESTS_OFF": "chestMarkers",
    "CORES_OFF": "marker_cores", "PIECES_OFF": "marker_pieces",
    "BOXES_OFF": "marker_dreamChests", "PAGES_OFF": "marker_dreamPackages",
}.items():
    ADDED = ADDED.replace(token, off_check(flag))


def items():
    """Lua table literal: entry ID (c_interactingobjectentrytable) -> map icon, read from the installed game."""
    rows = [dict(r) for r in load(["c_interactingobjectentrytable"])["c_interactingobjectentrytable"]]
    icons = {r[1]: ICONS[r.get(2)] for r in rows if r.get(2) in ICONS and r.get(3) != EMPTY}
    return "{" + ", ".join(f"[{i}] = {c}" for i, c in sorted(icons.items())) + "}"


def patch(original):
    return replace_function(original, FUNCTION % "", FUNCTION % ADDED.replace("FIND", items()))


def check(script):
    """Run the patched script in Lua 5.4 against stand-ins for the game's objects."""
    lua = lua54.LuaRuntime()
    run = lua.execute("""
    pcall = function(f) return true, f() end  -- errors must fail this check
    Saved = 0
    Nav = {
      CurMutexGroupMap = {}, CurPlayerPos = {X = 0, Y = 0, Z = 0}, NavPoints = {[1] = {[77] = {}}},
      GetMutexGroup = function() return 1 end, GetNavParam = function() return {} end,
      WorldRegionModule = {GetCurrentWorldID = function() return World end,
        GetWorldID = function(_, block) return block // 1000000000 end},
      GetNavPointInfo = function(s, t, id) return s.NavPoints[t][id] end,
      SetNavigationPoint = function(s, t, id, p)
        p.UIWorldLocation = {X = p.LocationX, Y = p.LocationY, Z = p.LocationZ}
        s.NavPoints[t][id] = p
      end,
      RemoveNavigationPoint = function(s, t, id) s.NavPoints[t][id] = nil end,
    }
    local function Object(kind, id, x, valid, from, to)
      local function At(v) return {Translation = {X = v, Y = 0, Z = 0}} end
      return {InteractingObjectID = kind, X = x, State = 0, ActivateState = 0, FinishState = 8,
        FinishStateConfigValid = valid, ActiveTransform = At(from), FinishedTransform = At(to),
        GetState = function(s) return s.State end, GetInteractingObjectInstanceID = function() return id end,
        GetTransform = function(s) return At(s.X) end}
    end
    Core = Object(48001, 9, 2000, true, 1000, 3000)
    local Grid = {PuzzleObjects = {Core, Object(48002, 10, 3000, false)}}  -- the pedestal is no item
    Ornament, Voltacell = Object(49012, 21, 4000, true, 4000, 900), Object(1209001, 24, 4300, false)
    local Street = {PuzzleObjects = {Ornament, Voltacell,
      Object(49000, 22, 4100, true, 0, 900),  -- invisible filler ornament
      Object(49027, 23, 4200, true, 50, 50),  -- a shard that starts in its place
      Object(1209003, 25, 4400, true, 0, 0)}} -- a Spinotrode slot
    Active = {}
    -- Chests 501-503 and lost package 504 are in nightmare 277, chest 505 in the city; status 2 is collected.
    World, MapUI, Off = 100, {MapConfig = {}}, {}
    Static = {[501] = {6000, 1}, [502] = {6100, 0}, [503] = {6200, 2}, [504] = {6300, 1}, [505] = {6400, 1}}
    local Nightmare, City = 277001001001, 100001001001
    local Collect = {SubSystems = {CollectionSystem = {SyncedCollectionMapIDs = {[Nightmare] = true, [City] = true}},
      WorldCollectionSystem = {
        CollectionObjectTable = {[1] = {IconID = 3}, [2] = {IconID = 2}},
        WorldCollectObjTable = {[501] = {TemplateID = 1, BlockID = Nightmare, ClientBlockID = Nightmare},
          [502] = {TemplateID = 1, BlockID = Nightmare, ClientBlockID = Nightmare},
          [503] = {TemplateID = 1, BlockID = Nightmare, ClientBlockID = Nightmare},
          [504] = {TemplateID = 2, BlockID = Nightmare, ClientBlockID = Nightmare},
          [505] = {TemplateID = 1, BlockID = City, ClientBlockID = City}},
        GetStaticItemInfo = function(_, id)
          local Item = Static[id]
          return Item and {status = Item[2], location = {x = Item[1], y = 0, z = 0}}
        end}}}
    local Modules = {PuzzleModule = {SubSystems = {PuzzleManager = {ActivePuzzles = Active}}},
      CollectionObjectSystem = Collect, MapUISubModule = MapUI}
    _SP = {MakeClass = function() return {} end, CommonDefine = {LuaFilePath = {}}, PathUtil = {DirectoryType = {Saved = 2}, CombinePathByType = function(p) return p end},
      DataManager = {DataEnumTypeConfig = {NavType = {Default = 1}}, DBConfig = {TableType = {C_MapIconTable = 9}},
        GetTableRowByID = function(_, t, id) assert(t == 9) return {IconPath = "icon" .. id} end},
      ModuleManager = {CurrentModule = {GetSubModule = function(_, name) return Modules[name] end}}}
    UE = {UBlueprintPathsLibrary = {FileExists = function(path) return Off[path:match("(%w+)%.off$")] end}}
    return function(code)
      local C = assert(load(code, "x", "b"))()
      local S = {NavSys = Nav, AccTime = 0, HandleSaveNavPoint = function() Saved = Saved + 1 end}
      local function Shown()
        C.OnCoreTick(S, 0.2)
        local Out = {}
        for ID, P in pairs(Nav.NavPoints[1]) do
          if ID ~= 77 then Out[#Out + 1] = ID .. "@" .. P.UIWorldLocation.X .. P.IconPath end
        end
        table.sort(Out)
        assert(Nav.NavPoints[1][77])
        return table.concat(Out, " ")
      end
      local out = {Shown()}
      Active[1] = Grid            out[2] = Shown()
      Core.X = 2500               out[3] = Shown()
      Core.X = 300                out[4] = Shown()
      Core.X = 2500
      Off.cores = true       out[5] = Shown()
      Off.cores = nil        out[6] = Shown()
      assert(Nav.NavPoints[1][9].WorldID == 100)
      Core.State = 8              out[7] = Shown()
      Active[2] = Street          out[8] = Shown()
      Voltacell.State = 3         out[9] = Shown()
      Ornament.State = 8          out[10] = Shown()
      Active[1], Active[2] = nil  out[11] = Shown()
      World, MapUI.MapConfig = 277 out[12] = Shown()
      Off.chestMarkers = true     out[13] = Shown()
      Off.chestMarkers = nil
      Static[501] = nil           out[14] = Shown()
      World, MapUI.MapConfig = 100, {} out[15] = Shown()
      Active[2], Ornament.State, Off.pieces = Street, 0, true
      assert(Shown() == "")
      Active[2], MapUI.MapConfig, World, Off.dreamPackages = nil, nil, 277, true
      assert(Shown() == "502@6100icon101033")
      Off.dreamPackages, Off.dreamChests = nil, true
      assert(Shown() == "504@6300icon72")
      return table.concat(out, ","), Saved
    end""")
    # not started, started, pushed, within reach, switched off, on again, core in place; Streetscape starts, the
    # Voltacell is caught, the ornament is in place, puzzles over (city chests are never marked here); in a nightmare its
    # open chests and lost package, exploration markers switched off, a chest collected, back in the city. The game's
    # own saving still runs.
    got = run(script)
    assert got == (",9@2000icon123,9@2500icon123,,,9@2500icon123,,21@4000icon13 24@4300icon13,21@4000icon13,,,"
                   "501@6000icon101033 502@6100icon101033 504@6300icon72,,502@6100icon101033 504@6300icon72,", 3), got


if __name__ == "__main__":
    build("CoreMarker", "core-marker", "s_CSM_N_NavSave", patch, check, "v4")
