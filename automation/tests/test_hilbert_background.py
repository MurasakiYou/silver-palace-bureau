"""Offline Hilbert navigation and unfocused input replays. All window I/O is mocked."""
from dataclasses import replace
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np

from automation.tasks import hilbert as h
from automation.core import inputs as real_inputs
from automation.tasks.hilbert_vision import HilbertVision, OcrBox


HEADER = "BureauHilbertNav\t1\t7\t4\t0\t101\t0\t0\t0\t1\t100\t200\t10\t1\t0"
DOOR = "D\t7\t102\t1\t1\t1\t0\t0\t900\t200\t10\t0\t60\t65"
CLERK = "N\t32\t202\t2\t72\t1\t400\t200\t10"
HEAL = "N\t33\t203\t4\t73\t1\t410\t200\t10"
PROMPT = "U\t73\t2\t73,72"
ROOM = "\n".join((HEADER, DOOR, CLERK, HEAL, PROMPT, "End\t5"))
NAV = h._parse_nav(ROOM.splitlines())
EMPTY = replace(NAV, npcs=(), doors=(), selected_interact_id=0, row_interact_ids=())
RECT = (-1600, 100, 1280, 720)
WORLD = h.HilbertObservation("find_target")
FRAME = np.ones((720, 1280, 3), dtype=np.uint8)
ROOM5 = h._parse_nav([
    "BureauHilbertNav\t1\t7\t5\t1\t101\t0\t0\t0\t1\t100\t200\t10\t1\t0",
    "D\t1012\t102\t1\t1\t1\t0\t0\t900\t200\t10\t0\t60\t65",
    "D\t1014\t104\t2\t1\t1\t0\t0\t100\t900\t10\t0\t60\t65",
    "N\t12\t202\t1\t71\t1\t110\t200\t10",
    "U\t71\t1\t71", "End\t5",
])


def box(text, x=.50, y=.50):
    return OcrBox(text, .99, x, y, x - .02, y - .01, x + .02, y + .01)


ROOM5_HUD = [box("Esc", .03, .05), box("Progress", .07, .15), box("Check-In Incentives", .72, .16),
             box("5/12", .07, .19), box("335", .07, .21), box("Tiers of Glory Difficulty IV", .14, .24),
             box("Select a room door to enter", .13, .28), box("(Optional) Use Vitality to receive", .14, .32),
             box("rewards", .07, .35)]


def classify_boxes(boxes, **options):
    vision = HilbertVision(use_ocr=False)
    vision.ocr_region = lambda frame, x0, y0, x1, y1, **kw: [
        b for b in boxes if x0 <= b.cx <= x1 and y0 <= b.cy <= y1]
    vision._distant_doors = Mock(return_value=[])
    vision.final_beacon = Mock(return_value=None)
    return vision.classify(FRAME, cursor_visible=True, **options)


def npc(kind, **changes):
    return replace(h.NavNPC(kind, 100 + kind, kind, 70 + kind, True, (700, 800, 10)), **changes)


def door(kind, **changes):
    return replace(NAV.doors[0], npc_id=kind, event_type=kind, **changes)


