"""Run the optional visual controls in an isolated Lua 5.4 runtime with stand-ins."""
from pathlib import Path
import tempfile

from lupa import lua54


source = Path(__file__).resolve().parents[1] / "BureauCNCamera/Scripts/visuals.lua"
lua = lua54.LuaRuntime()
lua.globals().updateVisuals = lua.execute(source.read_text())
with tempfile.TemporaryDirectory() as tmp:
    lua.globals().folder = tmp
    lua.execute("""
    local function valid() return true end
    local function object(name)
        return {IsValid=valid,GetFullName=function() return name end}
    end
    local uid = object("info")
    uid.alpha = .75
    function uid:GetRenderOpacity() return self.alpha end
    function uid:SetRenderOpacity(n) self.alpha=n end
    local body = object("body")
    body.RenderTransform = {Scale={X=1,Y=1}}
    function body:SetRenderScale(v) self.RenderTransform.Scale=v end
    local panel = object("dialogue")
    panel.SPRichTextBlock_Hypertext = body
    function FindAllOf(class)
        if class=="UMG_Common_BottomPlayerInfo_C" then return {uid} end
        if class=="UMG_Scenario_Dialogue_C" then return {panel} end
    end
    function StaticFindObject() return object("mesh class") end
    function FName(key) return key end
    local hidden = {dyn_longhair1_03_m=true}
    local hair = object("hair")
    function hair:GetMaterial() return object("MI_MuninDefault_C_Hair01_A01") end
    function hair:GetBoneIndex() return 3 end
    function hair:IsBoneHiddenByName(k) return hidden[k] end
    function hair:HideBoneByName(k, mode) assert(mode==0); hidden[k]=true end
    function hair:UnHideBoneByName(k) hidden[k]=nil end
    local other = object("body mesh")
    function other:GetMaterial() return object("MI_Other") end
    local pc = object("controller")
    function pc:IsLocalController() return true end
    pc.Pawn = object("pawn")
    function pc.Pawn:K2_GetComponentsByClass() return {other,hair} end
    local function tick(bits)
        updateVisuals(folder,function() return bits end,function(_,fn,...) return fn(...) end,pc)
    end
    tick("1111")
    tick("1111")
    assert(uid.alpha==0 and body.RenderTransform.Scale.X==1.2)
    assert(hidden.dyn_longhair2_03_m and hidden.dyn_wavyhair_01_r)
    uid.alpha=.65 -- HUD on-show animation
    tick("1111")
    assert(uid.alpha==0)
    tick("0111")
    assert(uid.alpha==.65)
    tick("1111")
    uid.alpha=.2 -- another source took ownership
    tick("0001")
    assert(uid.alpha==.2 and body.RenderTransform.Scale.X==1)
    assert(not hidden.dyn_longhair2_03_m and hidden.dyn_longhair1_03_m and hidden.dyn_wavyhair_01_r)
    tick("0000")
    assert(not hidden.dyn_wavyhair_01_r)
    """)
    assert (Path(tmp) / 'visual-status.txt').read_text().strip() == '0000 off off off off'
print("Visual switch isolation and restoration passed")
