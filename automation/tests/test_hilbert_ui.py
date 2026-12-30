"""Exercise the 1440p screen classifier with synthetic frames and OCR boxes."""

import unittest
from unittest.mock import Mock

import numpy as np

from automation.tasks import hilbert_zh as zh
from automation.tasks.hilbert_vision import HilbertVision, OcrBox, is_inworld_hud


def box(text, x=0.60, y=0.50, score=0.98):
    return OcrBox(text, score, x, y, x - 0.02, y - 0.01, x + 0.02, y + 0.01)


class HotelScreens(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((1440, 2560, 3), dtype=np.uint8)
        self.vision = HilbertVision(use_ocr=False)

    def test_voucher_symbol_does_not_switch_english_to_chinese(self):
        result = Mock(boxes=[[(10, 10), (80, 30)]], txts=["十"], scores=[.58])
        self.vision._get_ocr = Mock(return_value=Mock(return_value=result))
        self.vision.ocr_region(self.frame, .843, .019, .927, .094)
        self.assertFalse(self.vision._seen_chinese)
        result.txts = ["补给商店"]
        self.vision.ocr_region(self.frame, 0, 0, 1, 1)
        self.assertTrue(self.vision._seen_chinese)

    def test_english_shop_and_first_door_use_both_tiles(self):
        read = self.vision.ocr_region = Mock(return_value=[])
        self.vision.shop_scan(self.frame)
        self.assertEqual([(c.args[1:], c.kwargs["max_w"]) for c in read.call_args_list[:2]],
                         [((0, .08, .37, .98), 736), ((.33, .08, .72, .98), 736)])
        read.reset_mock()
        read.side_effect = [[], [box("Supplies Shop", .65, .3)]]
        hits, _ = self.vision.find_door_labels(self.frame)
        self.assertTrue(hits)
        self.assertEqual([c.kwargs["max_w"] for c in read.call_args_list], [736, 736])

    def menu(self, *boxes):
        self.vision.ocr_region = Mock(side_effect=[list(boxes), []])
        return self.vision._classify_menu(self.frame)

    def world(self, objective, *rows, **options):
        self.vision._seen_chinese = True
        self.vision.ocr_region = Mock(side_effect=[[], [box(objective, 0.1, 0.25)], list(rows)])
        self.vision.final_beacon = Mock(return_value=None)
        self.vision.find_hourglass_beacon = Mock(return_value=None)
        return self.vision._classify_world(self.frame, True, **options)

    def test_split_prompt_never_combines_different_rows(self):
        left, right = box("开启", 0.56), box("战斗", 0.61, score=0.89)
        (merged,) = zh.merge_rows([right, left])
        self.assertEqual((merged.text, merged.score, merged.x0, merged.x1), ("开启战斗", 0.89, left.x0, right.x1))
        self.assertEqual(len(zh.merge_rows([left, box("战斗", 0.61, 0.55)])), 2)
        self.assertTrue(is_inworld_hud([box("与目标交互后开启战斗", 0.1, 0.25)]))
        self.assertFalse(is_inworld_hud([box("与目标交互后开启战斗", 0.6, 0.25)]))

    def test_vitality_top_up_takes_precedence_over_claim_buttons(self):
        obs = self.menu(box("住宿激励"), box("双倍领取", y=0.8), box("精力"), box("补充"), box("确认"))
        self.assertEqual(obs.state, "stamina_topup")
        self.assertIsNone(obs.click_pos)

    def test_claim_multiplier_requires_unique_visible_label(self):
        obs = self.menu(box("住宿激励"), box("单倍领取", 0.8, 0.8), box("双倍领取", 0.3, 0.8))
        self.assertEqual(obs.state, "redeem_popup")
        self.assertEqual(obs.claim_1x_pos, (0.8, 0.8))
        self.assertEqual(obs.claim_2x_pos, (0.3, 0.8))
        for extra in ([box("双倍领取", y=0.8, score=0.5)], [box("双倍领取", y=0.8)] * 2):
            obs = self.menu(box("住宿激励"), box("确认", y=0.8), *extra)
            self.assertTrue(obs.wait_for_read)
            self.assertIsNone(obs.claim_2x_pos)

    def test_mid_run_chest_does_not_trigger_final_rewards(self):
        doors = self.vision.find_door_labels = Mock(return_value=([], []))
        obs = self.world("进度 6/12 消耗精力换取奖励", box("领取奖励"), redeem=True)
        doors.assert_called_once()
        self.assertFalse(obs.final_room)
        self.assertNotEqual(obs.state, "start_prompt")
        obs = self.world("进度 12/12 交互后结算本局", box("住宿激励"), box("退房离店", y=0.56), redeem=True)
        self.assertTrue(obs.final_room)
        self.assertEqual(obs.interact_label, "incentives")
        obs = self.world("进度 12/12 交互后结算本局", box("住宿激励"), box("退房离店", y=0.56))
        self.assertEqual(obs.interact_label, "check out")

    def test_purchase_requires_both_highlight_edges(self):
        self.vision.ocr_region = Mock(return_value=[box("购买")])
        band = self.vision._part(self.frame, (0.519, 0.462, 0.622, 0.538))
        self.assertFalse(self.vision.highlighted_purchase(self.frame))
        band[:5] = (40, 155, 190)
        self.assertFalse(self.vision.highlighted_purchase(self.frame))
        band[-5:] = (40, 155, 190)
        self.assertTrue(self.vision.highlighted_purchase(self.frame))
        self.vision.ocr_region = Mock(return_value=[box("恢复生命值")])
        self.assertFalse(self.vision.highlighted_purchase(self.frame))

    def test_room_progress_is_not_a_kill_count(self):
        for text, count in (("击败所有敌人 ３／８", (3, 8)), ("进度 3/8", None), ("击败所有敌人 9/8", None)):
            self.vision._lines = Mock(return_value=[box(text)])
            self.assertEqual(self.vision.battle_count(self.frame), count)


if __name__ == "__main__":
    unittest.main()
