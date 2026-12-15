import io
import json
import random
import struct
import zlib
from concurrent.futures import Future
from unittest.mock import Mock, patch

from PIL import Image
import requests

import map_extractor as m
from tests.support import TempCase, image_bytes, make_map, response


class DownloadTests(TempCase):
    def download(self, session, **kwargs):
        with patch.object(m, "find_highest_downloadable_zoom", return_value=(1, [{"zoom": 1}])), patch.object(
            m, "_thread_session", return_value=session
        ), patch.object(m.RequestPacer, "wait"), patch.object(m.time, "sleep"):
            return m.download_highest_zoom(self.info, self.ts, self.root, concurrency=1, **kwargs)

    def test_cache_missing_storage_holes_and_manifest(self):
        self.tile(0, 0)
        payload = image_bytes("blue")
        replies = [response(status=404), response("<Code>AccessDenied</Code>", 403, "application/xml"), response(payload)]
        session = Mock(get=Mock(side_effect=replies))
        progress = Mock()
        manifest = self.download(session, progress=progress)
        self.assertEqual(manifest["download"], dict(downloaded=1, cached=1, missing=2, failed=0, rate_limited=0, total=4))
        self.assertEqual((self.root / "tiles/tileset_0/1/1/1.png").read_bytes(), payload)
        self.assertFalse(list(self.root.rglob("*.part")))
        self.assertEqual(json.loads((self.root / "tileset_0_z1_manifest.json").read_text()), manifest)
        self.assertEqual(progress.call_args.args[1:], (4, 4))

    def test_empty_cache_file_is_redownloaded(self):
        self.tile(0, 0, b"")
        session = Mock(get=Mock(return_value=response(image_bytes())))
        self.assertEqual(self.download(session)["download"]["downloaded"], 4)

    def test_rate_limit_retries_then_succeeds(self):
        self.ts.bounds = {1: m.TileBounds(0, 0, 0, 0)}
        limited = response("slow down", 429)
        limited.headers["Retry-After"] = "2"
        session = Mock(get=Mock(side_effect=[limited, response(image_bytes())]))
        with patch.object(m.RequestPacer, "penalize", return_value=2) as penalize:
            manifest = self.download(session, retries=2, progress=Mock())
        self.assertEqual(manifest["download"]["rate_limited"], 1)
        self.assertEqual(manifest["download"]["downloaded"], 1)
        penalize.assert_called_once_with(429, "2")

    def test_network_server_and_non_image_failures_retry(self):
        self.ts.bounds = {1: m.TileBounds(0, 0, 0, 0)}
        for failure in [requests.Timeout("offline"), response(status=500), response("<html>challenge</html>")]:
            with self.subTest(failure=failure):
                session = Mock(get=Mock(side_effect=[failure, response(image_bytes())]))
                manifest = self.download(session, retries=2)
                self.assertEqual(manifest["download"]["downloaded"], 1)
                self.assertEqual(session.get.call_count, 2)
                (self.root / "tiles/tileset_0/1/0/0.png").unlink()

    def test_exhausted_attempts_are_recorded_and_no_bad_tile_is_saved(self):
        session = Mock(get=Mock(return_value=response("not an image")))
        manifest = self.download(session, retries=2)
        self.assertEqual(manifest["download"]["failed"], 4)
        self.assertEqual(session.get.call_count, 8)
        self.assertFalse(list((self.root / "tiles").rglob("*.png")))

    def test_write_failure_is_reported_in_manifest(self):
        session = Mock(get=Mock(return_value=response(image_bytes())))
        with patch.object(m.Path, "write_bytes", side_effect=OSError("disk full")):
            manifest = self.download(session, retries=1)
        self.assertEqual(manifest["download"]["failed"], 4)

    def test_pending_work_is_bounded_for_large_grids(self):
        self.ts.bounds = {1: m.TileBounds(0, 99, 0, 0)}
        pending_counts = []

        class ImmediatePool:
            def __init__(self, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def submit(self, fn, job):
                future = Future()
                future.set_result(fn(job))
                return future

        def complete_one(pending, **kwargs):
            pending_counts.append(len(pending))
            first = next(iter(pending))
            return {first}, pending - {first}

        with patch.object(m, "ThreadPoolExecutor", ImmediatePool), patch.object(m, "wait", side_effect=complete_one):
            manifest = self.download(Mock(get=Mock(return_value=response(status=404))))
        self.assertEqual(manifest["download"]["missing"], 100)
        self.assertLessEqual(max(pending_counts), 4)

    def test_selected_zoom_and_fallback_are_written(self):
        with patch.object(m, "find_highest_downloadable_zoom", return_value=(0, [{"zoom": 1}, {"zoom": 0}])), patch.object(
            m, "_thread_session", return_value=Mock(get=Mock(return_value=response(image_bytes())))
        ), patch.object(m.RequestPacer, "wait"):
            manifest = m.download_highest_zoom(self.info, self.ts, self.root)
        self.assertEqual(manifest["tile_set"]["selected_zoom"], 0)
        self.assertTrue(manifest["tile_set"]["zoom_fallback_used"])
        self.assertTrue((self.root / "tiles/tileset_0/0/0/0.png").exists())


class StitchTests(TempCase):
    def test_png_pixels_orientation_alpha_and_holes(self):
        self.tile(0, 0, image_bytes((255, 0, 0, 128)))
        self.tile(1, 0, image_bytes("blue"))
        self.tile(0, 1, image_bytes("green"))
        progress = Mock()
        path = m.stitch_to_png(self.info, self.ts, self.root, progress=progress)
        self.assertEqual(path.name, "world__tileset-0__z1.png")
        with Image.open(path) as result:
            result.load()
            self.assertEqual(result.size, (4, 4))
            self.assertEqual(result.mode, "RGBA")
            self.assertEqual(result.getpixel((0, 0)), (255, 0, 0, 128))
            self.assertEqual(result.getpixel((3, 0)), (0, 0, 255, 255))
            self.assertEqual(result.getpixel((0, 3)), (0, 128, 0, 255))
            self.assertEqual(result.getpixel((3, 3)), (0, 0, 0, 0))
        self.assertEqual(progress.call_args.args, ("stitching", 2, 2))

    def test_resize_corrupt_tile_and_custom_output(self):
        self.tile(0, 0)
        self.tile(1, 0, image_bytes("blue", size=(1, 1)))
        self.tile(0, 1, b"broken")
        target = self.root / "custom/result.png"
        self.assertEqual(m.stitch_to_png(self.info, self.ts, self.root, output_file=target), target)
        with Image.open(target) as image:
            self.assertEqual(image.getpixel((3, 0)), (0, 0, 255, 255))
            self.assertEqual(image.getpixel((0, 3)), (0, 0, 0, 0))

    def test_jpeg_tiles_and_nonzero_bounds(self):
        self.info = make_map({1: m.TileBounds(5, 5, 7, 7)}, extension="jpg")
        self.ts = self.info.tile_sets[0]
        self.tile(5, 7, image_bytes("white", format="JPEG"))
        with Image.open(m.stitch_to_png(self.info, self.ts, self.root)) as image:
            self.assertEqual(image.size, (2, 2))
            self.assertEqual(image.getpixel((0, 0)), (255, 255, 255, 255))

    def test_empty_directory_and_corrupt_first_tile_fail(self):
        with self.assertRaisesRegex(m.MapGenieError, "No downloaded tiles"):
            m.stitch_to_png(self.info, self.ts, self.root)
        self.tile(0, 0, b"broken")
        with self.assertRaises(OSError):
            m.stitch_to_png(self.info, self.ts, self.root)

    def test_explicit_zoom_and_filename_sanitization(self):
        self.info.map_slug = "some map!"
        self.tile(0, 0, zoom=0)
        path = m.stitch_to_png(self.info, self.ts, self.root, zoom=0)
        self.assertEqual(path.name, "some_map__tileset-0__z0.png")

    def test_png_chunk_length_and_crc(self):
        stream = io.BytesIO()
        m._png_chunk(stream, b"IDAT", b"test payload")
        data = stream.getvalue()
        self.assertEqual(struct.unpack(">I", data[:4])[0], 12)
        self.assertEqual(data[4:8], b"IDAT")
        self.assertEqual(struct.unpack(">I", data[-4:])[0], zlib.crc32(data[4:-4]))

    def test_large_png_flushes_multiple_chunks_without_pixel_loss(self):
        self.ts.bounds = {1: m.TileBounds(0, 0, 0, 0)}
        pixels = random.Random(42).randbytes(600 * 600 * 4)
        image = Image.frombytes("RGBA", (600, 600), pixels)
        stream = io.BytesIO()
        image.save(stream, format="PNG")
        self.tile(0, 0, stream.getvalue())
        path = m.stitch_to_png(self.info, self.ts, self.root)
        with Image.open(path) as result:
            self.assertEqual(result.tobytes(), pixels)
        data, offset, idat_chunks = path.read_bytes(), 8, 0
        while offset < len(data):
            length = struct.unpack(">I", data[offset:offset + 4])[0]
            if data[offset + 4:offset + 8] == b"IDAT":
                idat_chunks += 1
                self.assertLessEqual(length, 1 << 20)
            offset += length + 12
        self.assertGreaterEqual(idat_chunks, 2)


class ProcessTests(TempCase):
    def test_real_download_stitch_pipeline_writes_metadata(self):
        client = Mock(verify=True, inspect_map=Mock(return_value=self.info))
        with patch.object(m, "probe_tile", return_value={"status": 200, "is_image": True}), patch.object(
            m, "_thread_session", return_value=Mock(get=Mock(return_value=response(image_bytes())))):
            paths = m.process_map(client, self.info.source_url, self.root, 2, True, None, progress=Mock(), request_delay=0)
        self.assertEqual(len(paths), 1)
        with Image.open(paths[0]) as image:
            self.assertEqual(image.size, (4, 4))
        metadata = json.loads((self.root / "game/world/map_info.json").read_text())
        self.assertEqual(metadata["map_slug"], "world")

    def test_failed_download_stops_before_stitch_and_keeps_manifest(self):
        client = Mock(verify=True, inspect_map=Mock(return_value=self.info))
        with patch.object(m, "probe_tile", return_value={"status": 200, "is_image": True}), patch.object(
            m, "_thread_session", return_value=Mock(get=Mock(return_value=response("bad")))
        ), patch.object(m.time, "sleep"), patch.object(m, "stitch_to_png") as stitch:
            with self.assertRaisesRegex(m.MapGenieError, "4 tile.*failed"):
                m.process_map(client, self.info.source_url, self.root, 2, True, None, retries=1, request_delay=0)
        stitch.assert_not_called()
        self.assertTrue((self.root / "game/world/tileset_0_z1_manifest.json").exists())

    def test_layer_selection_no_stitch_and_invalid_index(self):
        second = make_map().tile_sets[0]
        second.index = 1
        self.info.tile_sets.append(second)
        client = Mock(verify=True, inspect_map=Mock(return_value=self.info))
        manifest = {"tile_set": {"selected_zoom": 0}, "download": {"failed": 0}}
        with patch.object(m, "download_highest_zoom", return_value=manifest) as download, patch.object(m, "stitch_to_png") as stitch:
            self.assertEqual(m.process_map(client, self.info.source_url, self.root, 1, stitch=False, selected_tileset=1), [])
            self.assertIs(download.call_args.args[1], second)
            stitch.assert_not_called()
            with self.assertRaises(m.MapGenieError):
                m.process_map(client, self.info.source_url, self.root, 1, True, selected_tileset=9)
