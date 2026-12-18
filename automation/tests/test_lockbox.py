"""Lockbox locator replay. Needs assets/lockbox.npz; the rotation tests also need the city map mosaic it was built
from (SP_FRAMES/lockbox/city.png, not shipped).  python -m unittest automation.tests.test_lockbox"""

import os
from pathlib import Path
import unittest
from automation.tasks.lockbox import INDEX, Locator, objective, cv, np

CITY = Path(os.environ.get("SP_FRAMES", "work")) / "lockbox" / "city.png"


@unittest.skipUnless(INDEX.is_file(), "no assets/lockbox.npz")

class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cv.setNumThreads(2)
        cls.loc = Locator()
        cls.city = cv.imread(str(CITY), 0)

    def sample(self, pos, angle, scale):
        matrix = cv.getRotationMatrix2D(tuple(pos), angle, scale / 1.026)
        matrix[:, 2] += 100 * scale - pos
        size = round(200 * scale)
        image = cv.warpAffine(self.city, matrix, (size, size))
        cv.circle(image, (size // 2, size // 2), round(17 * scale), 230, -1)
        cv.circle(
            image, (round(130 * scale), round(75 * scale)), round(11 * scale), 175, -1
        )
        return self.loc.locate(
            cv.resize(image, (200, 200), interpolation=cv.INTER_AREA)
        )

    @unittest.skipUnless(CITY.is_file(), "no city map")
    def test_rotation(self):
        for idx, pos in enumerate(self.loc.positions):
            for angle, scale in [(0, 1), (71, 1.5), (203, 0.75)]:
                with self.subTest(idx=idx, angle=angle):
                    hit = self.sample(pos + [9, -5], angle, scale)
                    self.assertEqual(hit, (self.loc.ids[idx], self.loc.codes[idx]))

    @unittest.skipUnless(CITY.is_file(), "no city map")
    def test_uncertain(self):
        a, b = [
            self.loc.positions[list(self.loc.ids).index(i)]
            for i in (11144503, 11144504)
        ]
        self.assertIsNone(self.sample((a + b) / 2, 24, 1))
        self.assertIsNone(self.loc.locate(np.zeros((200, 200), np.uint8)))
        self.assertIsNone(self.sample(np.array([4189.0, 967.0]), 90, 1))

    def test_trigger(self):
        self.assertTrue(objective("Challenger’s Lockbox"))
        self.assertTrue(
            objective("Collect nearby clues to uncover the safe's passcode.")
        )
        self.assertFalse(objective("Collect nearby clues"))
        self.assertFalse(objective("Raise Reputation"))
        self.assertTrue(objective("觅闻锁箱"))
        self.assertTrue(objective("收集周围的线索，解开保险箱的密码"))
        self.assertFalse(objective("收集周围的线索"))
        self.assertEqual(self.loc.codes[list(self.loc.ids).index(11214502)], "0004")
