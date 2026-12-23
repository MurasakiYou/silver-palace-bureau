from contextlib import redirect_stderr
import io
import tempfile
import unittest
from pathlib import Path

import numpy as np
from automation.tasks.cn_import import point, install
from automation.tasks.cn_atlas import region, compass, gray, parse_args


class MapTests(unittest.TestCase):
    def test_cli_accepts_app_commands_and_rejects_invalid_combinations(self):
        self.assertEqual(parse_args(['--observe', 'map']).observe, Path('map'))
        self.assertIsNone(parse_args(['--install', 'map']).zip)
        self.assertEqual(parse_args(['--install', 'map', 'archive.zip']).zip, Path('archive.zip'))
        for argv in ([], ['--observe', 'map', 'archive.zip'], ['--observe', 'map', '--install', 'map']):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                parse_args(argv)
            self.assertEqual(error.exception.code, 2)

    def test_import_keeps_leading_zeroes_and_uses_indoor_coordinates(self):
        row = dict(id='x', itemId='chest_safe', pos=[100, 200], name='Safe-A', note='密码是：0009',
                   indoor=dict(f='floor_a', x=11, y=24))
        item = point(row, {'chest_safe': 'Safe'})
        self.assertEqual(item['code'], '0009')
        self.assertEqual(item['street'], [200, 3996])
        self.assertEqual((item['layer'], item['x'], item['y']), ('floor_a', 11, 24))
        self.assertNotIn('code', point(dict(row, note='2026'), {'chest_safe': 'Safe'}))

    def test_unknown_archive_is_not_extracted(self):
        with tempfile.TemporaryDirectory() as tmp:
            target, source = Path(tmp) / 'map', Path(tmp) / 'bad.zip'
            source.write_bytes(b'wrong version')
            with self.assertRaises(ValueError):
                install(target, source)
            self.assertFalse(target.exists())

    def test_minimap_scaling_and_blank_frame(self):
        self.assertEqual(region(1920, 1080), (91, 44, 196, 196))
        self.assertEqual(region(3840, 2160), (182, 88, 392, 392))
        self.assertIsNone(compass(gray(np.zeros((196, 196, 3), np.uint8))))
