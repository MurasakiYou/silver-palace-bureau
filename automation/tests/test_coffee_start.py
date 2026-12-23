"""Starting the Coffeehouse bot: it takes the front at once, and a refused start says why in bot.log."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from automation.tasks import coffee


class Start(unittest.TestCase):
    def start(self, hwnd, size):
        with tempfile.TemporaryDirectory() as d, mock.patch.multiple(
                coffee, load_templates=mock.DEFAULT, Bot=mock.DEFAULT, Screen=mock.DEFAULT, ocr_engine=mock.DEFAULT,
                input_idle_seconds=lambda: 0.0, inputs=mock.DEFAULT, LOG_DIR=Path(d)), \
                mock.patch.object(coffee.logging, "FileHandler"), mock.patch.object(coffee.runner, "run") as run, \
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
        return focus.called, run.called, logs.output[-1]

    def test_takes_the_front_right_after_start(self):
        self.assertEqual(self.start(1, (1920, 1080))[:2], (True, True))

    def test_refusals_reach_the_log(self):
        self.assertIn("exit: Silver Palace window not found", self.start(0, (0, 0))[2])
        self.assertIn("exit: Set the game to a 16:9", self.start(1, (1920, 1200))[2])


if __name__ == "__main__":
    unittest.main()
