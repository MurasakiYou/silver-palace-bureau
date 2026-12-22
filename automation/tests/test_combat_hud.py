from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from automation.tasks.combat import CombatHud, HUD_SCORE


def frame(width, image=None):
    screen = np.full((1440, width, 3), 32, np.uint8)
    if image is not None:
        h, w = image.shape
        screen[720:720 + h, width - 202:width - 202 + w] = image[:, :, None]
    return screen


class CombatHudTest(unittest.TestCase):
    def setUp(self):
        assets = tempfile.TemporaryDirectory()
        self.addCleanup(assets.cleanup)
        self.badge_path = Path(assets.name) / "hud_casual.png"
        self.badge = np.full((32, 32), 32, np.uint8)
        cv2.circle(self.badge, (16, 16), 13, 240, 2)
        cv2.circle(self.badge, (16, 16), 6, 240, 2)
        self.label = np.full((32, 64), 32, np.uint8)
        cv2.rectangle(self.label, (6, 6), (26, 26), 240, 2)
        cv2.line(self.label, (16, 2), (16, 30), 240, 2)
        cv2.line(self.label, (38, 16), (58, 16), 240, 2)
        cv2.line(self.label, (48, 6), (48, 26), 240, 2)
        self.write_template(self.badge_path, self.badge)

    def write_template(self, path, image):
        normalized = cv2.resize(image, None, fx=.75, fy=.75, interpolation=cv2.INTER_AREA)
        self.assertTrue(cv2.imwrite(str(path), normalized))

    def test_right_side_text_without_badge(self):
        for name in ("hud_lockon.png", "hud_lockon_zh.png", "hud_dodge_zh.png", "hud_parry_zh.png"):
            path = self.badge_path.with_name(name)
            self.write_template(path, self.label)
            hud = CombatHud(self.badge_path)
            for width in (2560, 5120):
                with self.subTest(name=name, width=width):
                    self.assertGreaterEqual(hud.frame_score(frame(width, self.label)), HUD_SCORE)
                    idle = frame(width)
                    self.assertLess(hud.frame_score(idle), HUD_SCORE)
                    h, w = self.label.shape
                    idle[720:720 + h, width // 2:width // 2 + w] = self.label[:, :, None]
                    self.assertLess(hud.frame_score(idle), HUD_SCORE)
            path.unlink()

    def test_badge_only_without_optional_text(self):
        hud = CombatHud(self.badge_path)
        for width in (2560, 5120):
            with self.subTest(width=width):
                self.assertLess(hud.frame_score(frame(width, self.label)), HUD_SCORE)
                self.assertGreaterEqual(hud.frame_score(frame(width, self.badge)), HUD_SCORE)
