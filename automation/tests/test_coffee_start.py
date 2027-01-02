"""Coffeehouse starts without activation and logs startup refusals."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from automation.tasks import coffee


class Start(unittest.TestCase):
    def start(self, hwnd, size):
        with tempfile.TemporaryDirectory() as d, mock.patch.multiple(
                coffee, load_templates=mock.DEFAULT, Bot=mock.DEFAULT, Screen=mock.DEFAULT, ocr_engine=mock.DEFAULT,
                inputs=mock.DEFAULT, LOG_DIR=Path(d)), \
                mock.patch.object(coffee.logging, "basicConfig"), mock.patch.object(coffee.logging, "FileHandler"), mock.patch.object(coffee.runner, "run") as run, \
                mock.patch.object(coffee.threading, "Thread"), \
                mock.patch.object(coffee.window, "find_game_window", return_value=hwnd), \
                mock.patch.object(coffee.window, "client_rect", return_value=(0, 0, *size)), \
                mock.patch.object(coffee.window, "focus", return_value=True) as focus, \
                self.assertLogs(coffee.log, "INFO") as logs:
            coffee.log.info("start")
            try:
                coffee.main(["--start-enabled", "--log-dir", d])
            except SystemExit:
                pass
        return focus.called, run.called and run.call_args.kwargs["allow_background"], logs.output[-1]

    def test_starts_without_focus(self):
        self.assertEqual(self.start(1, (1920, 1080))[:2], (False, True))

    def test_first_tick_opens_menu_without_waiting(self):
        with mock.patch.object(coffee, "cursor", return_value=(0, 0)), \
                mock.patch.object(coffee.window, "is_foreground", return_value=True), \
                mock.patch.object(coffee.time, "sleep") as sleep:
            ctx = mock.Mock(hwnd=1, dry_run=False)
            bot = coffee.Bot(ctx, mock.Mock(hwnd=1, bg=False), 0, .02)
            bot.press = mock.Mock()
            bot.dispatch = mock.Mock(return_value=False)
            bot.snap = mock.Mock()
            bot.step(ctx)
            bot.press.assert_called_once_with("esc")
            sleep.assert_not_called()
            bot.step(ctx)
            bot.press.assert_called_once_with("esc")

    def test_mouse_pause_runs_from_last_movement(self):
        with mock.patch.object(coffee, "time") as clock, mock.patch.object(coffee, "cursor") as cursor, \
                mock.patch.object(coffee.window, "is_foreground", return_value=True) as front, mock.patch.object(coffee.inputs.user32, "GetAsyncKeyState", return_value=0):
            clock.monotonic.return_value = 100.0
            cursor.return_value = (0, 0)
            bot = coffee.Bot(mock.Mock(hwnd=1), None, 0, 0.02)
            self.assertFalse(bot.user_busy())
            for t, x, paused in [(100.1, 1, False), (100.2, 21, False), (100.3, 41, True),
                                 (100.649, 41, True), (100.651, 41, False)]:
                clock.monotonic.return_value = t
                cursor.return_value = (x, 0)
                self.assertEqual(bot.user_busy(), paused, t)
            front.return_value = False
            self.assertTrue(bot.user_busy())

    def test_refusals_reach_the_log(self):
        self.assertIn("exit: Silver Palace window not found", self.start(0, (0, 0))[2])
        self.assertIn("exit: Set the game to a 16:9", self.start(1, (1920, 1200))[2])


if __name__ == "__main__":
    unittest.main()
