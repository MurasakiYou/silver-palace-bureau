"""Exercise the Windows runner offline, without game assets, capture or input."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

if sys.platform == "win32":
    from automation.tasks import hilbert


@unittest.skipUnless(sys.platform == "win32", "runner uses Win32")
class StoppedStay(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def runner(self, **options):
        with patch.object(hilbert, "PromptDetector"), patch.object(hilbert, "KeyEdge"):
            runner = hilbert.HilbertRunner(live_dir=self.root, no_game=True, dry_run=True, max_steps=1, **options)
        runner.keys.poll.return_value = set()
        return runner

    def test_background_shop_requires_a_fresh_matching_capture(self):
        import numpy as np
        run = self.runner()
        run.dry_run = False
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        changed = frame.copy()
        changed[640:680, 1040:1180] = 255
        with patch.object(run._win_cap, "capture_roi_bgr", side_effect=[frame.copy(), changed, None]):
            for expect in (False, True, True):
                self.assertEqual(run._shop_changed(4242, (0, 0, 1280, 720), frame, True), expect)

    def test_stop_and_resume_only_restore_progress(self):
        stop = self.root / "stop"
        run = self.runner(stop_file=stop, spend_vitality=True)
        run._last_progress, run._shop_done, run.vouchers = "9/12", True, 75
        run.rooms_cleared, run.parries, run.dodges, run.items_bought, run.cards_picked = 8, 6, 4, 2, 7
        stop.touch()
        self.assertEqual(run.run(), "stop-file")
        resumed = self.runner(auto_shop=False)
        self.assertTrue(resumed.resume_current())
        self.assertEqual((resumed._last_progress, resumed._shop_done, resumed.vouchers), ("9/12", True, 75))
        self.assertEqual((resumed.rooms_cleared, resumed.parries, resumed.dodges, resumed.items_bought,
                          resumed.cards_picked), (8, 6, 4, 2, 7))
        self.assertFalse(resumed.spend_vitality)
        self.assertFalse(resumed.auto_shop)
        fresh = self.runner()
        self.assertEqual((fresh.rooms_cleared, fresh._last_progress, fresh._shop_done), (0, "", False))
        self.assertEqual(fresh.run(), "max-steps")
        self.assertFalse(self.runner().resume_current())

    def test_f10_does_not_repeat_a_claim(self):
        run = self.runner(spend_vitality=True)
        run._redeem_step = "2x"
        run.keys.poll.return_value = {hilbert.VK_F10}
        self.assertEqual(run.run(), "hotkey-f10")
        resumed = self.runner(spend_vitality=True)
        self.assertTrue(resumed.resume_current())
        self.assertFalse(resumed._redeem_pending)

    def test_corrupt_and_finished_records_are_not_resumed(self):
        run = self.runner()
        self.assertFalse(run.resume_current())
        run._write_status("stopped", force=True, resumable=True)
        saved = json.loads(run.status_file.read_text())
        for changes in ({"phase": "complete"}, {"progress": "bad"}, {"parries": -1}, {"vouchers": True},
                        {"shopDone": "yes"}, {"claimAttempted": None}):
            run.status_file.write_text(json.dumps({**saved, "roomsCleared": 8, **changes}))
            self.assertFalse(run.resume_current())
            self.assertEqual(run.rooms_cleared, 0)
        run.status_file.write_text("{")
        self.assertFalse(run.resume_current())

    def test_navigation_ticks_are_live_rate_limited_and_omit_raw_text(self):
        run = self.runner()
        obs = hilbert.HilbertObservation("select_door", progress="4/12", ocr="private", detail="private",
                                        door=hilbert.DoorTarget("shop", .25, .4, .95, 50))
        flag = self.root / "watch-now"
        with patch.object(hilbert.logging, "info") as info:
            run._diagnostic_tick(obs, 1.)
            info.assert_not_called()
            flag.touch()
            run._capture_at = 3.75
            run._diagnostic_tick(obs, 4.)
            run._diagnostic_tick(obs, 5.)
            info.assert_called_once()
            fmt, *values = info.call_args.args
            self.assertEqual(fmt % tuple(values), "tick state=select_door room=4/12 target=shop@0.25,0.40 recognition=0.250s")
            flag.unlink()
            run._diagnostic_tick(obs, 8.)
            info.assert_called_once()
