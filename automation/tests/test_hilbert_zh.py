"""Offline hotel OCR regressions. All coordinates refer to the game client."""

import unittest

from automation.tasks import hilbert_zh as zh


class HotelLabels(unittest.TestCase):
    def test_actions_are_exact(self):
        self.assertEqual(zh.canonical("Ｆ 购 买"), "purchase")
        self.assertEqual(zh.canonical("  Start   Battle "), "start battle")
        self.assertEqual(zh.canonical("恢复生命值"), "restore hp")
        self.assertEqual(zh.canonical("恢复精力"), "replenish vitality")
        for text in ("购买后立即生效", "领取奖励时", "是否确认购买", "未开启战斗"):
            self.assertNotIn(zh.canonical(text), zh.ACTIONS.values())

    def test_labels_and_objectives_are_distinct(self):
        self.assertEqual(zh.door("战斗·无尽"), "battle")
        self.assertEqual(zh.door("精英战斗"), "elite")
        self.assertEqual(zh.door("首领战斗"), "boss")
        self.assertIsNone(zh.door("与目标交互后开启战斗"))
        self.assertEqual(zh.canonical("催化剂重塑"), "reshape catalyst")
        self.assertEqual(zh.canonical("补给商店"), "supplies shop")
        self.assertEqual(zh.door("补给商店"), "shop")
        objective = zh.objective("进度 １０／１２ 选择一扇 门进入下一房间")
        self.assertIn("progress 10/12", objective)
        self.assertIn("next room", objective)
        self.assertNotIn("finish this run", objective)


if __name__ == "__main__":
    unittest.main()
