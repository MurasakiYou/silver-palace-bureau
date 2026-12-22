"""Build the safe passcode mod: a "Challenger's Lockbox" objective line shows that safe's passcode.

Replaces two functions in the HUD task script and keeps every other byte of its Lua 5.4 bytecode. The
passcode is read at runtime from C_SafeTable. Special Response uses separate quest and safe IDs.

  python -m builder.safe_code
"""

from lupa import lua54
from builder.lua_patch import build, off_check, replace_function

# The game's function as decompiled; %s is where the new lines go.
FUNCTION = """local C = {}
function C:RefreshTargetEntryWidgetText(Widget, TargetInfo)
  local ActionDesc = _SP.RichTextUtil.TryRichTextConversation(_SP.MultiLanguageManager:GetLanguageTransData(TargetInfo.TransID))
  local MaxProgress = TargetInfo.MaxProgress or 0
  if not TargetInfo.bHideProgress and (MaxProgress > 1 and TargetInfo.DisplayActionID or not TargetInfo.DisplayActionID) then
    ActionDesc = string.format("%%s   (%%d/%%d)", ActionDesc, TargetInfo.CurProgress or 0, MaxProgress)
  end
%s  Widget.Text_ActionName:SetText(ActionDesc)
  Widget.Text_ActionName_1:SetText(ActionDesc)
end
return C
"""
ADDED = """  if self.TaskType == _SP.DataManager.DataEnumTypeConfig.EGameTaskType.POIQuest and self.CurShowTaskID then
    local SafeID = self.CurShowTaskID
    if SafeID == 11233801 or SafeID == 11256001 then
      -- Finance Quarter and UMI share the safe clue prompt with ordinary lockboxes.
      SafeID = TargetInfo.TransID == 1831300002 and (SafeID == 11233801 and 11234508 or 40112598)
    end
    local Safe = SafeID and _SP.DataManager:GetTableRowByID(_SP.DataManager.DBConfig.TableType.C_SafeTable, SafeID)
    if Safe and Safe.Password and not self.SafeCodeOff then
      ActionDesc = "Safe passcode: " .. Safe.Password
    end
  end
"""


# The game runs this twice a second; the new lines redraw the objective when the Bureau's switch is flipped.
CHECK = """local C = {}
function C:CheckDisplayTask()
%s  if (self.TaskType == _SP.DataManager.DataEnumTypeConfig.EGameTaskType.QuestMain and next(self.TaskNavSystem.WaitingReceivedTaskList) == nil or self.TaskType == _SP.DataManager.DataEnumTypeConfig.EGameTaskType.POIQuest) and nil == next(self.WaitingAnimationEventList) and not self.Timer_AnimationEvent:IsStart() and not self.Timer_EndCurAnimationEvent:IsStart() then
    local CurTrackTaskID = self.TaskNavSystem:GetCurTrackTaskID()
    if CurTrackTaskID ~= self.CurShowTaskID then
      if not CurTrackTaskID then
        self:AddAnimationEvent(self.EAnimationEventType.ChangeTask)
      elseif self.ParentSubModule:IsStepTargetExistByTaskID(self.TaskType, CurTrackTaskID) then
        self:AddAnimationEvent(self.EAnimationEventType.ChangeTask)
      end
      return
    end
  end
  if not self.CurShowTaskID then
    return
  end
  local CurStepID = self.TaskNavSystem:GetTaskCurStepID(self.CurShowTaskID)
  if self.CurStepID ~= CurStepID and nil == next(self.WaitingAnimationEventList) and self.ParentSubModule:IsStepTargetExist(self.TaskType, CurStepID) and self.CurAnimationEventType == self.EAnimationEventType.None then
    self:AddAnimationEvent(self.EAnimationEventType.ChangeStep)
  end
end
return C
"""
CHECK_ADDED = """  if self.TaskType == _SP.DataManager.DataEnumTypeConfig.EGameTaskType.POIQuest then
    local Off = OFF
    if Off ~= self.SafeCodeOff then
      self.SafeCodeOff = Off
      for Index, TargetInfo in ipairs(self.RealShowTargetList) do
        local Widget = self:GetTargetEntryWidgetByIndex(Index)
        if Widget then
          self:RefreshTargetEntryWidgetText(Widget, TargetInfo)
        end
      end
    end
  end
""".replace("OFF", off_check("safeCode"))


