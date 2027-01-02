import threading
import unittest
from unittest.mock import Mock, patch

from automation.core import inputs
from automation.tasks.routine import background_click


class BackgroundClick(unittest.TestCase):
    def setUp(self):
        self.api = self.enterContext(patch.object(inputs, "user32"))
        self.sleep = self.enterContext(patch.object(inputs.time, "sleep"))
        self.api.GetAsyncKeyState.return_value = 0
        self.api.GetSystemMetrics.side_effect = {76: 0, 77: 0, 78: 1920, 79: 1080}.__getitem__

        def get_clip(ptr):
            ptr._obj.right, ptr._obj.bottom = 1920, 1080
            return True

        def get_position(ptr):
            ptr._obj.x, ptr._obj.y = (10, 20) if self.api.SetCursorPos.called else (50, 60)
            return True

        self.api.GetClipCursor.side_effect = get_clip
        self.api.GetCursorPos.side_effect = get_position

    def assert_restored(self):
        self.api.ClipCursor.assert_called_with(None)
        self.api.SetCursorPos.assert_called_with(50, 60)

    def send_background_click(self):
        background_click(42, 10, 20, (0, 0), lambda: True)

    def competing_clip(self, clamped_reads):
        def get_clip(ptr):
            r = ptr._obj
            r.left, r.top, r.right, r.bottom = 30, 40, 1500, 900
            return True

        def read(ptr):
            attempt = self.api.SetCursorPos.call_count
            if not attempt:
                pos = (50, 60)
            else:
                pos = (30, 40) if attempt in clamped_reads else (10, 20)
            ptr._obj.x, ptr._obj.y = pos
            return True

        self.api.GetClipCursor.side_effect = get_clip
        self.api.GetCursorPos.side_effect = read
        # Isolate main-thread pins from the keeper.
        return patch.object(inputs.threading, "Thread")

    def test_quick_click_released_during_restore_is_retryable(self):
        def press(delay):
            self.api.GetAsyncKeyState.return_value = 0x8000

        def clip(ptr):
            if ptr is None:
                self.api.GetAsyncKeyState.return_value = 0
            return True

        self.sleep.side_effect = press
        self.api.ClipCursor.side_effect = clip
        with self.assertRaises(inputs.ClickAborted) as exc:
            self.send_background_click()
        self.assertIs(type(exc.exception), inputs.ClickAborted)
        self.assertEqual(inputs.last_hover_abort(), "mouse")
        self.assertFalse(inputs._mouse_buttons_down())
        self.assertNotIn(inputs.WM_LBUTTONDOWN, [c.args[1] for c in self.api.PostMessageW.call_args_list])
        self.assert_restored()

    def test_transient_clip_retries_each_pre_down_pin(self):
        for attempt in (1, 2, 3):
            with self.subTest(attempt=attempt), self.competing_clip({attempt}):
                self.api.reset_mock()
                self.assertTrue(inputs.post_hover_click(42, 10, 20))
                self.assertIsNone(inputs.last_hover_abort())
                self.assertEqual(self.api.SetCursorPos.call_count, 6)  # four pins, retry, restore
                sent = [c.args[1] for c in self.api.PostMessageW.call_args_list]
                self.assertEqual(sent.count(inputs.WM_LBUTTONDOWN), 1)
                self.assertEqual(sent.count(inputs.WM_LBUTTONUP), 1)

    def test_mouse_press_prevents_retry_after_snap(self):
        self.api.GetAsyncKeyState.side_effect = lambda vk: 0x8000 if self.api.SetCursorPos.called else 0
        with self.competing_clip({1}):
            self.assertFalse(inputs.post_hover_click(42, 10, 20))
        self.assertEqual(inputs.last_hover_abort(), "mouse")
        self.assertEqual([c.args for c in self.api.SetCursorPos.call_args_list], [(10, 20), (50, 60)])
        self.api.PostMessageW.assert_not_called()

    def test_immovable_clip_stops_after_three_attempts(self):
        with self.competing_clip({1, 2, 3}), self.assertRaises(inputs.CursorBlocked):
            self.send_background_click()
        self.assertEqual(inputs.last_hover_abort(), "clip")
        self.assertEqual([c.args for c in self.api.SetCursorPos.call_args_list], [(10, 20)] * 3 + [(50, 60)])
        self.api.PostMessageW.assert_not_called()
        self.sleep.assert_not_called()

    def test_competing_clip_does_not_retry_release(self):
        with self.competing_clip({4}), self.assertRaisesRegex(OSError, "during release"):
            self.send_background_click()
        self.assertEqual(self.api.PostMessageW.call_args.args[1], inputs.WM_LBUTTONUP)
        self.assertEqual(self.api.SetCursorPos.call_count, 5)

    def test_cancellation_and_mouse_timeout_reset_on_next_click(self):
        self.assertFalse(inputs.post_hover_click(42, 10, 20, keep_going=lambda: False))
        self.assertEqual(inputs.last_hover_abort(), "cancelled")
        self.api.GetAsyncKeyState.return_value = 0x8000
        self.assertFalse(inputs.post_hover_click(42, 10, 20, wait_buttons_s=0))
        self.assertEqual(inputs.last_hover_abort(), "mouse")
        self.api.GetAsyncKeyState.return_value = 0
        self.assertTrue(inputs.post_hover_click(42, 10, 20))
        self.assertIsNone(inputs.last_hover_abort())

    def test_foreground_game_reclips_between_messages(self):
        old_clip = (640, 360, 3200, 1800)
        pin = (334, 302, 335, 303)
        pos = [1000, 800]
        clips, messages = [], []
        self.api.GetSystemMetrics.side_effect = {76: 0, 77: 0, 78: 3840, 79: 2160}.__getitem__

        def get_clip(ptr):
            r = ptr._obj
            r.left, r.top, r.right, r.bottom = old_clip
            return True

        def clip(ptr):
            r = ptr._obj
            clips.append((r.left, r.top, r.right, r.bottom))
            return True

        def move(x, y):
            pos[:] = x, y
            return True

        def read(ptr):
            ptr._obj.x, ptr._obj.y = pos
            return True

        def post(hwnd, msg, wp, lp):
            if msg in (inputs.WM_MOUSEMOVE, inputs.WM_LBUTTONDOWN, inputs.WM_LBUTTONUP):
                self.assertEqual(clips, [pin] * (len(messages) + 1))
                self.assertEqual(pos, [334, 302])
                self.assertEqual(lp, (302 << 16) | 334)
                messages.append(msg)
                pos[:] = 640, 360  # foreground game takes the pointer back
            return True

        self.api.GetClipCursor.side_effect = get_clip
        self.api.ClipCursor.side_effect = clip
        self.api.SetCursorPos.side_effect = move
        self.api.GetCursorPos.side_effect = read
        self.api.PostMessageW.side_effect = post

        def foreground():
            if not clips:
                return 999
            self.assertEqual(clips[-1], old_clip)
            self.assertEqual(pos, [1000, 800])
            return 42

        self.api.GetForegroundWindow.side_effect = foreground
        # Isolate the main-thread re-pins from the in-flight keeper tested below.
        with patch.object(inputs.threading, "Thread"):
            self.assertTrue(inputs.post_hover_click(42, 334, 302))
        self.assertEqual(messages, [inputs.WM_MOUSEMOVE, inputs.WM_MOUSEMOVE,
                                    inputs.WM_LBUTTONDOWN, inputs.WM_LBUTTONUP])
        self.assertEqual([c.args for c in self.sleep.call_args_list], [(.035,), (.020,), (.035,)])
        self.assertEqual(clips, [pin] * 4 + [old_clip])
        self.assertEqual(pos, [1000, 800])
        self.api.SetForegroundWindow.assert_called_once_with(999)
        self.assertEqual(self.api.method_calls[-1][0], "SetForegroundWindow")

    def test_focus_unchanged_already_foreground_or_switched_to_third_app(self):
        for before, after in ((999, 999), (42, 42), (999, 777), (None, 42)):
            with self.subTest(before=before, after=after):
                self.api.reset_mock()
                self.api.GetForegroundWindow.side_effect = [before, after]
                self.assertTrue(inputs.post_hover_click(42, 10, 20))
                self.assert_restored()
                self.api.SetForegroundWindow.assert_not_called()

    def test_drag_started_during_setup_skips_pin(self):
        self.api.GetAsyncKeyState.side_effect = [0, 0, 0, 0x8000]
        self.assertFalse(inputs.post_hover_click(42, 10, 20))
        self.api.ClipCursor.assert_not_called()
        self.api.SetCursorPos.assert_not_called()
        self.api.PostMessageW.assert_not_called()
        self.api.SetForegroundWindow.assert_not_called()
        self.sleep.assert_not_called()

    def test_physical_click_during_hover_restores_focus_on_abort(self):
        def click_during_hover(delay):
            self.api.GetAsyncKeyState.return_value = 0x8000

        self.api.GetForegroundWindow.side_effect = [999, 42]
        self.sleep.side_effect = click_during_hover
        self.assertFalse(inputs.post_hover_click(42, 10, 20))
        self.assertNotIn(inputs.WM_LBUTTONDOWN, [c.args[1] for c in self.api.PostMessageW.call_args_list])
        self.assert_restored()
        self.api.SetForegroundWindow.assert_called_once_with(999)

    def test_keeper_repins_after_up_or_during_failed_post_and_joins_before_restore(self):
        old_clip = (30, 40, 1500, 900)

        def get_clip(ptr):
            r = ptr._obj
            r.left, r.top, r.right, r.bottom = old_clip
            return True

        self.api.GetClipCursor.side_effect = get_clip
        for target, fail in (((10, 20), False), ((800, 400), True)):
            with self.subTest(target=target, fail=fail):
                pos = [50, 60]
                waiting, reclipped, repinned = threading.Event(), threading.Event(), threading.Event()
                joining = threading.Event()
                self.sleep.reset_mock()
                events = []
                caller = threading.current_thread()

                class Keeper(threading.Thread):
                    def join(self, timeout=None):
                        joining.set()
                        super().join(timeout)
                        events.append(("join", timeout, self.is_alive()))

                def clip(ptr):
                    r = ptr._obj
                    events.append((r.left, r.top, r.right, r.bottom))
                    return True

                def move(x, y):
                    pos[:] = x, y
                    events.append((x, y))
                    if reclipped.is_set() and threading.current_thread() is not caller:
                        repinned.set()
                    return True

                def read(ptr):
                    ptr._obj.x, ptr._obj.y = pos
                    return True

                def simulate_reclip():
                    self.assertTrue(waiting.wait(1))
                    pos[:] = 30, 40
                    events.append("reclipped")
                    reclipped.set()
                    self.assertTrue(repinned.wait(1))
                    self.assertEqual(tuple(pos), target)
                    x, y = target
                    self.assertIn((x, y, x+1, y+1), events[events.index("reclipped"):])
                    events.append("repin verified")

                def sleep(delay):
                    if threading.current_thread() is caller:
                        self.assertEqual(delay, .035)
                        self.assertEqual(self.api.PostMessageW.call_args.args[1], inputs.WM_LBUTTONUP)
                        simulate_reclip()
                    elif repinned.is_set():
                        joining.wait(1)
                    else:
                        waiting.set()
                        reclipped.wait(1)

                def post(hwnd, msg, wp, lp):
                    if fail and msg == inputs.WM_MOUSEMOVE:
                        simulate_reclip()
                        return False
                    return True

                self.api.ClipCursor.side_effect = clip
                self.api.SetCursorPos.side_effect = move
                self.api.GetCursorPos.side_effect = read
                self.api.PostMessageW.side_effect = post
                self.sleep.side_effect = sleep
                with patch.object(inputs.threading, "Thread", Keeper):
                    self.assertEqual(inputs.post_hover_click(42, *target, hover_s=0, hold_s=0), not fail)
                self.assertCountEqual([c.args for c in self.sleep.call_args_list],
                                      [(0,), (0,)] + ([] if fail else [(.035,)]))
                self.assertEqual(events[-3:], [("join", .1, False), old_clip, (50, 60)])
                self.assertIn("repin verified", events[:-3])

    def test_full_desktop_skips_keeper(self):
        with patch.object(inputs.threading, "Thread") as thread:
            self.assertTrue(inputs.post_hover_click(42, 10, 20))
            thread.assert_not_called()
        self.assert_restored()

    def test_virtual_desktop_edges(self):
        for x, y in ((-1, 20), (10, -1), (1920, 20), (10, 1080)):
            self.assertFalse(inputs.post_hover_click(42, x, y))
            self.assertEqual(inputs.last_hover_abort(), "clip")
        self.api.ClipCursor.assert_not_called()
        self.api.SetCursorPos.assert_not_called()
        self.api.PostMessageW.assert_not_called()

    def test_failed_repin(self):
        for index in range(4):
            with self.subTest(index=index):
                self.api.reset_mock()
                self.api.SetCursorPos.side_effect = [True] * index + [False, True]
                self.assertFalse(inputs.post_hover_click(42, 10, 20))
                self.assert_restored()
                sent = [c.args[1] for c in self.api.PostMessageW.call_args_list]
                self.assertEqual(inputs.WM_LBUTTONDOWN in sent, index == 3)
                self.assertEqual(inputs.WM_LBUTTONUP in sent, index == 3)
                self.assertEqual(inputs.last_hover_abort(), ("clip", "mouse", "mouse", "release")[index])

    def test_uncertain_release_cannot_be_retried_as_pre_down_abort(self):
        self.api.SetCursorPos.side_effect = [True, True, True, False, True]
        with self.assertRaisesRegex(OSError, "during release"):
            inputs.post_hover_click(42, 10, 20, raise_on_uncertain=True)
        self.assertEqual(self.api.PostMessageW.call_args.args[1], inputs.WM_LBUTTONUP)
        self.assert_restored()

    def test_position_mismatch_aborts_before_down(self):
        self.assertFalse(inputs.post_hover_click(42, 13, 20))
        self.api.PostMessageW.assert_not_called()
        self.assert_restored()

    def test_post_failure_through_down_aborts_and_restores(self):
        for failure in (0, OSError):
            for index in range(5):
                with self.subTest(index=index, failure=failure):
                    self.api.reset_mock()
                    self.api.PostMessageW.side_effect = [1] * index + [failure]
                    self.assertFalse(inputs.post_hover_click(42, 10, 20))
                    self.assertEqual(inputs.last_hover_abort(), "clip")
                    self.assert_restored()
                    self.assertEqual(self.api.PostMessageW.call_count, index + 1)

    def test_failed_up_retries_only_release_then_waits(self):
        self.api.PostMessageW.side_effect = [1, 1, 1, 1, 0, 1]
        self.assertTrue(inputs.post_hover_click(42, 10, 20, button="right", hover_s=0, hold_s=0))
        self.sleep.assert_called_once_with(.035)
        lp = (20 << 16) | 10
        self.assertEqual([c.args[1:] for c in self.api.PostMessageW.call_args_list[3:]],
                         [(inputs.WM_RBUTTONDOWN, inputs.MK_RBUTTON, lp),
                          (inputs.WM_RBUTTONUP, 0, lp), (inputs.WM_RBUTTONUP, 0, lp)])
        self.assert_restored()

    def test_double_release_failure_propagates_after_cleanup(self):
        self.api.PostMessageW.side_effect = [1, 1, 1, 1, OSError, 0]
        with self.assertRaisesRegex(OSError, "mouse up failed"):
            inputs.post_hover_click(42, 10, 20, hover_s=0, hold_s=0)
        self.assert_restored()

    def test_zero_delays(self):
        self.assertTrue(inputs.post_hover_click(42, 10, 20, hover_s=0, hold_s=0, post_up_s=0))
        self.sleep.assert_not_called()
        self.assertEqual([c.args[1] for c in self.api.PostMessageW.call_args_list],
                         [inputs.WM_ACTIVATE, inputs.WM_SETFOCUS, inputs.WM_MOUSEMOVE,
                          inputs.WM_LBUTTONDOWN, inputs.WM_LBUTTONUP])
        self.assert_restored()

    def test_interrupted_hold_releases_middle_button(self):
        self.sleep.side_effect = [InterruptedError, None]
        with self.assertRaises(InterruptedError):
            inputs.post_hover_click(42, 10, 20, button="middle", hover_s=0, hold_s=.008)
        self.assertEqual(self.api.PostMessageW.call_args.args[1], inputs.WM_MBUTTONUP)
        self.assertEqual([c.args for c in self.sleep.call_args_list], [(.008,), (.035,)])
        self.assert_restored()

    def test_unknown_clip_leaves_cursor_untouched(self):
        self.api.GetClipCursor.side_effect = None
        self.api.GetClipCursor.return_value = False
        self.assertFalse(inputs.post_hover_click(42, 10, 20))
        self.api.ClipCursor.assert_not_called()
        self.api.SetCursorPos.assert_not_called()
        self.api.PostMessageW.assert_not_called()
