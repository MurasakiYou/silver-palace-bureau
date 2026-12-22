import tempfile
from pathlib import Path
from lupa import lua54

source = Path(__file__).resolve().parents[1] / 'BureauCNCamera/Scripts/main.lua'
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root/'Scripts').mkdir()
    entry = root/'Scripts/main.lua'
    entry.write_bytes(source.read_bytes())
    lua = lua54.LuaRuntime()
    lua.execute("""
    function LoopInGameThreadWithDelay(ms,cb) assert(ms==250); step=cb end
    function name(n) return {ToString=function() return n end} end
    function obj(n)
        return {IsValid=function(self) return not self.gone end,GetFullName=function() return n end,
            GetFName=function() return name(n) end}
    end
    function StaticFindObject(path)
        local k=path:match('%.[^.]+$'):sub(2)
        local m=obj(k)
        m.ForEachName=function(_,cb)
            for i,n in ipairs({'VELOCITY_EXPLORE','BattleFieldModify','CameraDebugger'}) do
                if not (missingReason and i==3) then cb(name(k..'::'..n),i+4) end
            end
        end
        m.ForEachProperty=function(_,cb)
            local p=obj(pitchKey or 'PitchLimit')
            p.GetFullName=function() return 'StructProperty foo' end
            p.GetStruct=function() return obj('Vector2D') end
            cb(p)
            local b=obj('bPitchLimitOverride')
            b.GetFullName=function() return 'BoolProperty foo' end
            cb(b)
        end
        return m
    end
    pc=obj('controller')
    function FindFirstOf(k)
        if k=='SPCameraGameSystem' then return sys else assert(k=='SPPlayerController');return pc end
    end
    starts,stops,writes=0,0,0
    function newSystem()
        if sys then sys.gone=true end
        sys=obj('camera')
        function sys:EnableStateEntryPointModify(ep,tag,cfg,priority)
            assert(ep==5 and tag==6 and priority==0)
            assert(cfg.bZoomResetEnabled==false)
            local b=cfg.BoneOverrideConfig
            assert(b.bPitchLimitOverride and not b.bCameraFOVOverride and not b.bYawLimitOverride)
            local range=b[pitchKey or 'PitchLimit']
            assert(range.X==-89.9 and range.Y==89.9)
            starts=starts+1
            if not invalid then return {id=starts} end
        end
        function sys:StopStateEntryPointModify(h)
            assert(h.id==starts)
            if denyRelease then return false end
            stops=stops+1
            return true
        end
        function sys:SetIgnoreDither(on,why)
            assert(why==7)
            writes=writes+1;solid=on
        end
    end
    time=100; os.time=function() return time end
    newSystem()
    """)
    def start():
        lua.execute('assert(loadfile(...))()',str(entry))
    def tick(bits, expected):
        (root/'switches.txt').write_text(bits+'\n')
        lua.execute('time=time+3; step()')
        actual=(root/'status.txt').read_text().strip()
        assert actual==expected, (actual,expected)
    start()
    tick('11','11 wait wait')
    lua.execute("pc.Pawn=obj('Munin')")
    tick('11','11 sent sent')
    tick('11','11 sent sent')
    lua.execute('assert(starts==1 and writes==2 and solid)')
    tick('10','10 sent off')
    lua.execute("assert(not solid); pc.Pawn=obj('Alf')")
    tick('10','10 sent off')
    lua.execute('assert(starts==2 and stops==1 and writes==3);denyRelease=true')
    tick('01','01 error sent')
    lua.execute('denyRelease=false')
    tick('01','01 off sent')
    tick('00','00 off off')
    lua.execute('assert(starts==2 and stops==2 and not solid); newSystem()')
    tick('11','11 sent sent')
    tick('bad','00 off off')
    lua.execute("newSystem();pitchKey='PitchLimitRange'; missingReason=true")
    start()
    tick('11','11 sent error')
    lua.execute('missingReason=false')
    tick('11','11 sent sent')
    lua.execute("pc.Pawn=nil")
    tick('11','11 wait wait')
    lua.execute("pc.Pawn=obj('New');invalid=true")
    tick('11','11 restart sent')
    tick('11','11 restart sent')
    lua.execute("assert(starts==5 and stops==4);newSystem();pitchKey='Unknown'")
    start()
    tick('11','11 error sent')
    print('Camera lifecycle, switch isolation, schema, timing, world change and failure tests passed')