class Snapshot(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "nav"
        self.enterContext(patch.object(h.time, "sleep"))

    def test_active_and_no_prompts(self):
        self.path.write_text(ROOM, encoding="utf8")
        nav = h.read_nav(self.path)
        self.assertEqual((nav.step, nav.seq, nav.event_id, nav.player, nav.fwd), (4, 7, 101, (100, 200, 10), (1, 0)))
        self.assertEqual((nav.doors[0].pos, nav.doors[0].ext_y), ((900, 200, 10), 65))
        self.assertEqual(nav.npcs[0].interact_id, 72)
        self.assertEqual((nav.selected_interact_id, nav.row_interact_ids), (73, (73, 72)))
        self.path.write_text(HEADER + "\nU\t0\t0\t\nEnd\t2\n")
        self.assertEqual(h.read_nav(self.path), EMPTY)

    def test_missing_reset_stale_and_future(self):
        self.assertIsNone(h.read_nav(self.path))
        self.path.write_text("BureauHilbertNav\t1\t8\tnone\nEnd\t1")
        self.assertIsNone(h.read_nav(self.path))
        self.path.write_text(ROOM)
        for stamp in (time.time() - 2, time.time() + 3):
            os.utime(self.path, (stamp, stamp))
            self.assertIsNone(h.read_nav(self.path))

    def test_exit_reset_must_be_complete_fresh_and_after_click(self):
        self.assertIsNone(h.read_nav(self.path, reset_after_ns=0))
        reset = "BureauHilbertNav\t1\t8\tnone\nEnd\t1"
        self.path.write_text(reset[:-1])
        self.assertIsNone(h.read_nav(self.path, reset_after_ns=0))
        self.path.write_text(reset)
        stamp = self.path.stat().st_mtime_ns
        self.assertIsNone(h.read_nav(self.path, reset_after_ns=stamp))
        self.assertEqual(h.read_nav(self.path, reset_after_ns=stamp - 1), "none")
        with patch.object(h.time, "time", return_value=stamp / 1e9 + 2):
            self.assertIsNone(h.read_nav(self.path, reset_after_ns=0))

    def test_lua_spawned_starter_duplicate_prompts_and_error_path(self):
        # Run the actual export fragment without an installed game or a prebuilt pak.
        from builder.hilbert_nav import HILBERT_EXPORT, lua54
        vm = lua54.LuaRuntime()
        vm.execute("""
            local function yes() return true end
            local function no() return false end
            local gameplay = {
                InstanceIDToNPCData={[1]={NPCTableID=1,InteractingObjectInstanceID=77},
                                     [2]={NPCTableID=2},[3]={NPCTableID=3}},
                GetCurrentStepInfo=function() return {} end, IsInBattle=no, IsInFightWorldState=no,
                IsInTransmit=no, AreGameplayRoomsReady=yes
            }
            local ui = {GetShowDataList=function() return {{InstanceID=77},{InstanceID=77}} end,
                        IsUIActionInstanceIDCurrentSelected=yes}
            local modules = {
                WantedPosterGameplay={GetWantedMode=yes,GetGameplaySystem=function()
                    return {GetGameplay=function() return gameplay end} end},
                RoleManager={GetCurrentCharacterFeetLocation=function() return 0,0,0 end},
                InteractingObjectSubModule={GetSubModuleSystem=function() return ui end,
                                            GetInteractingObjectActorLocation=no}
            }
            local camera = {GetActorForwardVector=function() return {X=1,Y=0} end}
            UE = {UGameplayStatics={GetPlayerCameraManager=function() return camera end}}
            files = {}
            _SP = {
                ModuleManager={CurrentModule={SubModules=modules}}, GetWorld=yes,
                SceneManager={IsLoading=no,IsReturningToStartUp=no},
                DataManager={DataEnumTypeConfig={WantedModeType={HilbertHotel=true}},DBConfig={TableType={}},
                    GetTable=function() return {{NPCType=7,Appearance=42,HideState=1},
                                                {NPCType=7,Appearance=0},{NPCType=7}} end},
                PathUtil={DirectoryType={}},LoadManager={EncodingOptions={},
                    SaveStringToFile=function(_,path,body) files[path]=body end}
            }
            function tick(self,DeltaTime)
        """ + HILBERT_EXPORT + """
            end
            tick({},0.2)
            modules.WantedPosterGameplay.GetWantedMode=function() error("test failure") end
            tick({},0.2)
        """)
        files = vm.globals().files
        nav = h._parse_nav(files["LocalCache/BureauHilbertNav.txt"].splitlines())
        self.assertEqual(nav.row_interact_ids, (77,))
        self.assertEqual([n.has_appearance for n in nav.npcs], [True, False, False])
        self.assertEqual(h.nav_target(nav).interact_id, 77)
        self.assertIn("test failure", files["LocalCache/BureauHilbertError.txt"])
        self.assertEqual(set(files), {"LocalCache/BureauHilbertNav.txt", "LocalCache/BureauHilbertError.txt"})

    def test_invalid_and_replaced_during_read(self):
        for bad in ("", ROOM[:-1], ROOM + "\nEnd\t6", ROOM.replace("End\t5", "End\t4"),
                    ROOM.replace(CLERK, "N\t7"), ROOM.replace(DOOR, "X\t1"),
                    ROOM.replace(PROMPT, "U\t72\t1\t73"), ROOM.replace(PROMPT, "U\t72\t2\t72"),
                    ROOM.replace("\t900", "\tnan"), ROOM.replace("\t400", "\tinf"),
                    ROOM.replace(HEADER, HEADER[:-3] + "0\t0"), ROOM.replace("1\t1\t0\t0\t900", "2\t1\t0\t0\t900")):
            with self.subTest(bad=bad):
                self.path.write_text(bad)
                self.assertIsNone(h.read_nav(self.path))
        self.path.write_text(ROOM)
        with patch.object(Path, "read_text", side_effect=[ROOM[:40], ROOM]):
            self.assertEqual(h.read_nav(self.path), NAV)
        path = Mock()
        stamp = time.time_ns()
        path.stat.side_effect = [Mock(st_mtime_ns=t) for t in (stamp - 1, stamp, stamp, stamp)]
        path.read_text.side_effect = [ROOM.replace("73,72", "72,73"), ROOM]
        self.assertEqual(h.read_nav(path), NAV)


class Navigation(unittest.TestCase):
    def test_starters_and_gates(self):
        hidden = npc(7, has_appearance=False)
        for k in (7, 8, 10, 13, 3):
            room = replace(EMPTY, npcs=(hidden, npc(k)))
            self.assertEqual(h.nav_target(room), npc(k))
            self.assertIsNone(h.nav_target(room, cleared=True))
            for flags in (dict(in_battle=True), dict(in_fight_state=True), dict(rooms_ready=False),
                          dict(in_transmit=True), dict(status=1)):
                self.assertIsNone(h.nav_target(replace(room, **flags)))
        self.assertIsNone(h.nav_target(replace(EMPTY, npcs=(hidden,))))

    def test_shop_and_vitality(self):
        self.assertEqual(h.nav_target(replace(NAV, status=1)), NAV.npcs[0])
        self.assertEqual(h.nav_target(NAV, shop=False), NAV.doors[0])
        final = replace(EMPTY, npcs=(npc(1), npc(6)))
        self.assertEqual(h.nav_target(final), npc(6))
        self.assertIsNone(h.nav_target(final, checkout=False))
        self.assertEqual(h.nav_target(final, redeem=True), npc(1))
        for redeem in (False, True):
            self.assertIsNone(h.nav_target(replace(EMPTY, npcs=(npc(1),)), redeem=redeem))

    def test_active_door_order(self):
        ignored = (door(3, enabled=False), door(3, consumed=True), door(3, portal_created=False))
        for safe, order in ((True, [3, 1, 6, 4, 2]), (False, [3, 1, 2, 6, 4])):
            for i, kind in enumerate(order):
                room = replace(EMPTY, doors=ignored + tuple(map(door, reversed(order[i:]))))
                self.assertEqual(h.nav_target(room, avoid_elite=safe), door(kind))
        self.assertEqual(h.nav_target(replace(EMPTY, doors=(door(2), door(99)))), door(99))

    def test_eight_headings_and_rotated_camera(self):
        for dx, dy, keys in ((1, 0, "w"), (1, 1, "wd"), (0, 1, "d"), (-1, 1, "sd"),
                             (-1, 0, "s"), (-1, -1, "sa"), (0, -1, "a"), (1, -1, "wa")):
            self.assertEqual(h.nav_walk_action((1, 0), dx, dy)[0], tuple(keys))
            self.assertEqual(h.nav_walk_action((0, .7), -dy, dx)[0], tuple(keys))
        self.assertGreater(h.nav_walk_action((1, 0), 1200, 0)[1], h.nav_walk_action((1, 0), 75, 0)[1])

    def test_approach_then_cross_from_either_side(self):
        for sign in (-1, 1):
            route = h.NavWalk(door(1, pos=(0, 0, 10), yaw=90))
            self.assertAlmostEqual(route.waypoint((200, sign * 80, 10))[1], sign * 145)
            self.assertEqual(route.waypoint((10, sign * 140, 10)), (0, 0, 10))
            for y in (30, -10):
                self.assertAlmostEqual(route.waypoint((0, sign * y, 10))[1], -sign * 135)

    def test_two_stalls_alternating_recovery_and_progress(self):
        route = h.NavWalk(npc(3, pos=(900, 200, 10)))
        actions = [route.burst(replace(EMPTY, seq=i)) for i in range(7)]
        self.assertEqual(["".join(k) for k, _ in actions], ["w", "w", "d", "wd", "w", "a", "wa"])
        self.assertGreater(actions[5][1], actions[2][1])
        route.burst(replace(EMPTY, seq=8, player=(300, 200, 10)))
        self.assertEqual(route.stalls, 0)

    def test_fast_angled_crossing_does_not_bounce_off_frame(self):
        for angle in (18, 21, 24, 27):
            with self.subTest(angle=angle):
                route = h.NavWalk(door(1, pos=(0, 0, 10)))
                pos = complex(-160, 0)
                forward = complex(math.cos(math.radians(angle)), math.sin(math.radians(angle)))
                for seq in range(12):
                    keys, duration = route.burst(replace(EMPTY, seq=seq, player=(pos.real, pos.imag, 10),
                                                         fwd=(forward.real, forward.imag)))
                    delta = sum(dict(w=1, d=1j, s=-1, a=-1j)[k] for k in keys)
                    pos += delta / abs(delta) * forward * 800 * duration
                    if pos.real >= 0:
                        self.assertLess(abs(pos.imag), 60)
                        break
                else:
                    self.fail("did not cross")


class Runner(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.window = self.enterContext(patch.object(h, "window"))
        self.inputs = self.enterContext(patch.object(h, "inputs"))
        self.nav = self.enterContext(patch.object(h, "read_nav", return_value=EMPTY))
        self.enterContext(patch.object(h.time, "sleep"))
        self.enterContext(patch.object(h, "PromptDetector"))
        self.enterContext(patch.object(h, "KeyEdge"))
        self.enterContext(patch.object(h, "HilbertVision"))
        self.enterContext(patch.object(h.capture, "WindowRoiCapture"))
        self.enterContext(patch.object(h.threading, "Thread"))
        self.enterContext(patch.object(h, "_notify_toast"))
        self.enterContext(patch.object(h, "is_cursor_visible", return_value=False))
        self.window.is_foreground.return_value = self.window.is_minimized.return_value = False
        self.window.find_game_window.return_value = 42
        self.window.client_rect.return_value = RECT
        r = self.r = h.HilbertRunner(live_dir=Path(root), max_steps=1)
        r._note_state = Mock()
        r.keys.poll.return_value = set()
        r.vision.classify.return_value = WORLD
        r._win_cap.capture_roi_bgr.return_value = FRAME
        self.inputs.post_hover_click.return_value = True

    def tick(self, nav, obs=WORLD):
        self.nav.return_value = nav
        self.r.vision.classify.return_value = obs
        return self.r._bg_tick(42, RECT, FRAME)

    def test_room5_chest_nameplate_routes_to_door_without_attempting_claim(self):
        self.r.spend_vitality = True
        for i, extra in enumerate(([], [box("Claim Rewards", .60)], [box("Weekly free rewards remaining: 2")],
                                   [box("Use Vitality to obtain Check-In Incentives"), box("Claim Rewards", .6, .7)])):
            with self.subTest(extra=extra):
                obs = classify_boxes(ROOM5_HUD + extra, redeem=True, door_search=bool(i))
                self.assertEqual((obs.state, obs.menu, obs.progress, obs.final_room),
                                 ("select_door", False, "5/12", False))
                self.tick(replace(ROOM5, seq=7 + i), obs)
                self.assertEqual(self.r._nav_walk.target.npc_id, 1012)
                self.assertEqual(self.r._cleared, "5/12")
                self.assertIsNone(self.r._redeem_search_since)
                self.assertFalse(self.r._redeem_done)
                self.assertFalse(json.loads(self.r.status_file.read_text())["claimAttempted"])
        self.assertEqual(self.inputs.post_keys_hold.call_args_list[0].args[:2], (42, ("w",)))
        self.inputs.post_key_tap.assert_not_called()
        self.inputs.post_hover_click.assert_not_called()

    def test_final_room_nameplate_and_vitality_objective_are_world(self):
        boxes = [box("Progress", .07, .15), box("12/12", .07, .19), box("Check-In Incentives", .72, .16),
                 box("Interact to finish this run and tally the results", .15, .28),
                 box("(Optional) Use Vitality to receive rewards", .14, .32)]
        obs = classify_boxes(boxes, redeem=True)
        self.assertEqual((obs.state, obs.menu, obs.progress, obs.final_room), ("find_target", False, "12/12", True))

    def test_incentives_popup_controls_and_unreadable_frame(self):
        title = [box("Check-In Incentives", .5, .10)]
        buttons = [box("Give Up", .25, .88), box("Claim (1x)", .5, .88), box("Claim (2x)", .75, .88)]
        obs = classify_boxes(title + buttons)
        self.assertEqual(obs.state, "redeem_popup")
        self.assertEqual((obs.give_up_pos, obs.claim_1x_pos, obs.claim_2x_pos), tuple((b.cx, b.cy) for b in buttons))
        unreadable = classify_boxes(title + [box("Weekly free rewards remaining: 2")])
        self.assertEqual(unreadable.state, "redeem_popup")
        for enabled in (False, True):
            self.r.spend_vitality = enabled
            self.tick(EMPTY, unreadable)
            self.assertFalse(self.r._redeem_done)
            self.assertFalse(self.r._redeem_step)
        self.inputs.post_key_tap.assert_not_called()
        self.inputs.post_hover_click.assert_not_called()
        self.tick(EMPTY, obs)
        self.assertEqual(self.r._redeem_step, "2x")

    def test_room12_claims_recovered_from_button_row(self):
        overview = [box("155/240"), box("Check-In Incentives"), box("Available"),
                    box("Use Vitality to obtain Check-In Incentives"), box("Give Up", .32, .70)]
        row = [box("Claim (1x)", .50, .70), box("Claim (2×)", .68, .70)]
        vision = HilbertVision(use_ocr=False)
        read = vision.ocr_region = Mock(side_effect=[[], overview, row])  # quick panel header, overview, buttons
        obs = vision.classify(FRAME, cursor_visible=True, redeem=True)
        self.assertEqual(obs.state, "redeem_popup")
        self.assertEqual((obs.give_up_pos, obs.claim_1x_pos, obs.claim_2x_pos),
                         ((.32, .70), (.50, .70), (.68, .70)))
        self.assertEqual([c.kwargs["max_w"] for c in read.call_args_list[-2:]], [1280, 1600])
        np.testing.assert_allclose(read.call_args.args[1:], (.18, .62, .86, .78))

    def test_inverted_row_requires_multiplier_and_recovers_give_up(self):
        vision = HilbertVision(use_ocr=False)
        read = vision.ocr_region = Mock(side_effect=[
            [box("Use Vitality to obtain Check-In Incentives")],
            [box("Claim Rewards"), box("Claim 120"), box("Give Up", .32, .7)],
            [box("Claim 2", .68, .7)]])
        obs = vision._classify_menu(FRAME)
        self.assertEqual((obs.state, obs.give_up_pos, obs.claim_1x_pos, obs.claim_2x_pos),
                         ("redeem_popup", (.32, .7), None, (.68, .7)))
        self.assertEqual([c.args[1:] for c in read.call_args_list[1:]], [(.18, .60, .86, .82)] * 2)
        self.assertEqual([c.kwargs["invert"] for c in read.call_args_list[1:]], [False, True])

    def test_partial_claim_read_merges_only_confirmed_multipliers(self):
        for title, one, two in (("住宿激励", "单倍领取", "双倍领取"),
                                ("Check-In Incentives", "Claim(1x)", "Claim 2x"),
                                ("Check-In Incentives", "Claim (1)", "Claim (2×) x120")):
            with self.subTest(one=one):
                vision = HilbertVision(use_ocr=False)
                vision.ocr_region = Mock(side_effect=[
                    [box(title), box(one, .5, .7)], [box(two, .68, .7)]])
                obs = vision._classify_menu(FRAME)
                self.assertEqual((obs.state, obs.claim_1x_pos, obs.claim_2x_pos),
                                 ("redeem_popup", (.5, .7), (.68, .7)))

    def test_give_up_only_then_claim_on_second_tick(self):
        self.r.spend_vitality = True
        popup = h.HilbertObservation("redeem_popup", menu=True, give_up_pos=(.32, .7))
        with patch.object(self.r, "_click_norm") as click:
            self.tick(EMPTY, popup)
            click.assert_not_called()
            self.assertTrue(self.r._redeem_pending)
            self.tick(EMPTY, replace(popup, claim_2x_pos=(.68, .7)))
            click.assert_called_once_with(RECT, .68, .7, spending=True)
        self.assertEqual(self.r._redeem_step, "2x")
        self.assertEqual(self.r._redeem_empty_ticks, 0)

    def test_give_up_needs_three_consecutive_empty_ticks(self):
        del self.r._note_state  # exercise the real state transitions
        self.r.spend_vitality = True
        popup = h.HilbertObservation("redeem_popup", menu=True, give_up_pos=(.32, .7))
        with patch.object(self.r, "_click_norm") as click:
            self.tick(EMPTY, popup)
            self.tick(EMPTY, h.HilbertObservation("unknown", menu=True, wait_for_read=True))
            for _ in range(2):
                self.tick(EMPTY, popup)
                click.assert_not_called()
                self.assertTrue(self.r._redeem_pending)
            self.tick(EMPTY, popup)
            click.assert_called_once_with(RECT, .32, .7)
        self.assertTrue(self.r._redeem_done)

    def test_redeem_entry_keeps_newest_30_snapshots_and_sidecars_by_mtime(self):
        del self.r._note_state
        folder = self.r.snaps_dir
        folder.mkdir()
        for i in range(30):
            jpg = folder / f"2100{i:02d}_shop.jpg"
            jpg.touch()
            jpg.with_suffix(".txt").touch()
            os.utime(jpg, (1000 + i, 1000 + i))
        popup = h.HilbertObservation("redeem_popup", menu=True, give_up_pos=(.32, .7))
        with patch.object(h.time, "strftime", return_value="173524"):
            self.r._note_state(popup, FRAME)
        expected = {f"2100{i:02d}_shop" for i in range(1, 30)} | {"173524_redeem_popup"}
        for ext in ("jpg", "txt"):
            self.assertEqual({p.stem for p in folder.glob(f"*.{ext}")}, expected)

    def test_room5_pause_precedes_lobby_event_and_world(self):
        for name in ("Check-In Incentives", "Check-In-Incentives"):
            labels = ["Paused", "Progress", "5/12", name, "335", "Tiers of Glory Difficulty IV",
                      "Continue", "Save Progress", "Exit Battle", "Unstuck"]
            obs = classify_boxes([box(t, .70) for t in labels])
            self.assertEqual(obs.state, "pause_menu")
            self.r._last_esc = 0.
            self.tick(ROOM5, obs)
            self.inputs.post_key_tap.assert_called_once()
            self.assertEqual(self.inputs.post_key_tap.call_args.args, (42, "esc"))
            self.inputs.post_key_tap.reset_mock()
        self.inputs.post_keys_hold.assert_not_called()
        self.inputs.post_hover_click.assert_not_called()
        for cues in (["Paused", "Continue", "Unstuck"], ["Save Progress", "Exit Battle"]):
            self.assertEqual(classify_boxes(ROOM5_HUD + [box(t) for t in cues]).state, "pause_menu")
        self.assertEqual(classify_boxes([box("Progress"), box("Continue")]).state, "event")

    def test_nav_log_on_target_change_interval_and_recovery(self):
        with patch.object(h.time, "monotonic", return_value=100.) as clock, self.assertLogs(level="INFO") as logs:
            for i, x in enumerate((100, 150, 200, 200, 200)):
                self.tick(replace(ROOM5, seq=7 + i, player=(x, 200, 10)))
                clock.return_value += 2
            self.tick(replace(ROOM5, seq=12, doors=ROOM5.doors[1:]))
        lines = [s for s in logs.output if "nav " in s]
        self.assertEqual(len(lines), 5)
        self.assertIn("target=D 1012 (battle door) distance=655cm keys=w duration=0.40s player=(100,200,10)", lines[0])
        self.assertIn("player=(200,200,10)", lines[1])
        self.assertIn("nav stall", lines[2])
        self.assertIn("nav sidestep", lines[3])
        self.assertIn("target=D 1014", lines[4])

    def test_startup_no_focus_and_foreground_fallback(self):
        self.nav.return_value = replace(EMPTY, npcs=(npc(3),))
        self.assertEqual(self.r.run(), "max-steps")
        self.window.focus.assert_not_called()
        self.assertEqual(self.inputs.post_keys_hold.call_args.args[:2], (42, ("w", "d")))
        self.inputs.move_rel.assert_not_called()
        self.window.is_foreground.return_value = True
        with patch.object(h.capture, "capture_screen_bgr", return_value=FRAME), patch.object(self.r, "_scan_room") as scan:
            self.nav.return_value = replace(self.nav.return_value, seq=9)
            self.r.run()
            self.inputs.keys_hold.assert_called_once()
            scan.assert_not_called()
            self.nav.return_value = None
            self.r.run()
            scan.assert_called_once()

    def test_missing_grace_and_automatic_resume(self):
        self.tick(None)
        self.assertEqual(self.r.phase, "waiting")
        self.r._nav_missing_since -= 5
        self.tick(None)
        self.assertEqual(self.r.detail, h.FOCUS_TURN)
        self.tick(replace(EMPTY, doors=(door(1),)))
        self.inputs.post_keys_hold.assert_called_once()
        self.assertEqual(self.r.phase, "navigating")

    def test_wheel_then_new_selection_only(self):
        purchase = h.HilbertObservation("start_prompt", interact_label="purchase")
        self.tick(NAV, purchase)
        self.tick(NAV, purchase)
        self.inputs.post_mouse_wheel.assert_called_once_with(42, -1, -960, 460)
        self.inputs.post_key_tap.assert_not_called()
        self.tick(replace(NAV, seq=8, selected_interact_id=72))
        self.assertEqual(self.inputs.post_key_tap.call_args.args, (42, "f"))
        self.assertEqual(self.r._shop_prompts, 1)
        self.r._shop_visit = {}
        self.tick(replace(NAV, seq=9))
        self.assertTrue(self.r._shop_done)
        self.inputs.post_keys_hold.assert_called_once()
        self.tick(replace(NAV, seq=10, step=10))
        self.assertFalse(self.r._shop_done)
        self.assertEqual(self.inputs.post_mouse_wheel.call_count, 2)

    def test_no_nav_purchase_requires_highlight(self):
        prompt = h.HilbertObservation("start_prompt", interact_label="purchase")
        self.r.vision.highlighted_purchase.side_effect = [False, True]
        self.tick(None, prompt)
        self.inputs.post_key_tap.assert_not_called()
        self.tick(None, prompt)
        self.inputs.post_key_tap.assert_called_once()
        self.assertEqual(self.r.vision.highlighted_purchase.call_count, 2)

    def test_no_stamina_or_restore_from_conflicting_prompt(self):
        room = replace(EMPTY, npcs=(npc(1), npc(6)), row_interact_ids=(71, 76), selected_interact_id=71)
        self.tick(room, h.HilbertObservation("start_prompt", interact_label="check out"))
        self.inputs.post_key_tap.assert_not_called()
        self.inputs.post_mouse_wheel.assert_called_once()
        self.tick(replace(room, seq=8, selected_interact_id=76))
        self.inputs.post_key_tap.assert_called_once()
        self.tick(replace(room, seq=9, npcs=(npc(1),), row_interact_ids=(71,)))
        self.inputs.post_keys_hold.assert_not_called()
        self.inputs.post_key_tap.assert_called_once()

    def test_ocr_starters_and_verified_battle(self):
        self.tick(replace(EMPTY, npcs=(npc(3),)), h.HilbertObservation("start_prompt", interact_label="start event"))
        self.tick(replace(EMPTY, seq=8, npcs=(npc(7),), selected_interact_id=77, row_interact_ids=(77,)))
        self.assertEqual(self.inputs.post_key_tap.call_count, 2)
        with patch.object(self.r, "_run_battle_slice", return_value=True) as fight:
            self.tick(replace(EMPTY, seq=9, in_battle=True))
            fight.assert_called_once()
        self.inputs.post_keys_hold.assert_not_called()

    def test_sole_action_without_selection_never_implies_purchase(self):
        self.tick(replace(EMPTY, npcs=(npc(2),), row_interact_ids=(72,)))
        self.inputs.post_key_tap.assert_not_called()
        self.tick(replace(EMPTY, seq=8, npcs=(npc(3),), row_interact_ids=(73,)))
        self.inputs.post_key_tap.assert_called_once()

    def test_hold_interrupts(self):
        room = replace(EMPTY, npcs=(npc(3),))
        for changed in (None, replace(room, step=5), replace(room, in_transmit=True),
                        replace(room, rooms_ready=False), replace(room, in_fight_state=True),
                        replace(room, in_battle=True), replace(room, row_interact_ids=(73,))):
            self.nav.side_effect = [room, room, changed]
            self.r._nav_walk = None
            self.inputs.post_keys_hold.side_effect = lambda *a, **kw: self.assertFalse(kw["keep_going"]())
            self.tick(room)
        self.assertEqual(self.inputs.post_keys_hold.call_count, 7)
        self.nav.side_effect = None
        self.r._nav_walk = None
        self.r.keys.poll.side_effect = [set(), set(), {h.VK_F10}]
        self.tick(room)
        self.assertEqual(self.r._stop_reason, "hotkey-f10")

    def test_modal_hides_hud_and_both_keys_are_released(self):
        rng = np.random.default_rng(4)
        frame = rng.integers(0, 255, FRAME.shape, dtype=np.uint8)
        self.r.vision._door_hud = HilbertVision._door_hud
        self.r._bg_hud = self.r._walk_hud(frame[:224, :224])
        self.r._win_cap.capture_roi_bgr.side_effect = [frame[:224, :224], FRAME[:224, :224]]
        self.assertTrue(self.r._hud_still_visible(42, 1280, 720))
        with (patch.object(real_inputs, "post_activate"), patch.object(real_inputs, "post_key_down") as down,
              patch.object(real_inputs, "post_key_up") as up):
            real_inputs.post_keys_hold(42, ("w", "a"), .3, keep_going=lambda: self.r._hud_still_visible(42, 1280, 720))
            self.assertEqual([c.args for c in down.call_args_list], [(42, "w"), (42, "a")])
            self.assertEqual([c.args for c in up.call_args_list], [(42, "a"), (42, "w")])

    def test_background_combat_releases_on_transmit(self):
        self.r._nav = replace(EMPTY, in_battle=True)
        self.r._in_battle = True
        self.r.lmb_mode, self.r._bg_hwnd = "bg", 42
        self.nav.return_value = replace(EMPTY, in_transmit=True)
        with patch.object(h.time, "monotonic", side_effect=[0, 0, .2, .2]):
            self.assertTrue(self.r._run_battle_slice(42, RECT))
        self.inputs.post_mouse_up.assert_called_once()
        self.assertIsNone(self.r.lmb_mode)

    def test_hover_contention_and_backoff_recover(self):
        obs = h.HilbertObservation("event", menu=True, click_pos=(.25, .5))
        self.inputs.post_hover_click.return_value = False
        for reason in ["mouse", "cancelled"] * 8:
            self.inputs.last_hover_abort.return_value = reason
            self.tick(EMPTY, obs)
            self.assertEqual(self.r._bg_stalls, 0)
        self.inputs.post_hover_click.assert_called_with(42, 320, 360, client_origin=RECT[:2], wait_buttons_s=.12,
                                                        keep_going=self.r._keep_going, raise_on_uncertain=False)
        self.inputs.post_hover_click.return_value = True
        for _ in range(h.BG_STALL_TICKS + 1):
            self.tick(EMPTY, obs)
        self.assertEqual(self.r.phase, "waiting")
        self.tick(EMPTY, obs)
        self.assertEqual(self.r.phase, "event")
        self.inputs.click.assert_not_called()

    def test_claim_uncertain_release_waits_and_persists_attempt(self):
        r = self.r
        r.spend_vitality = True
        popup = h.HilbertObservation("redeem_popup", menu=True, claim_2x_pos=(.7, .8))

        def release(*args, **kwargs):
            self.assertTrue(kwargs["raise_on_uncertain"])
            self.assertEqual((r._redeem_step, r._redeem_clicks, r._redeem_clicked_at), ("2x", 1, 100.))
            self.assertTrue(json.loads(r.status_file.read_text())["claimAttempted"])
            raise OSError("off target on release")

        self.inputs.post_hover_click.side_effect = release
        with patch.object(h.time, "monotonic", return_value=100.) as clock:
            with self.assertLogs(level="WARNING"):
                self.tick(EMPTY, popup)
            clock.return_value += h.REDEEM_WAIT_S - .01
            self.tick(EMPTY, popup)
            self.inputs.post_hover_click.assert_called_once()
            self.assertEqual((r._redeem_step, r._redeem_clicks, r._redeem_clicked_at), ("2x", 1, 100.))
            r._write_status("stopped", force=True, resumable=True)
            self.assertTrue(json.loads(r.status_file.read_text())["claimAttempted"])
            self.tick(EMPTY, h.HilbertObservation("dismiss", menu=True))
            self.assertFalse(r._redeem_pending)

    def test_claim_pre_down_abort_retries_and_restores_topup_fallback(self):
        r = self.r
        r.spend_vitality = True
        popup = h.HilbertObservation("redeem_popup", menu=True, claim_2x_pos=(.7, .8), claim_1x_pos=(.4, .8))
        self.inputs.post_hover_click.side_effect = [False, True, real_inputs.ClickAborted("busy"), True]
        self.inputs.last_hover_abort.return_value = "mouse"
        self.tick(EMPTY, popup)
        self.assertEqual((r._redeem_step, r._redeem_clicks, r._redeem_clicked_at), ("", 0, 0.))
        self.assertFalse(json.loads(r.status_file.read_text())["claimAttempted"])
        r._write_status("stopped", force=True, resumable=True)
        self.assertFalse(json.loads(r.status_file.read_text())["claimAttempted"])
        self.tick(EMPTY, popup)
        self.assertEqual(r._redeem_step, "2x")
        first = r._redeem_clicked_at
        self.tick(EMPTY, h.HilbertObservation("stamina_topup", menu=True))
        self.tick(EMPTY, popup)
        self.assertEqual((r._redeem_step, r._redeem_clicks, r._redeem_clicked_at, r._redeem_topup),
                         ("2x", 1, first, True))
        self.tick(EMPTY, popup)
        self.assertEqual((r._redeem_step, r._redeem_clicks), ("1x", 1))
        self.assertEqual([call.args[1] for call in self.inputs.post_hover_click.call_args_list], [896, 896, 512, 512])

    def test_purchase_pre_down_retry_then_uncertain_release_waits_for_balance(self):
        card = h.ShopCard("Item", 100, 2, 1, False, .4, .7)
        scan = h.ShopScan(200, [card], 100, (.85, .9), True)
        obs = h.HilbertObservation("shop", menu=True, shop=scan)
        self.r._bg_step(obs, 42, RECT)
        visit = self.r._shop_visit
        visit.pop("scroll")
        visit.update(stationary=True, selected=(card.nx, card.ny, card.price))
        self.inputs.post_hover_click.side_effect = real_inputs.ClickAborted("busy")
        self.r._bg_step(obs, 42, RECT)
        self.assertIsNone(visit["pending"])
        self.assertIsNotNone(visit["selected"])

        def release(*args, **kwargs):
            self.assertTrue(kwargs["raise_on_uncertain"])
            self.assertEqual(visit["pending"], (200, card))
            raise OSError("off target on release")

        self.inputs.post_hover_click.side_effect = release
        with self.assertLogs(level="WARNING"):
            self.r._bg_step(obs, 42, RECT)
        self.assertEqual(visit["pending"], (200, card))
        self.assertIsNone(visit["selected"])
        scan.balance = None
        self.r._bg_step(obs, 42, RECT)
        self.assertEqual(visit["pending"], (200, card))
        scan.balance = 200
        self.r._bg_step(obs, 42, RECT)
        self.assertIsNone(visit["pending"])
        self.assertIn(card.name, visit["skip"])
        self.assertEqual(self.inputs.post_hover_click.call_count, 2)

    def test_nav_chest_timeout_falls_back_to_checkout(self):
        self.r.spend_vitality = True
        room = replace(EMPTY, npcs=(npc(6), npc(1)))
        with patch.object(h.time, "monotonic", return_value=100.) as clock:
            self.tick(room)
            self.assertEqual(self.r._nav_walk.target, npc(1))
            clock.return_value += h.REDEEM_SEARCH_S
            self.tick(replace(room, seq=8))
            self.assertFalse(self.r._redeem_pending)
            self.assertEqual(self.r._nav_walk.target, npc(6))

    def test_nav_missing_chest_waits_only_until_deadline(self):
        self.r.spend_vitality = True
        room = replace(EMPTY, npcs=(npc(6),), row_interact_ids=(76,), selected_interact_id=76)
        self.tick(room)
        self.inputs.post_key_tap.assert_not_called()
        self.r._redeem_search_since -= h.REDEEM_SEARCH_S
        self.tick(replace(room, seq=8))
        self.assertEqual(self.inputs.post_key_tap.call_args.args, (42, "f"))

    def test_nav_skips_unreachable_clerk_then_pauses_at_blocked_door_until_new_room(self):
        room = replace(EMPTY, npcs=(npc(2),), doors=(door(1),))
        with patch.object(h.time, "monotonic", return_value=100.) as clock:
            self.tick(room)
            self.assertEqual(self.r._nav_walk.target, npc(2))
            clock.return_value += h.NAV_SEARCH_S
            self.tick(replace(room, seq=8))
            self.assertTrue(self.r._shop_done)
            self.tick(replace(room, seq=9))
            self.assertEqual(self.r._nav_walk.target, door(1))
            clock.return_value += h.NAV_SEARCH_S
            self.tick(replace(room, seq=10, doors=(door(1, selected=True),)))
            self.tick(replace(room, seq=11))
            self.assertEqual(self.r.phase, "paused")
            self.assertIsNone(self.r._nav_walk)
            self.assertEqual(self.inputs.post_keys_hold.call_count, 2)
            self.tick(replace(room, seq=12, step=5))
            self.assertEqual(self.r.phase, "navigating")
            self.assertEqual(self.r._nav_walk.target, npc(2))

    def test_exit_retries_and_requires_two_consecutive_frames(self):
        obs = h.HilbertObservation("settlement", menu=True, confirm_pos=(.8, .8))
        self.assertIsNone(self.tick(None, obs))
        self.assertIsNone(self.tick(None, WORLD))
        self.assertIsNone(self.tick(None, replace(obs, confirm_pos=None)))
        self.assertIsNone(self.tick(None, WORLD))
        self.assertIsNone(self.tick(None, obs))
        self.assertIsNone(self.tick(None, WORLD))
        self.assertEqual(self.tick(None, h.HilbertObservation("entrance", menu=True)), "run-complete")
        self.assertEqual(self.inputs.post_hover_click.call_count, 2)

    def test_explicit_nav_reset_confirms_exit_immediately(self):
        obs = h.HilbertObservation("settlement", menu=True, confirm_pos=(.8, .8))
        self.assertIsNone(self.tick(EMPTY, obs))
        self.assertEqual(self.tick("none", obs), "run-complete")
        self.nav.assert_called_with(reset_after_ns=self.r._exit_clicked_ns)
        self.assertIsNotNone(self.r._exit_clicked_ns)
        self.inputs.post_hover_click.assert_called_once()

    def test_battle_misread_after_exit_does_not_restart_combat(self):
        obs = h.HilbertObservation("settlement", menu=True, confirm_pos=(.8, .8))
        self.assertIsNone(self.tick(EMPTY, obs))
        with patch.object(self.r, "_run_battle_slice") as fight:
            self.assertIsNone(self.tick(EMPTY, h.HilbertObservation("battle")))
            fight.assert_not_called()
        self.assertIsNone(self.tick(EMPTY, obs))

    def test_shop_scroll_waits_for_movement(self):
        card = h.ShopCard("Item", 100, 2, 1, False, .4, .7)
        scan = h.ShopScan(200, [card])
        obs = h.HilbertObservation("shop", menu=True, shop=scan)
        self.r._bg_step(obs, 42, RECT)
        self.r._bg_step(obs, 42, RECT)
        self.assertEqual(self.inputs.post_mouse_wheel.call_count, 2)
        visit = self.r._shop_visit
        self.assertEqual((visit["view"], visit["scrolls"]), (0, 0))
        scan.cards = [replace(card, ny=.3)]
        self.r._bg_step(obs, 42, RECT)
        self.assertEqual((visit["view"], visit["scrolls"]), (1, 1))

    def test_black_and_transmit_recovery(self):
        black = np.zeros_like(FRAME)
        for _ in range(14):
            self.r._bg_tick(42, RECT, black)
        self.assertNotEqual(self.r.phase, "paused")
        self.r._bg_tick(42, RECT, None)
        self.assertEqual(self.r.phase, "paused")
        self.r.vision.classify.assert_not_called()
        self.tick(replace(NAV, in_transmit=True))
        self.assertEqual(self.r.phase, "waiting")
        self.assertFalse(self.inputs.mock_calls)
        self.tick(replace(EMPTY, npcs=(npc(3),)))
        self.assertEqual(self.r._black_frames, 0)
        self.inputs.post_keys_hold.assert_called_once()
