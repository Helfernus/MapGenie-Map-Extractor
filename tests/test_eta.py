import unittest
from unittest.mock import Mock

from map_extractor import ProgressETA, ProgressMessage, format_remaining, count_cached_tiles, TileBounds
from tests.support import TempCase


class ProgressETATests(unittest.TestCase):
    def test_format(self):
        self.assertEqual(format_remaining(3661), "01 Hours 01 Minutes 01 Seconds")
        self.assertEqual(format_remaining(-1), "00 Hours 00 Minutes 00 Seconds")

    def test_cached_items_do_not_inflate_rate(self):
        clock = Mock(side_effect=[0, 2, 4, 6])
        callback = Mock()
        progress = ProgressETA(callback, "tiles", clock, defer_start=True)
        progress.record("cached", 80, 100, 0, 20)
        self.assertEqual(callback.call_args.args[0], "cached")
        progress.start_work()
        progress.record("downloaded", 82, 100, 2, 20)
        message = callback.call_args.args[0]
        self.assertIsInstance(message, ProgressMessage)
        self.assertEqual(message.rate, "1.0 tiles/s")
        self.assertEqual(message.remaining, "00 Hours 00 Minutes 18 Seconds")
        progress.record("cached", 83, 100, 2, 20)
        self.assertEqual(callback.call_args.args[0].rate, "1.0 tiles/s")
        progress.record("downloaded", 85, 100, 4, 20)
        self.assertEqual(callback.call_args.args[0].remaining, "00 Hours 00 Minutes 24 Seconds")

    def test_stitching_and_warmup(self):
        clock = Mock(side_effect=[0, 0.1, 2, 3])
        callback = Mock()
        progress = ProgressETA(callback, "rows", clock)
        progress("stitching", 1, 6)
        self.assertEqual(callback.call_args.args[0], "stitching")
        progress("stitching", 2, 6)
        self.assertEqual(callback.call_args.args[0].rate, "1.0 rows/s")
        progress("stitching", 6, 6)
        self.assertEqual(callback.call_args.args[0].remaining, "00 Hours 00 Minutes 00 Seconds")


class CachedTileTests(TempCase):
    def test_counts_only_nonempty_in_bounds_files(self):
        folder = self.root / "1"
        folder.mkdir()
        (folder / "2.png").write_bytes(b"x")
        (folder / "3.png").write_bytes(b"")
        (folder / "4.png").write_bytes(b"x")
        (folder / "2.png.part").write_bytes(b"x")
        self.assertEqual(count_cached_tiles(self.root, TileBounds(1, 2, 2, 3), "png"), 1)
