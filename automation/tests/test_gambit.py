"""Offline Scarlet Gambit tests. No game window or live input required."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Box
from unittest.mock import Mock, call, patch

from automation.tasks import gambit as g


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.live = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(g, "LIVE", self.live))
        self.enterContext(patch.object(sys, "argv", ["gambit"]))
        self.enterContext(patch.object(g.logging, "basicConfig"))
        self.window = self.enterContext(patch.object(g, "window"))
        self.window.find_game_window.return_value = 7
        self.window.client_rect.return_value = (0, 0, 1600, 900)
        self.window.is_foreground.return_value = False
        self.bot = self.enterContext(patch.object(g, "Bot"))
        self.events = Mock()
        self.events.attach_mock(self.window.focus, "focus")
        self.events.attach_mock(self.bot, "load")

    def test_focus_before_loading_and_retry_once(self):
        for first, foreground, second in [(True, False, False), (False, True, False), (False, False, True)]:
            with self.subTest(first=first, foreground=foreground):
                self.events.reset_mock()
                self.window.focus.side_effect = [first, second]
                self.window.is_foreground.return_value = foreground
                with self.assertNoLogs(g.log, "WARNING"):
                    g.main()
                order = [c[0] for c in self.events.mock_calls]
                expected = ["focus", "load"]
                if not first and not foreground:
                    expected.append("focus")
                self.assertEqual(order, expected + ["load().run"])
                self.assertEqual(self.bot.return_value.hwnd, 7)

    def test_failed_retry_warns(self):
        self.window.focus.return_value = False
        with self.assertLogs(g.log, "WARNING") as messages:
            g.main()
        self.assertEqual(self.window.focus.call_args_list, [call(7), call(7)])
        self.assertIn("could not bring the game to the front", messages.output[0])
        self.bot.return_value.run.assert_called_once()

    def test_startup_refusals(self):
        for hwnd, h, reason in [(None, 900, "game window not found"), (7, 1000, "16:9"), (7, 0, "16:9")]:
            with self.subTest(hwnd=hwnd, height=h):
                self.window.find_game_window.return_value = hwnd
                self.window.client_rect.return_value = (0, 0, 1600, h)
                with self.assertLogs(g.log, "INFO") as messages:
                    g.main()
                self.assertIn("exit:", messages.output[-1])
                status = json.loads((self.live / "status.json").read_text())
                self.assertEqual(status["phase"], "off")
                self.assertIn(reason, status["detail"].lower())
                self.bot.assert_not_called()
                self.window.focus.assert_not_called()

    def test_stop_message_case(self):
        for message in ("Could not read the deck or difficulty. Reopen the card table and start again",
                        "Travel unavailable. Open the card table and start again",
                        "Travel: arrived, but the Scarlet Gambit prompt did not show"):
            self.bot.side_effect = g.Stop(message[0].lower() + message[1:])
            g.main()
            status = json.loads((self.live / "status.json").read_text())
            self.assertEqual(status["detail"], message)

    def test_load_exception_writes_status(self):
        self.bot.side_effect = RuntimeError("OCR unavailable")
        with self.assertLogs(g.log, "ERROR"):
            g.main()
        self.assertEqual(json.loads((self.live / "status.json").read_text())["phase"], "off")


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.rules = self.enterContext(patch.object(g, "Rules"))
        with patch.object(g, "Reader"):
            self.bot = g.Bot(Box())
        b = self.bot
        b.frame = None
        b.grab, b.click, b.snap, b.new_rules = Mock(), Mock(), Mock(), Mock()
        self.tap = self.enterContext(patch.object(g.inputs, "tap"))
        self.enterContext(patch.object(g.time, "sleep"))

    def show(self, *words):
        self.bot.reader.read.return_value = [Box(text=t, x=900, y=500) for t in words]

    def test_pause_does_not_refocus(self):
        b = self.bot
        b.hwnd, b.status, b.stopped = 7, Mock(), Mock()
        with patch.object(g, "window") as w:
            w.is_foreground.side_effect = [False, True]
            b.check()
            w.focus.assert_not_called()
            self.assertEqual(b.status.call_args.args[0], "paused")

    def test_screens(self):
        cases = {
            "shop": ["桌边服务 下一回合"],
            "topup": ["行程补充", "精力补充", "补充方式", "行程计划表", "兑换次数：", "精力已满",
                      "今日还可补充", "补充次数已达上限"],
            "levels": ["关卡选择"], "decks": ["已通关 挑战"],
            "finished": ["重新挑战 退出", "再次挑战 离开"],
            "claim": ["领取奖励 精力 空闲行程", "耗费空闲行程"],
            "result": ["最高传闻价值"], "gateway": ["结算 红藤尽头"],
            "press": ["点击空白处", "点击任意位置", "空白区域关闭", "[秘密线索]获得", "获得秘密线索", "胜利奖励"],
            "seal": ["出牌（3） 取消", "对手得分 取消"], "table": ["出牌（4）", "出牌 (3)", "Play(2)"],
            "busy": ["对方：", "对手得分", "弃牌（1）", "弃牌 (2)"],
            "confirm": ["确认", "确定"], "unknown": ["确认 取消", "精力 空闲行程", "桌边服务"],
        }
        for expected, examples in cases.items():
            for text in examples:
                with self.subTest(text=text):
                    self.show(text)
                    self.assertEqual(self.bot.look(), expected)
        self.show("确认", *(["其他"] * 11))
        self.assertEqual(self.bot.look(), "unknown")

    def test_dim_table_and_seal_overlay(self):
        for label in ("重置", "重置 弃牌(3)"):
            self.show("回合11/14", "火漆印章0/2", label)
            self.bot.reader.line.return_value = ("出牌（3）", 1)
            self.assertEqual(self.bot.look(), "table")
            self.bot.reader.line.return_value = ("", 0)
            self.assertEqual(self.bot.look(), "busy")
        self.show("回合11/14", "火漆印章0/2", "重置", "取消")
        self.assertEqual(self.bot.look(), "seal")

    def test_locked_deck_scan(self):
        b = self.bot
        b.args.decks, b.check, b.status = None, Mock(), Mock()
        b.reader.read.return_value = [Box(text="红藤秘弈", x=130, y=54),
                                      Box(text="知名度8级且通关红蔷薇难度V", x=1397, y=791)]
        b.reader.line.return_value = ("06", 1)
        b.step()
        self.tap.assert_called_once_with("e")
        b.decks.update({i: (3, 3) for i in range(1, 6)})
        with self.assertRaisesRegex(g.Stop, "Every unlocked level is cleared"):
            b.step()
        b.click.assert_not_called()

    def test_repeated_deck_click_is_bounded(self):
        b = self.bot
        b.args.decks, b.status = None, Mock()
        self.show("已通关 挑战")
        b.reader.line.side_effect = [("06", 1), ("1/3", 1)] * 11
        with self.assertLogs(g.log, "WARNING"), self.assertRaisesRegex(g.Stop, "Could not read"):
            for _ in range(11):
                b.step()
        self.assertEqual(b.click.call_count, 10)

    def test_race_and_interrupted_travel(self):
        self.show("漂移", "圈数 00/02", "19.4m/s")
        with self.assertRaisesRegex(g.Stop, "Finish the race"):
            self.bot.step()
        self.bot.travelled = True
        self.bot.reader.read.return_value = [Box(text="城中动向", x=108, y=55)]
        with self.assertRaisesRegex(g.Stop, "Travel unavailable"):
            self.bot.step()
        self.tap.assert_not_called()

    def test_selection_rechecks_last_click_and_rejects_replaced_cards(self):
        b = self.bot
        b.rest = Mock()
        b.hand = [(2, 1, 1132, 740, 1)]
        b.reader.hand.side_effect = [[(3, 1, 1132, 689, 1)]] + [b.hand] * 7 + [[(2, 1, 1127, 689, 1)]]
        self.assertTrue(b.select([1]))
        self.assertEqual(b.click.call_count, 7)
        self.assertEqual({c.args[1] for c in b.click.call_args_list}, {740, 756})
        b.snap.assert_not_called()

    def test_unverified_seal_skips_and_duplicate_count_is_repaired(self):
        b = self.bot
        self.show("出牌(4)")
        b.rules.info = Box(tarots={1: 1, 2: 1})
        b.rules.names, b.rules.names_zh = {(3, 1): "empowerment"}, {(3, 1): "赋权"}
        b.reader.line.return_value = ("1/2", 1)
        self.assertFalse(b.use_seal(2, [1]))
        self.assertTrue(b.skip_seals)
        b.rules.do.assert_called_once_with("setInventory", None, [1])
        self.assertEqual(b.click.call_args_list[0], call(1340, 225, 0.6))
        b.reader.read.side_effect = [[], [], [Box(text="赋 权")]]
        self.assertEqual(b.open_card(3, 1), "empowerment")

    def test_purchase_matches_disappearing_item(self):
        seal, lager = {"item": [3, 1, 1, 3]}, {"item": [2, 7, 1, 3]}
        before = [lager, seal, lager, None]
        self.assertIs(g.Bot.purchase(before, [seal, lager], seal, 3), lager)
        self.assertIs(g.Bot.purchase(before, [lager, lager], seal, 3), seal)
        self.assertIsNone(g.Bot.purchase(before, before, seal, 3))

    def test_purchase_waits_for_shop_to_settle(self):
        b = self.bot
        b.look, b.money, b.rest, b.status = Mock(return_value="shop"), Mock(side_effect=[12, 9, 9, 9]), Mock(), Mock()
        seal = dict(item=[3, 1, 1, 3], at=(734, 398), name="Empowerment", fate=False)
        lager = dict(item=[2, 7, 1, 3], at=(1183, 398), name="Lager", fate=False)
        b.shop_items = Mock(side_effect=[[seal, lager], [seal, lager], [seal]])
        b.reader.line.return_value = ("4", 1)
        b.rules.ask.return_value = Box(kind="buy", index=1, sell=None, gain=.12)
        b.visit_shop()
        b.rules.do.assert_called_once_with("buy", lager["item"], False)
        b.click.assert_called_once()

    def test_unique_price_identifies_missing_edition(self):
        b = self.bot
        b.rules.names = {(1, 58): "refreshing approach"}
        b.rules.find.return_value = (1, 58, [8, 10, 11, 13, 13])
        b.reader.line.side_effect = [("好事之徒", 1), ("11", 1)] * 4
        self.show("说明")
        self.assertEqual(b.shop_items()[0]["item"], [1, 58, 3, 11])

    def test_repeat_rewards_always_skipped(self):
        for prompt in ("Claim Rewards", "耗费空闲行程"):
            with self.subTest(prompt=prompt):
                self.show(prompt)
                self.bot.click.reset_mock()
                self.bot.step()
                self.bot.click.assert_called_once_with(588, 825, 2.5)

    def test_topup_and_confirm_actions(self):
        self.show("行程补充", "取消", "确定")
        self.bot.step()
        self.bot.click.assert_called_once_with(900, 500, 1.5)
        self.show("确认")
        self.bot.step()
        self.bot.click.assert_called_with(900, 500, 0.8)

    def test_table_prompt_position(self):
        self.bot.reader.read.return_value = [Box(text="红藤秘弈", x=786, y=262)]
        self.assertFalse(self.bot.sit_down())
        self.tap.assert_not_called()
        self.show("Ｆ 红藤秘弈")
        self.bot.check = Mock()
        self.assertTrue(self.bot.sit_down())
        self.tap.assert_called_once_with("f")

    def test_combat_capture_stops_before_travel(self):
        self.show("鹰身女妖", "击败所有敌人：0/1", "简化模式", "锁定", "化解", "闪避 Shift")
        with self.assertRaisesRegex(g.Stop, "Finish combat"):
            self.bot.step()
        self.bot.snap.assert_called_once_with("combat")
        self.tap.assert_not_called()
        self.bot.click.assert_not_called()

    def test_combat_during_travel(self):
        self.show("击败所有敌人：0/1", "闪避 Shift")
        with self.assertRaisesRegex(g.Stop, "Finish combat"):
            self.bot.click_text("城中动向", 2)
        self.bot.click.assert_not_called()

    def test_first_frame_prompt(self):
        self.show("Ｆ 红藤秘弈")
        self.bot.check = Mock()
        self.bot.step()
        self.tap.assert_called_once_with("f")
        self.bot.reader.read.assert_called_once()
        self.rules.assert_not_called()

    def test_first_frame_travel(self):
        b = self.bot
        b.check = Mock()
        self.show("Sprint")
        with tempfile.TemporaryDirectory() as folder, patch.object(g, "LIVE", Path(folder)), \
                patch.object(g.time, "sleep") as sleep:
            with self.assertRaisesRegex(g.Stop, "Travel unavailable"):
                b.step()
            self.assertEqual(b.odd, 1)
            self.tap.assert_called_once_with("esc")
            self.assertEqual(sleep.call_args_list, [call(.3)] + [call(.15)] * 24)
            self.rules.assert_not_called()

    def test_sign_approach(self):
        sign = [Box(text="红藤秘弈", x=786, y=262), Box(text="冲刺 Shift", x=1509, y=794)]
        b = self.bot
        b.check, b.travel = Mock(), Mock()
        b.reader.read.side_effect = [sign, sign, [Box(text="Ｆ 红藤秘弈", x=900, y=500)]]
        b.step()
        self.assertEqual(self.tap.call_args_list, [call("w", .45)] * 2 + [call("f")])
        b.travel.assert_not_called()
        self.tap.reset_mock()
        b.travelled = False
        b.reader.read.side_effect = [sign] * 4
        b.step()
        self.assertEqual(self.tap.call_args_list, [call("w", .45)] * 3)
        b.travel.assert_called_once()
        self.tap.reset_mock()
        b.reader.read.side_effect = [sign, [Box(text="Defeat all enemies Dodge")]]
        with self.assertRaisesRegex(g.Stop, "Finish combat"):
            b.step()
        self.tap.assert_called_once_with("w", .45)

    def test_unreadable_menus_stop_with_snapshot(self):
        b = self.bot
        b.deck, b.decks = 1, {1: (0, 8)}
        for screen, lines in [("已通关 挑战", ["", ""]), ("关卡选择", ["难度Ⅰ", ""]), ("关卡选择", ["难度"])]:
            with self.subTest(screen=screen, lines=lines):
                b.menu_retries = 0
                b.snap.reset_mock()
                self.show(screen)
                b.reader.line.side_effect = [(v, 1) for v in lines] * 10
                with self.assertLogs(g.log, "WARNING"), self.assertRaisesRegex(g.Stop, "Could not read"):
                    for _ in range(10):
                        b.step()
                b.snap.assert_called_once_with("decks" if len(lines) == 2 and not lines[0] else "levels")

    def test_already_open_city_menu_is_not_closed(self):
        b = self.bot
        b.check, b.status, b.click_text = Mock(), Mock(), Mock(return_value=False)
        self.show("城中动向")
        with self.assertRaisesRegex(g.Stop, "Travel unavailable"):
            b.step()
        self.tap.assert_not_called()
        b.snap.assert_called_once_with("travel")

    def test_chinese_travel_menu(self):
        b = self.bot
        b.check, b.status = Mock(), Mock()
        b.sit_down = Mock(return_value=True)
        screens = [[Box(text=t, x=900, y=500)] for t in
                                     ("城中动向", "内幕交换", "红藤秘弈", "快速移动")]
        b.reader.read.side_effect = screens + [[Box(text="地图")] * 5]
        with patch.object(g.inputs, "move_rel"):
            b.travel()
        self.assertEqual(b.click.call_count, 4)

    def test_travel_capture(self):
        path = g.FRAMES / "gambit-check/211111_travel.png"
        if not path.exists():
            self.skipTest("optional SP_FRAMES travel capture absent")
        self.bot.reader = g.Reader()
        self.bot.grab.return_value = g.cv2.imread(str(path))
        self.assertFalse(self.bot.sit_down())
        self.tap.assert_not_called()

    def test_count_and_counter(self):
        b = self.bot
        b.text = "桌边服务"
        b.reader.line.return_value = ("3/5", 1)
        self.assertEqual(b.count("informants"), 3)
        b.reader.line.assert_called_once_with(None, 218, 184, 324, 204)
        for text in ["出牌（4）", "出牌(4)"]:
            b.reader.line.return_value = (text, 1)
            self.assertEqual(b.counter("play"), 4)

    def test_difficulty_labels(self):
        for i, (en, zh) in enumerate(zip("I II III IV V VI VII VIII".split(), "ⅠⅡⅢⅣⅤⅥⅦⅧ"), 1):
            for label in ("Difficulty " + en, "难度" + zh, "难度" + en):
                self.assertEqual(g.difficulty(label), i, label)
        for label in ("难度VⅧI", "难度VII?", "Difficulty VIIII"):
            self.assertIsNone(g.difficulty(label))

    def test_duplicate_roman_strokes_require_detector_confirmation(self):
        b = self.bot
        b.deck, b.decks = 1, {1: (7, 8)}
        for detected in ("难度VII", "难度VIII"):
            b.click.reset_mock()
            b.reader.line.side_effect = [("难度VⅧI", 0.9147), ("开始竞秘", 1)]
            self.show(detected)
            b.pick_level()
            b.reader.read.assert_called_with(b.frame, 1212, 121, 1345, 141)
            if detected == "难度VII":
                b.click.assert_called_once_with(132, 794, 1.0)
                b.new_rules.assert_not_called()
            else:
                b.click.assert_called_once_with(1388, 825, 3.0)
                b.new_rules.assert_called_once_with(108)

    def test_chinese_level_eight_capture(self):
        path = g.FRAMES / "gambit-check/233844_levels.png"
        if not path.is_file():
            self.skipTest("Optional Simplified Chinese level selection capture unavailable")
        b = self.bot
        b.deck, b.decks = 1, {1: (7, 8)}
        b.frame = g.cv2.imread(str(path))
        b.reader = g.Reader()
        b.pick_level()
        b.rules.do.assert_called_once_with("new", 108)
        b.click.assert_called_once_with(1388, 825, 3.0)

    def test_pick_level(self):
        b = self.bot
        b.deck = 1
        for i, numeral in enumerate("ⅠⅡⅢⅣⅤⅥⅦⅧ", 1):
            b.decks = {1: (i - 1, 8)}
            b.reader.line.side_effect = [("难度" + numeral, 1), ("开始竞秘", 1)]
            b.pick_level()
            b.rules.do.assert_called_with("new", 100 + i)
            b.click.assert_called_with(1388, 825, 3.0)
        b.rules.do.reset_mock()
        b.level = 108
        b.reader.line.side_effect = [("难度Ⅷ", 1), ("继续竞秘", 1)]
        b.pick_level()
        b.rules.do.assert_not_called()
        b.decks = {1: (2, 8)}
        b.reader.line.side_effect = [("Difficulty", 1)]
        b.pick_level()
        b.click.assert_called_with(132, 334, 1.0)

    def test_loss(self):
        b = self.bot
        b.text = "竞秘失败"
        b.rules.info = Box(round=2, last=4)
        with tempfile.TemporaryDirectory() as tmp, patch.object(g, "LIVE", Path(tmp)):
            (g.LIVE / "journal.json").write_text("[]")
            b.result()
            self.assertEqual((b.wins, b.losses), (0, 1))
            b.snap.assert_called_once_with("lost")

    def test_open_card(self):
        b = self.bot
        b.rules.info = Box(jokers={1: 11})
        b.rules.names = {(1, 11): "test"}
        b.rules.names_zh = {(1, 11): "霜雪之冠"}
        for title in ["霜雪之冠（说明）", "霜 雪之官", "Test"]:
            self.show(title)
            self.assertEqual(b.open_card(1, 1), "test")
        b.rules.names_zh[1, 11] = "辐射"
        self.show("辐射：说明")
        self.assertEqual(b.open_card(1, 1), "test")
        self.show("辐身")
        with self.assertRaises(g.Stop):
            b.open_card(1, 1)

    def test_editions_and_fate(self):
        b = self.bot
        b.rules.names = {(1, 11): "test", (3, 22): "tarot"}
        for labels in [("恐惧", "狡猾", "愉悦", "狂热"), ("Fear", "Cunning", "Delight", "Fervour")]:
            b.rules.find.return_value = (1, 11, [1, 2, 3, 4, 5])
            b.reader.line.side_effect = [(v, 1) for n in range(2, 6) for v in ("辐射", str(n))]
            b.reader.read.side_effect = [[Box(text=label + "：" + fate)]
                                         for label, fate in zip(labels, ["宿命：", "Fate:", "", ""])]
            items = b.shop_items()
            self.assertEqual([v["item"][2:] for v in items], [[n, n] for n in range(2, 6)])
            self.assertEqual([v["fate"] for v in items], [True, True, False, False])
        b.rules.find.return_value = (3, 22, 4)
        b.reader.line.side_effect = [("赋权", 1), ("4", 1)] * 4
        b.reader.read.side_effect = None
        self.show("狂热：Fear:")
        self.assertTrue(all(item["item"] == [3, 22, 1, 4] for item in b.shop_items()))


class NameTests(unittest.TestCase):
    def test_bilingual_lookup(self):
        names = ["辐射", "霜雪之冠", "血蔷之冠", "血亲之冠", "奇数至上", "偶数至上"]
        rows = [{"CardName": i, "ID": i, "BuyPrice": [1]} for i in range(len(names))]
        data = {"names": {str(i): f"Card {i}" for i in range(len(names))},
                "names_zh": {str(i): name for i, name in enumerate(names)},
                "tables": {"p_balatrojokerstable": rows, "p_balatroplanetstable": [], "p_balatrotarotstable": []}}
        with patch.object(g, "new_state", return_value=Mock()), patch.object(g, "rules", return_value=data):
            rules = g.Rules()
        for i, name in enumerate(names):
            self.assertEqual(rules.find(name), (1, i, [1]))
            self.assertEqual(rules.find(" ＣＡＲＤ " + str(i)), rules.find(name))
        self.assertEqual(rules.find("【辐 射】"), rules.find("辐射"))
        self.assertIsNone(rules.find("辐身"))
        self.assertEqual(rules.find("霜雪之官"), rules.find("霜雪之冠"))
        self.assertIsNone(rules.find("血字之冠"))
        self.assertIsNone(rules.find("单数至上"))


class SyncTests(unittest.TestCase):
    def test_visible_glass_card_survives_simulated_break(self):
        r = g.Rules()
        r.ask("new", 302)
        r.ask("startRound")
        r.ask("sync", [[1, 3]], 9, 0, 4, 4)
        r.ask("buy", [3, 11, 1, 3], False)
        r.ask("useTarot", 1, [1])
        r.ask("play", [1])
        r.ask("endRound", 20)
        self.assertEqual(r.info.all, 39)
        r.ask("startRound")
        self.assertEqual(r.ask("sync", [[1, 3]], 20, 0, 4, 4), "")
        self.assertEqual(r.info.all, 40)
        self.assertEqual(r.ask("play", [1]), 42)

    def test_unlogged_action_replaces_retained_hand(self):
        r = g.Rules()
        r.ask("new", 602)
        r.ask("startRound")
        r.ask("sync", [[11, 1], [11, 1], [10, 1], [10, 1]], 13, 0, 4, 1)
        self.assertEqual(r.ask("sync", [[1, 1], [1, 1], [12, 1]], 13, 7840, 3, 0), "")
        self.assertEqual(r.info.total, 7840)

    def test_narrow_jack(self):
        import numpy as np
        from automation.gambit import screen
        reader = screen.Reader.__new__(screen.Reader)
        reader.ocr = Mock(return_value=Box(txts=["1"], scores=[.59]))
        with patch.object(screen, "glyphs", return_value=[(905, 1358, 917, 1398)]), \
                patch.object(screen, "suit_of", return_value=1):
            self.assertEqual(reader.hand(np.zeros((900, 1600, 3), dtype=np.uint8))[0][:2], (11, 1))