def patch(original):
    original = replace_function(original, FUNCTION % "", FUNCTION % ADDED)
    return replace_function(original, CHECK % "", CHECK % CHECK_ADDED)


def check(script):
    """Run the patched script in Lua 5.4 against stand-ins for the game's objects."""
    lua = lua54.LuaRuntime()
    run = lua.execute("""
    local shown
    _SP = {
      PathUtil = {DirectoryType = {Saved = 2}, CombinePathByType = function(p) return p end},
      RichTextUtil = {TryRichTextConversation = function(t) return t end},
      MultiLanguageManager = {GetLanguageTransData = function(_, id) return "text " .. id end},
      DataManager = {
        DataEnumTypeConfig = {EGameTaskType = {QuestMain = 1, POIQuest = 2}},
        DBConfig = {TableType = {C_SafeTable = "C_SafeTable"}},
        GetTableRowByID = function(_, t, id) return t == "C_SafeTable" and ({
          [11214502] = {Password = "0004"}, [11234508] = {Password = "8471"}, [40112598] = {Password = "5263"}
        })[id] or nil end,
      },
    }
    local W = {SetText = function(_, t) shown = t end}
    return function(code, type, id, max, trans, off)
      local C = assert(load(code, "x", "b"))()
      shown = nil
      C.RefreshTargetEntryWidgetText({TaskType = type, CurShowTaskID = id, SafeCodeOff = off},
        {Text_ActionName = W, Text_ActionName_1 = W}, {TransID = trans or 7, MaxProgress = max, CurProgress = 1, DisplayActionID = 5})
      return shown
    end""")
    assert run(script, 2, 11214502, 1) == "Safe passcode: 0004"
    assert run(script, 2, 99, 1) == "text 7"  # another incident
    assert run(script, 1, 11214502, 3) == "text 7   (1/3)"  # a main quest
    assert run(script, 2, None, 1) == "text 7"
    for quest, password in ((11233801, "8471"), (11256001, "5263")):
        assert run(script, 2, quest, 1, 1831300002) == "Safe passcode: " + password
        assert run(script, 2, quest, 1, 1831300002, True) == "text 1831300002"
        for other in (1831100028, 1533101164):
            assert run(script, 2, quest, 1, other) == f"text {other}"

    flip = lua.execute("""
    UE = {UBlueprintPathsLibrary = {FileExists = function() return Off end}}
    Off = false
    return function(code)
      local C, log = assert(load(code, "x", "b"))(), ""
      local W = {SetText = function(_, t) log = log .. t .. ";" end}
      local no = {IsStart = function() return false end}
      local S = setmetatable({TaskType = 2, CurShowTaskID = 11214502, CurStepID = 1, WaitingAnimationEventList = {},
        Timer_AnimationEvent = no, Timer_EndCurAnimationEvent = no, RealShowTargetList = {{TransID = 7, DisplayActionID = 5}},
        TaskNavSystem = {GetCurTrackTaskID = function() return 11214502 end, GetTaskCurStepID = function() return 1 end}}, {__index = C})
      S.GetTargetEntryWidgetByIndex = function() return {Text_ActionName = W, Text_ActionName_1 = {SetText = function() end}} end
      for _, off in ipairs({false, false, true, true, false}) do
        Off = off
        S:CheckDisplayTask()
      end
      return log
    end""")
    # drawn once at the start, then only when the switch changes
    assert flip(script) == "Safe passcode: 0004;text 7;Safe passcode: 0004;"


if __name__ == "__main__":
    build("SafeCode", "safe-code", "lt_CSM_TN_EntryController_Task", patch, check, "v3")
