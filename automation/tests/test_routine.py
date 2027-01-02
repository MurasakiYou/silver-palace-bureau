import os
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from automation.tasks import routine as r


class RoutineTests(unittest.TestCase):
    def test_offline_actions(self):
        with patch.dict(os.environ, {"SP_REWARDS": ""}):
            for mode in r.MODES:
                with self.subTest(mode=mode):
                    r.self_test(mode)

    def test_pause_preempts_actions(self):
        frame = np.full((900, 1600, 3), 20, np.uint8)
        boxes = [r.Box("Continue", 1, 50, 730, 220, 760),
                 r.Box("Exit Battle", 1, 50, 800, 220, 830)]
        self.assertFalse(r.battle_paused(boxes[:1] + [r.Box("Exit Battle", 1, 900, 800, 1100, 830)]))
        with (tempfile.TemporaryDirectory() as folder, patch.object(r, "window") as window,
              patch.object(r, "game_window"), patch.object(r, "Reader") as reader,
              patch.object(r, "CombatHud") as hud, patch.object(r, "inputs") as inputs,
              patch.object(r, "capture_screen_bgr", return_value=frame)):
            window.client_rect.return_value = (0, 0, 1600, 900)
            reader.return_value.read.return_value = boxes
            hud.return_value.frame_score.return_value = 0
            args = SimpleNamespace(live_dir=Path(folder), quantity=1, target="1>20")
            for mode in r.MODES:
                with self.subTest(mode=mode):
                    self.assertEqual(r.visit(args, mode, threading.Event()), r.BATTLE_NOTICE)
            inputs.click.assert_not_called()
            inputs.tap.assert_not_called()

    def test_stopped_before_focus(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(r, "game_window") as find:
            args = SimpleNamespace(live_dir=Path(folder))
            (args.live_dir / "stop").touch()
            with self.assertRaises(r.Stop):
                r.run(args, "property")
            find.assert_not_called()

    def test_purchase_price_quantity_and_limit(self):
        def box(text, x, y):
            return r.Box(text, 1, x-5, y-5, x+5, y+5)

        target = "Old Chains"
        boxes = [box(target, 800, 295), box("Materials", 1146, 300), box("40", 1142, 493),
                 box("Exchange amount: 1", 790, 494), box("Limited:15/30", 800, 580),
                 box("Cancel", 658, 637), box("Confirm", 944, 637)]
        frame = np.full((900, 1600, 3), 20, np.uint8)
        self.assertIsNone(r.next_button("curio", frame, boxes, target, 2, 1))
        frame[534:536, 1068:1082] = frame[528:542, 1074:1076] = 255
        self.assertEqual(r.next_button("curio", frame, boxes, target, 2, 1).text, "+")
        self.assertIsNone(r.next_button("curio", frame, boxes, target, 2, 2))
        coin = r.Box("o", .65, 1120, 488, 1130, 498)
        self.assertTrue(r.control("curio", boxes+[coin], target, 1))
        coin.score = .91
        self.assertFalse(r.control("curio", boxes+[coin], target, 1))
        boxes[3].text = "Exchange amount: 2"
        self.assertIsNone(r.control("curio", boxes, target, 2))
        boxes[2].text = "80"
        self.assertEqual(r.control("curio", boxes, target, 2).text, "Confirm")
        boxes[4].text = "Limited:1/30"
        self.assertIsNone(r.control("curio", boxes, target, 2))

    def test_visible_offer_requires_the_right_shop_and_price(self):
        boxes = [r.Box(name, 1, x-2, y-2, x+2, y+2) for name, x, y in (
            ("Argent Port", 126, 43), ("Curio Exchange", 153, 65), ("Materials", 138, 126),
            ("Old Chains", 952, 305), ("40", 954, 245))]
        self.assertIs(r.offer_tile(boxes, "Old Chains"), boxes[3])
        self.assertIsNone(r.offer_tile(boxes[1:], "Old Chains"))
        self.assertIsNone(r.offer_tile(boxes + [boxes[3]], "Old Chains"))
        boxes[-1].text = "400"
        self.assertIsNone(r.offer_tile(boxes, "Old Chains"))

    def test_controller_result_and_indoor_hints(self):
        def screen(rows):
            return r.rewards.Screen(np.zeros((90, 160, 3), np.uint8),
                                    [r.Box(t, 1, x, y, x+8, y+8) for t, x, y in rows], False)
        self.assertEqual(screen([("Obtained", 800, 120), ("B Back", 1100, 810)]).kind, "obtained")
        self.assertNotEqual(screen([("B Back", 1100, 810)]).kind, "obtained")
        self.assertEqual(screen([("Grab 0", 1470, 665), ("Inspect o", 1470, 710), ("Dash", 1470, 800)]).kind, "world")

    def test_method_stat_and_two_line_badge(self):
        rows = [("Character Methods", 125, 40), ("Burst", 1200, 120), ("Material Cost", 1230, 620),
                ("Level Up", 1300, 825), ("Charge Efficiency", 1200, 260), ("Charge Attack", 1200, 310),
                ("Mastered", 1510, 135)]
        boxes = [r.Box(t, 1, x, y, x+8, y+8) for t, x, y in rows]
        self.assertFalse(r.control("training", boxes, "Burst", 1))
        boxes.append(r.Box("Not", 1, 1510, 103, 1518, 111))
        self.assertTrue(r.control("training", boxes, "Burst", 1))
        boxes.append(r.Box("Charge", 1, 100, 300, 160, 330))
        self.assertFalse(r.control("training", boxes, "Burst", 1))

    def test_training_panels(self):
        def box(name, x, y):
            return r.Box(name, 1, x-2, y-2, x+2, y+2)

        for title, target, marker, button in (
                ("Amplify Motive", box("40>50", 1220, 124), box("Clear All", 1492, 625), "Amplify"),
                ("Character Identity", box("50/60", 1530, 190), box("50/50", 1166, 190), "Potential Break"),
                ("Character Methods", box("Skill Name", 1356, 124), box("Material Cost", 1284, 632), "Level Up")):
            panel = [box(title, 150, 50), target, marker, box(button, 1348, 825)]
            self.assertEqual(r.control("training", panel, target.text, 1).text, button)
            self.assertIsNone(r.control("training", panel, "Other", 1))
            self.assertIsNone(r.control("training", panel + [box("Cover Shortfall", 100, 100)], target.text, 1))

    def test_craft_stable_frames_and_client_scaling(self):
        frame = np.full((900, 1600, 3), 20, np.uint8)
        frame[739:741, 1249:1263] = frame[733:747, 1255:1257] = 255

        def craft(count):
            return [r.Box(name, 1, x-2, y-2, x+2, y+2) for name, x, y in (
                ("Craft Materials", 150, 55), ("Item", 999, 148),
                (f"Crafting Quantity: {count}", 999, 712), ("Craft", 1000, 824))]

        with tempfile.TemporaryDirectory() as folder, patch.object(r, "game_window", return_value=1), \
                patch.object(r.window, "focus"), patch.object(r.window, "is_valid", return_value=True), \
                patch.object(r.window, "is_foreground", return_value=True), patch.object(r, "Reader") as reader, \
                patch.object(r, "capture_screen_bgr", return_value=frame), patch.object(r.time, "sleep"), \
                patch.object(r.window, "client_rect") as rect, patch.object(r.inputs, "click") as click:
            args = SimpleNamespace(live_dir=Path(folder), target="Item", quantity=2)
            for width in (1280, 1920, 2560, 3840):
                rect.return_value = (10, 20, width, width*9//16)
                reader.return_value.read.side_effect = [craft(n) for n in (1, 1, 1, 2, 2)]
                click.reset_mock()
                self.assertEqual(r.visit(args, "craft", threading.Event()), "Action sent")
                self.assertEqual([call.args for call in click.call_args_list], [
                    (round(10 + x*width/1600), round(20 + y*width/1600))
                    for x, y in ((1256, 740), (1000, 824))])

    def test_background_craft_rereads_after_fade_and_mouse_contention(self):
        frame = np.full((90, 160, 3), 50, np.uint8)
        labels = [r.Box(text, 1, x-2, y-2, x+2, y+2) for text, x, y in (
            ("Craft Materials", 150, 55), ("Item", 999, 148),
            ("Crafting Quantity: 1", 999, 712), ("Craft", 1000, 824))]
        with (tempfile.TemporaryDirectory() as folder, patch.object(r, "window") as window,
              patch.object(r, "game_window", return_value=1), patch.object(r, "Reader") as reader,
              patch.object(r, "WindowRoiCapture") as cap, patch.object(r.time, "sleep"),
              patch.object(r.inputs, "post_hover_click", side_effect=[False, True]) as click):
            window.client_rect.return_value = (10, 20, 1600, 900)
            window.is_foreground.return_value = False
            reader.return_value.read.return_value = labels
            cap.return_value.capture_roi_bgr.side_effect = [np.zeros_like(frame)] + [frame]*6
            args = SimpleNamespace(live_dir=Path(folder), quantity=1, target="Item")
            self.assertEqual(r.visit(args, "craft", threading.Event()), "Action sent")
            window.focus.assert_not_called()
            self.assertEqual(click.call_count, 2)
            self.assertEqual(reader.return_value.read.call_count, 4)
            cap.return_value.close.assert_called_once()
