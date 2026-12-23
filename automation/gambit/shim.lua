-- The few engine globals Scarlet Gambit's rule scripts need. LOAD(name) and TABLES come from engine.py.
_SP = {}
local any = setmetatable({}, {__call = function() return {} end})
getmetatable(any).__index = function() return any end
UE = any
local noop = function() end
local loaded = {}
function require(path)
  local name = path:match("([^/.]+)$")
  if loaded[name] == nil then loaded[name] = LOAD(name)() or true end
  return loaded[name]
end
local function class(base)
  local c = setmetatable({Super = base}, {__index = base})
  local meta = {__index = c}
  c.New = function(...)
    local o = setmetatable({}, meta)
    if c.OnConstruct then o:OnConstruct(...) end
    return o
  end
  return c
end
_SP.CommonDefine = {LuaFilePath = setmetatable({}, {__index = function() return "SubModuleBase" end})}
loaded.SubModuleBase = {}
_SP.MakeClass = function(b) return class(type(b) == "table" and b or require(b)) end
_SP.LuaClass = function(b) return class(type(b) == "table" and b or {}) end
LOG = noop
_SP.Logger = {Log = noop, LogFormat = function(...) LOG(...) end, LogWarn = function(...) LOG(...) end,
  LogError = function(...) LOG("ERROR", ...) end, LogCfgError = function(...) LOG("ERROR", ...) end}
_SP.CopyTable = function(from, to) to = to or {}; for k, v in pairs(from) do to[k] = v end; return to end
_SP.FindValueKeyInTbl = function(t, v) for k, x in pairs(t) do if x == v then return k end end end
local delegate = setmetatable({}, {__index = function() return noop end})
_SP.DeclarationUtil = {LuaMultiCastDelegate = function() return delegate end}
_SP.UIManager = any
local DM = {DBConfig = {TableType = setmetatable({}, {__index = function(_, k) return k end})}}
_SP.DataManager = DM
DM.GetTable = function(_, name) return TABLES[name:lower()] end
DM.GetTableRowByID = function(_, name, id) return TABLES[name:lower()][id] end
DM.GetTablePairValue = function() return 1 end
DM.DataEnumTypeConfig = require("DataEnumTypeConfig")

-- Same start-up as SM_Common_Balatro:LoadFromExcel.
CFG = require("SMC_Common_Balatro")
local SM = require("SM_Common_Balatro")
SM.SubModuleConfig = CFG
SM:LoadFromExcel()
