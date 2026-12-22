import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

import map_extractor as m
from map_extractor import RunETA, RunSetWork, TileBounds
from tests.support import TempCase, image_bytes, response


class RunETATests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.eta = RunETA(2, lambda: self.now)
        self.eta.sets = [RunSetWork(100, 100), RunSetWork(200, 200)]
        self.eta.stitch = False

    def test_estimates_whole_run_and_current_set(self):
        self.eta.plan_download(TileBounds(0, 9, 0, 9), 0)
        self.now = 5
        self.eta.worked = 50
        tile_set, run = self.eta.remaining()
        self.assertEqual(tile_set, "00 Hours 00 Minutes 05 Seconds")
        # 26 seconds left here plus the projected 31-second second map.
        self.assertEqual(run, "00 Hours 00 Minutes 57 Seconds")

    def test_cached_work_and_selected_zoom(self):
        self.eta.plan_download(TileBounds(0, 1, 0, 1), 4)
        self.assertEqual(self.eta.sets[0], RunSetWork(0, 4))
        self.assertEqual(self.eta.remaining()[0], "00 Hours 00 Minutes 00 Seconds")
        self.assertEqual(self.eta.remaining()[1], "Estimating…")

    def test_stitching_is_included_and_map_history_is_used(self):
        self.eta.stitch = True
        self.eta.completed_maps = [40]
        self.eta.maps = 2
        self.eta.history["download"] = [10, 100]
        self.eta.history["stitch"] = [10, 100]
        self.eta.start_phase("stitch")
        self.eta.worked = 50
        self.now = 5
        tile_set, run = self.eta.remaining()
        self.assertEqual(tile_set, "00 Hours 00 Minutes 05 Seconds")
        self.assertEqual(run, "00 Hours 00 Minutes 46 Seconds")

    def test_unknown_throughput_and_completion(self):
        self.assertEqual(self.eta.remaining(), ("Estimating…", "Estimating…"))
        self.eta.index = len(self.eta.sets)
        self.assertEqual(self.eta.remaining(), ("00 Hours 00 Minutes 00 Seconds",) * 2)


class RunETAIntegrationTests(TempCase):
    def test_segments_follow_set_downloads_and_reset_for_each_map(self):
        self.info.tile_sets.append(replace(self.info.tile_sets[0], index=7))
        client = Mock(verify=True, inspect_map=Mock(return_value=self.info))
        session = Mock(get=Mock(return_value=response(image_bytes())))
        messages = []
        with patch.object(m, "find_highest_downloadable_zoom", return_value=(1, [{"zoom": 1}])), patch.object(
            m, "_thread_session", return_value=session
        ), patch.object(m.RequestPacer, "wait"):
            for _ in range(2):
                m.process_map(client, self.info.source_url, self.root, 1, True, None,
                              lambda message, current, total: messages.append(message), run_eta=RunETA(1))
        self.assertTrue(all(message.tile_set_count == 2 for message in messages))
        self.assertEqual(messages[0].tile_set_fraction, 0)
        completed = [message.tile_set_index for message in messages if str(message).startswith("Downloaded ")]
        self.assertEqual(completed, [0, 1, 0, 1])
        self.assertTrue(all(message.tile_set_fraction == 1 for message in messages if message.tile_set_complete))
        self.assertTrue(any(0 < message.tile_set_fraction < 1 for message in messages))

    def test_download_and_stitch_report_both_estimates(self):
        client = Mock(verify=True, inspect_map=Mock(return_value=self.info))
        session = Mock(get=Mock(return_value=response(image_bytes())))
        eta = RunETA(1)
        messages = []
        with patch.object(m, "find_highest_downloadable_zoom", return_value=(1, [{"zoom": 1}])), patch.object(
            m, "_thread_session", return_value=session
        ), patch.object(m.RequestPacer, "wait"):
            paths = m.process_map(client, self.info.source_url, self.root, 1, True, None,
                                  lambda message, current, total: messages.append(message), run_eta=eta)
        self.assertEqual(len(paths), 1)
        self.assertTrue(all(hasattr(message, "run_remaining") for message in messages))
        self.assertEqual(eta.history["download"][1], 4)
        self.assertEqual(eta.history["stitch"][1], 4)
        self.assertEqual(len(eta.completed_maps), 1)
