"""Offline window, input and timing regressions for Coffeehouse."""
import argparse
import unittest
from unittest.mock import Mock, call, patch

import numpy as np

from automation.core import inputs, runner
from automation.tasks import coffee


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.win = self.enterContext(patch.object(runner, "window"))
        self.win.find_game_window.return_value = 42
        self.win.is_valid.side_effect = lambda hwnd: hwnd == 42
        self.win.is_foreground.return_value = self.win.is_minimized.return_value = False
        self.win.client_rect.return_value = (-2560, 100, 2560, 1440)
        self.keys = self.enterContext(patch.object(runner, "user32")).GetAsyncKeyState
        self.stop = self.enterContext(patch.object(runner, "os")).path.exists
        self.enterContext(patch.object(runner.logging, "basicConfig"))
        self.clock = self.enterContext(patch.object(runner, "time"))
        self.clock.monotonic.side_effect = range(100, 120)
        self.args = runner.add_common_args(argparse.ArgumentParser()).parse_args(
            ["--dry-run", "--start-enabled", "--stop-file", "stop"])
        self.step = Mock()

    def test_default_remains_foreground_only_with_global_hotkeys(self):
        self.keys.side_effect = [0, 0, 0, 0x8000]
        self.stop.return_value = False
        runner.run(self.step, self.args)
        self.step.assert_not_called()
        self.stop.assert_called_once_with("stop")

    def test_unfocused_edges_are_consumed_even_when_held_across_alt_tab(self):
        self.keys.side_effect = [0x8000, 0x8000] * 2 + [0, 0, 0, 0x8000]
        self.stop.return_value = False
        self.step.side_effect = lambda ctx: setattr(self.win.is_foreground, "return_value", True)
        runner.run(self.step, self.args, allow_background=True, jitter=0)
        self.assertEqual(self.step.call_count, 3)

    def test_foreground_toggle_still_works(self):
        self.keys.side_effect = [0x8000, 0, 0, 0, 0x8000, 0, 0, 0x8000]
        self.win.is_foreground.return_value = True
        self.stop.return_value = False
        runner.run(self.step, self.args, allow_background=True)
        self.step.assert_called_once()

    def test_key_first_seen_on_return_from_background_step_is_ignored(self):
        self.keys.side_effect = [0, 0, 0, 0x8000, 0, 0, 0, 0x8000]
        self.stop.return_value = False
        self.step.side_effect = lambda ctx: setattr(self.win.is_foreground, "return_value", True)
        runner.run(self.step, self.args, allow_background=True, jitter=0)
        self.assertEqual(self.step.call_count, 3)

    def test_minimized_invalid_and_empty_clients_pause_and_stop_file_still_exits(self):
        self.keys.return_value = 0
        self.stop.side_effect = [False, False, False, True]
        self.win.find_game_window.side_effect = [None, 42]
        self.win.is_minimized.side_effect = [True, False]
        self.win.client_rect.return_value = (0, 0, 0, 0)
        runner.run(self.step, self.args, allow_background=True)
        self.step.assert_not_called()
        self.assertEqual(self.stop.call_count, 4)

    def test_minimized_logs_once_per_pause_and_resets_on_restore(self):
        self.keys.return_value = 0
        self.stop.return_value = False
        self.args.max_steps = 2
        self.win.is_minimized.side_effect = [True, True, False, True, True, False]
        with self.assertLogs(runner.log, "INFO") as logs:
            runner.run(self.step, self.args, allow_background=True, jitter=0)
        messages = [r.getMessage() for r in logs.records]
        self.assertEqual(messages.count("Paused: game minimized"), 2)
        self.assertEqual(messages.count("resumed"), 2)
        self.assertEqual(self.step.call_count, 2)


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        self.win = self.enterContext(patch.object(coffee, "window"))
        self.win.is_valid.return_value = True
        self.win.is_foreground.return_value = self.win.is_minimized.return_value = False
        self.win.client_rect.return_value = (-2560, 100, 2560, 1440)
        self.capture = self.enterContext(patch.object(coffee, "capture"))
        self.grab = self.capture.WindowRoiCapture.return_value.capture_roi_bgr
        self.frame = np.ones((32, 32, 3), np.uint8)
        self.grab.return_value = self.frame
        self.io = self.enterContext(patch.object(coffee, "inputs", spec=inputs))
        self.io.ClickAborted = inputs.ClickAborted
        self.io.user32.GetAsyncKeyState.return_value = 0
        self.enterContext(patch.object(coffee, "cursor", return_value=(0, 0)))
        self.clock = self.enterContext(patch.object(coffee, "time"))
        self.now = 100.
        self.clock.monotonic.side_effect = self.clock.perf_counter.side_effect = lambda: self.now
        self.clock.sleep.side_effect = self.advance
        self.ctx = Mock(hwnd=42, dry_run=False)
        self.screen = coffee.Screen(42)
        self.screen.begin()
        self.bot = coffee.Bot(self.ctx, self.screen, 0, .02, pace=0)

    def advance(self, seconds):
        self.now += seconds

    def test_no_game_dry_run_does_not_save_unknown_frames(self):
        with patch.object(coffee.Bot, "dispatch", return_value=False) as dispatch, \
             patch.object(coffee.Screen, "grab", return_value=self.frame), \
             patch.object(coffee.cv2, "imwrite") as write, patch.object(runner._Hotkeys, "poll", return_value=[]), \
             patch.object(coffee.logging, "basicConfig"):
            coffee.main(["--dry-run", "--no-game", "--start-enabled", "--max-steps", "1"])
        dispatch.assert_called_once()
        write.assert_not_called()

    def test_resize_pause_explains_aspect_ratio(self):
        self.win.client_rect.return_value = (0, 0, 1600, 1200)
        with self.assertLogs(coffee.log, "INFO") as logs:
            self.bot.step(self.ctx)
            self.bot.step(self.ctx)
        self.assertEqual(len(logs.output), 1)
        self.assertIn("16:9", logs.output[0])
        self.assertNotIn("mouse", logs.output[0])
        self.grab.assert_not_called()

    def test_capture_client_relative_roi_then_desktop_after_refocus(self):
        self.win.client_rect.return_value = (-1920, 40, 1920, 1080)
        self.screen.begin()
        box = (100, 200, 300, 400)
        self.assertEqual(self.screen.grab(box).shape, (200, 200, 3))
        self.grab.assert_called_once_with(42, 1920, 1080, 75, 150, 150, 150)
        self.capture.capture_screen_bgr.assert_not_called()
        self.win.is_foreground.return_value = True
        with self.assertRaises(coffee.Yield):
            self.screen.grab(box)
        self.screen.begin()
        self.capture.capture_screen_bgr.return_value = self.frame
        self.screen.grab(box)
        self.capture.capture_screen_bgr.assert_called_once_with(-1845, 190, 150, 150)

    def test_black_frames_pause_and_recover_without_using_claim_budget(self):
        self.bot.expect_ft, self.bot.claim_at = 5, self.now - 3
        self.grab.return_value = np.zeros_like(self.frame)
        with patch.object(self.bot, "dispatch", return_value=True) as dispatch:
            with self.assertNoLogs(coffee.log, "INFO"):
                for _ in range(14):
                    self.bot.step(self.ctx)
                    self.advance(.1)
            with self.assertLogs(coffee.log, "INFO") as logs:
                self.bot.step(self.ctx)
                self.advance(30)
                self.bot.step(self.ctx)
                dispatch.assert_not_called()
                self.grab.return_value = self.frame
                self.bot.step(self.ctx)
            self.assertEqual(len(logs.output), 2)
            self.assertIn("Paused", logs.output[0])
            self.assertIn("resumed", logs.output[1])
            self.assertEqual(self.bot.black_ticks, 0)
            self.assertAlmostEqual(self.now - self.bot.claim_at, 3)
            dispatch.assert_called_once()

    def test_background_ignores_motion_but_checks_stop_focus_minimize_and_rect(self):
        with patch.object(self.bot.mouse, "busy", return_value=True) as motion:
            self.bot.click(300, 400, jitter=0)
            motion.assert_not_called()
            click = self.io.post_hover_click.call_args
            self.assertEqual(click.args, (42, 300, 400))
            self.assertEqual(click.kwargs["client_origin"], (-2560, 100))
            self.assertEqual(click.kwargs["wait_buttons_s"], .12)
            check = click.kwargs["keep_going"]
            self.assertTrue(check())
            for attr, value in (("is_minimized", True), ("is_valid", False),
                                ("is_foreground", True), ("client_rect", (0, 0, 2560, 1440))):
                with patch.object(self.win, attr, return_value=value):
                    self.assertFalse(check())
            self.bot.stop_file = "stop"
            with patch.object(coffee.Path, "exists", return_value=True), self.assertRaisesRegex(SystemExit, "stop file"):
                check()
            self.bot.stop_file = None
            self.win.is_foreground.return_value = True
            self.screen.begin()
            self.assertFalse(self.bot.playable())
            motion.assert_called_once()
        self.ctx.click.assert_not_called()

    def test_tile_contention_waits_for_radio_before_each_retry(self):
        for reason in ("mouse", "cancelled", "clip"):
            with self.subTest(reason=reason):
                attempts = []
                def click(*args, **kwargs):
                    attempts.append(self.now)
                    return len(attempts) > 1

                def selected(frame, name):
                    return len(attempts) == 2 and self.now - attempts[-1] > .22

                self.io.post_hover_click.side_effect = click
                self.io.last_hover_abort.return_value = reason
                with patch.object(self.screen, "panel"), patch.object(coffee, "seen", return_value=True), \
                     patch.object(coffee, "is_selected", side_effect=selected):
                    self.assertTrue(self.bot.pick(["milk"], "hdr_base"))
                self.assertEqual(len(attempts), 2)
                self.assertGreaterEqual(attempts[1] - attempts[0], .29)

    def test_uncertain_tile_release_waits_for_radio_as_sent(self):
        for result in (OSError("Cursor moved during release"), False):
            with self.subTest(result=result):
                self.advance(1)
                self.io.post_hover_click.reset_mock()
                self.io.post_hover_click.side_effect = [result]
                self.io.last_hover_abort.return_value = "release"
                with patch.object(self.screen, "panel"), patch.object(coffee, "seen", return_value=True), \
                     patch.object(coffee, "is_selected", side_effect=[False, False, True]):
                    self.assertTrue(self.bot.pick(["milk"], "hdr_base"))
                self.assertEqual(self.bot.last_tile, "milk")
                self.assertGreater(self.bot.tile_retry_at, self.now)
                self.io.post_hover_click.assert_called_once()
                self.assertFalse(self.io.post_hover_click.call_args.kwargs["raise_on_uncertain"])

    def test_uncertain_continue_returns_for_fresh_screen_instead_of_aborting(self):
        self.io.post_hover_click.side_effect = OSError("uncertain release")
        with patch.object(coffee.zh, "find", return_value=None), patch.object(self.bot, "wait_for") as wait, \
             patch.object(coffee, "seen", side_effect=lambda f, name: name == "complete"):
            self.assertTrue(self.bot.dispatch(self.frame, self.now))
        wait.assert_not_called()
        self.io.post_hover_click.assert_called_once()
        self.assertFalse(self.io.post_hover_click.call_args.kwargs["raise_on_uncertain"])

    def test_uncertain_decrement_returns_before_another_click_or_claim(self):
        self.io.post_hover_click.side_effect = OSError("uncertain release")
        with patch.object(coffee, "read_fraction", side_effect=[(2, 300), (3, 3)]):
            self.bot.rewards(self.frame)
        self.io.post_hover_click.assert_called_once()
        self.assertFalse(self.io.post_hover_click.call_args.kwargs["raise_on_uncertain"])
        self.assertIsNone(self.bot.expect_ft)

    def test_clip_rechecks_route_without_counting_visits_and_logs_persistent_pause_once(self):
        self.io.post_hover_click.side_effect = [False] * 4 + [True]
        self.io.last_hover_abort.return_value = "clip"
        with patch.object(coffee.zh, "find", return_value=None), patch.object(coffee, "counter_prompt", return_value=False), \
             patch.object(coffee, "seen", side_effect=lambda f, name: name in ("hud", "map_coffee")), \
             self.assertLogs(coffee.log, "INFO") as logs:
            for _ in range(4):
                self.bot.step(self.ctx)
                self.assertFalse(self.bot.route_seen)
                self.assertFalse(self.bot.arrived)
            self.bot.step(self.ctx)
        self.assertEqual(sum("Paused: cannot position cursor" in s for s in logs.output), 1)
        self.assertEqual(self.bot.arrived, self.now)
        self.assertEqual(self.grab.call_count, 5)
        self.assertEqual(self.bot.clip_failures, 0)

    def test_uncertain_travel_release_still_arms_arrival_and_cooldown(self):
        self.io.post_hover_click.return_value = False
        self.io.last_hover_abort.return_value = "release"
        with patch.object(coffee, "counter_prompt", return_value=False), \
             patch.object(coffee, "seen", side_effect=lambda f, name: name in ("hud", "map_coffee")):
            self.bot.navigate(self.frame, self.now)
        self.assertEqual(self.bot.arrived, self.now)
        self.assertGreater(self.bot.route_cooldown, self.now)

    def test_start_claim_and_try_again_require_certain_release(self):
        with patch.object(coffee, "seen") as seen, patch.object(coffee.zh, "find", return_value=None), \
             patch.object(coffee, "read_fraction") as read, patch.object(self.bot, "wait_for"):
            read.side_effect = lambda f, box: (20, 300) if box == coffee.FT_BOX else (2, 2)
            seen.side_effect = lambda f, name: (2200, 1240) if name == "start_peak" else None
            self.bot.menu(self.frame, self.now)
            seen.side_effect = lambda f, name: name == "claim"
            self.bot.rewards(self.frame)
            self.bot.rewards(self.frame)  # acknowledgement pending
            self.assertEqual(self.bot.expect_ft, 16)
            read.side_effect = None
            read.return_value = (16, 300)
            seen.side_effect = lambda f, name: (1280, 1320) if name in ("exit2", "try_again") else None
            self.bot.after_claim(self.frame)
        self.assertEqual(self.io.post_hover_click.call_count, 3)
        for click in self.io.post_hover_click.call_args_list:
            self.assertTrue(click.kwargs["raise_on_uncertain"])
        self.ctx.click.assert_not_called()

    def test_uncertain_claim_is_terminal(self):
        self.io.post_hover_click.side_effect = OSError("Cursor moved during release")
        with patch.object(coffee, "seen", return_value=True), patch.object(coffee.zh, "find", return_value=None), \
             patch.object(coffee, "read_fraction", side_effect=lambda f, b: (20, 300) if b == coffee.FT_BOX else (2, 2)), \
             self.assertRaisesRegex(SystemExit, "check the click result"):
            self.bot.rewards(self.frame)
        self.io.post_hover_click.assert_called_once()

    def test_posted_taps_and_cleanup_stay_targeted_even_after_refocus(self):
        self.bot.press("esc")
        self.bot.press("f")
        self.bot.tap()
        self.assertEqual(self.io.post_activate.call_args_list, [call(42)] * 3)
        self.assertEqual(self.io.post_key_tap.call_args_list, [call(42, k) for k in ("esc", "f", "space")])
        self.win.is_foreground.return_value = True
        self.bot.close()
        self.assertEqual(self.io.post_key_up.call_args_list, [call(42, k) for k in ("space", "w", "a", "s", "d")])
        self.screen.roi.close.assert_called_once()
        self.io.key_up.assert_not_called()
        self.ctx.tap.assert_not_called()

    def test_tamp_holds_until_target_and_releases_on_capture_loss(self):
        def read(*args):
            self.advance(.034)
            return self.frame
        self.grab.side_effect = read
        with patch.object(coffee, "seen", return_value=(1800, 600)), \
             patch.object(coffee, "fill_top", side_effect=[900, 800, 700, 600]):
            self.bot.tamp()
        self.io.post_key_down.assert_called_once_with(42, "space")
        self.io.post_key_up.assert_called_once_with(42, "space")
        self.assertEqual(self.grab.call_count, 5)
        self.advance(2)
        self.grab.side_effect = [self.frame, np.zeros_like(self.frame)]
        with patch.object(coffee, "seen", return_value=(1800, 600)), self.assertRaises(coffee.CapturePaused):
            self.bot.tamp()
        self.assertEqual(self.io.post_key_up.call_count, 2)
        self.io.key_up.assert_not_called()

    def test_froth_anticipates_capture_and_release_and_preserves_foreground_pulse(self):
        for focused, arrows in ((False, [412, 446]), (True, [453, 487])):
            self.win.is_foreground.return_value = focused
            self.screen.begin()
            self.capture.capture_screen_bgr.return_value = self.frame
            self.clock.sleep.reset_mock()
            self.advance(2)
            samples = iter(arrows)
            def meter(frame):
                self.advance(.034)
                return next(samples), (470, 530)
            with patch.object(coffee, "froth_read", side_effect=meter):
                self.bot.froth()
            pulse = self.clock.sleep.call_args_list[0].args[0]
            if focused:
                self.assertTrue(.05 <= pulse <= .06)
                self.assertEqual(self.io.post_key_down.call_count, 2)
                self.assertEqual(self.io.post_key_up.call_count, 2)
            else:
                self.assertEqual(pulse, .02)
                self.io.post_key_down.assert_called_once_with(42, "space")
                self.io.post_key_up.assert_called_once_with(42, "space")
                self.io.key_down.assert_not_called()

    def test_froth_skips_repeated_arrow_in_band_until_a_predicted_hit(self):
        # 490 is in the band but moving too fast to hit on release. The duplicate
        # must not look stationary. The next distinct sample predicts ~499.
        samples = iter([456, 490, 490, 495])
        def meter(frame):
            self.advance(.034)
            return next(samples), (470, 530)
        with patch.object(coffee, "froth_read", side_effect=meter) as read:
            self.bot.froth()
        self.assertEqual(read.call_count, 4)
        self.io.post_key_down.assert_called_once_with(42, "space")
        self.io.post_key_up.assert_called_once_with(42, "space")

    def test_focus_loss_mid_hold_never_releases_into_another_app(self):
        self.win.is_foreground.return_value = True
        self.screen.begin()
        self.bot.key(True)
        self.win.is_foreground.return_value = False
        self.bot.key(False)
        self.io.post_key_down.assert_called_once_with(42, "space")
        self.io.post_key_up.assert_called_once_with(42, "space")
        self.io.key_down.assert_not_called()
        self.io.key_up.assert_not_called()

    def test_foreground_glide_cancels_click_on_alt_tab(self):
        self.win.is_foreground.return_value = True
        self.screen.begin()
        self.bot.pace = 1
        self.io.glide.side_effect = lambda *args: setattr(self.win.is_foreground, "return_value", False)
        with self.assertRaises(coffee.Yield):
            self.bot.click(300, 400, jitter=0)
        self.io.glide.assert_called_once_with(-2260, 500)
        self.io.post_hover_click.assert_not_called()
        self.ctx.click.assert_not_called()

    def test_arrival_waits_out_old_hud_then_backs_up_only_once_without_marker(self):
        self.bot.arrived = self.now
        with patch.object(coffee, "find_marker", return_value=None) as marker, \
             patch.object(coffee, "counter_prompt", return_value=False), \
             patch.object(coffee, "seen", side_effect=lambda f, name: name == "hud"):
            for offset in (1.7, 3.49, 3.5, 4.6, 5, 6, 7, 8):
                self.now = self.bot.arrived + offset
                self.bot.navigate(self.frame, self.now)
                if offset < 3.5:
                    self.io.post_keys_hold.assert_not_called()
            self.assertEqual([c.args[1] for c in self.io.post_keys_hold.call_args_list], [("w",), ("s",)])
            marker.return_value = (800, 500)
            self.bot.navigate(self.frame, self.now)
            self.assertEqual(self.io.post_keys_hold.call_args.args[1], ("w", "a"))

    def test_fixed_arrival_then_sign_steering_prompt_and_bounded_stop(self):
        self.bot.arrived = self.now - 3.5
        markers = [(800, 500), (1700, 500), (1280, 500), None]
        with patch.object(coffee, "find_marker", side_effect=markers), \
             patch.object(coffee, "counter_prompt", return_value=False) as prompt, \
             patch.object(coffee, "seen", side_effect=lambda f, name: name == "hud"):
            for keys in [("w",), ("w", "a"), ("w", "d"), ("w",), ("s",)]:
                self.bot.navigate(self.frame, self.now)
                hold = self.io.post_keys_hold.call_args
                self.assertEqual(hold.args[0:2], (42, keys))
                if self.bot.steps_walked == 1:
                    self.assertEqual(hold.args[2], .34)
                    self.assertEqual(self.bot.route_cooldown, self.now + 1)
                self.advance(1.1)
            prompt.return_value = True
            self.bot.navigate(self.frame, self.now)
            self.io.post_key_tap.assert_called_once_with(42, "f")
            self.advance(2.1)
            prompt.return_value = False
            self.bot.steps_walked = 12
            with patch.object(self.bot, "snap") as snap, self.assertRaisesRegex(SystemExit, "no Coffeehouse prompt"):
                self.bot.navigate(self.frame, self.now)
            snap.assert_called_once_with("counter_missing")
        self.io.move_rel.assert_not_called()
        self.io.key_down.assert_not_called()
