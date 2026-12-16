"""Build the solid characters mod: characters no longer fade out when the camera is close to them.

Keeps the game's own "ignore camera dither" flag on. Camera resets clear the flag, so it is set again four times a
second from the navigation system's OnCoreTick, which the game leaves empty and runs only in the world. The fade of
walls and props between the camera and the player is a separate system and stays. The Bureau's switch works live.

  python -m builder.solid_characters
"""

from lupa import lua54
from builder.lua_patch import build, off_check, replace_function

FUNCTION = """local C = {}
function C:OnCoreTick(DeltaTime)
%send
return C
"""
# CurPlayerPos is zero until the player exists. The close-up observe view keeps the fade, so you can see past yourself.
ADDED = """  self.SolidTime = (self.SolidTime or 0) + DeltaTime
  if self.SolidTime < 0.25 or self.CurPlayerPos.X == 0 then
    return
  end
  self.SolidTime = 0
  local Camera = _SP.CameraSystem
  Camera:SetIgnoreDither(not (Camera:IsObserveCameraActive() or OFF), UE.ECameraIgnoreDitherReason.CameraDebugger)
""".replace("OFF", off_check("solidCharacters"))


def patch(original):
    return replace_function(original, FUNCTION % "", FUNCTION % ADDED)


def check(script):
    """Run the patched script in Lua 5.4 against stand-ins for the game's objects."""
    lua = lua54.LuaRuntime()
    run = lua.execute("""
    UE = {ECameraIgnoreDitherReason = {CameraDebugger = 9}, UBlueprintPathsLibrary = {FileExists = function() return Off end}}
    Off = false
    _SP = {
      MakeClass = function() return {} end, CommonDefine = {LuaFilePath = {}}, BaseTypeUtil = {}, SPUtil = {}, PathUtil = {DirectoryType = {Saved = 2}, CombinePathByType = function(p) return p end},
      CameraSystem = {
        IsObserveCameraActive = function() return Observe end,
        SetIgnoreDither = function(_, on, reason) Calls = (Calls or "") .. tostring(on) .. reason .. " " end,
      },
    }
    return function(code)
      local C = assert(load(code, "x", "b"))()
      local S = {CurPlayerPos = {X = 0}}
      C.OnCoreTick(S, 1)       -- no player yet
      S.CurPlayerPos.X = 5
      C.OnCoreTick(S, 0.1)     -- waited long enough already
      C.OnCoreTick(S, 0.1)     -- too soon
      Observe = true
      C.OnCoreTick(S, 0.2)
      Observe, Off = false, true
      C.OnCoreTick(S, 1)
      Off = false
      C.OnCoreTick(S, 1)
      return Calls
    end""")
    assert run(script) == "true9 false9 false9 true9 "


if __name__ == "__main__":
    build("SolidCharacters", "solid-characters", "s_CSM_N_Navigation", patch, check, "v2")
