import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from automation.tasks import hilbert as h


class HilbertStart(unittest.TestCase):
    def test_focus_once_before_first_capture(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(h, "window") as window, \
                patch.object(h, "HilbertVision"), patch.object(h.threading, "Thread"), \
                patch.object(h.time, "sleep") as sleep, patch.object(h.capture, "capture_screen_bgr") as grab:
            runner = h.HilbertRunner(live_dir=Path(folder), dry_run=False, no_game=False)
            runner._release_all = Mock()
            runner.keys = Mock()
            runner.keys.poll.side_effect = [set(), set(), {h.VK_F10}]
            window.find_game_window.return_value = 7
            window.is_minimized.return_value = False
            rect = (0, 0, 1600, 900)
            window.client_rect.return_value = rect
            window.is_foreground.return_value = True
            events = Mock()
            events.attach_mock(window.focus, "focus")
            events.attach_mock(grab, "grab")
            events.attach_mock(sleep, "sleep")
            grab.return_value = None
            self.assertEqual(runner.run(), "hotkey-f10")
            self.assertEqual(events.mock_calls, [call.focus(7), call.grab(*rect), call.sleep(.1),
                                                 call.grab(*rect), call.sleep(.1)])
