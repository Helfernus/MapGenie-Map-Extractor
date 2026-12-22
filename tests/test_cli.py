import contextlib
import io
from unittest.mock import Mock, patch

import map_extractor as m
from tests.support import TempCase, URL


class CLITests(TempCase):
    def setUp(self):
        super().setUp()
        self.client = Mock(verify=True, inspect_map=Mock(return_value=self.info))
        self.factory_patch = patch.object(m, "MapGenieClient", return_value=self.client)
        self.factory = self.factory_patch.start()
        self.addCleanup(self.factory_patch.stop)
        self.stdout, self.stderr = io.StringIO(), io.StringIO()

    def invoke(self, *args):
        with contextlib.redirect_stdout(self.stdout), contextlib.redirect_stderr(self.stderr):
            return m.main([URL, *args])

    def test_help_version_and_argument_errors(self):
        for args, expected in [(["--help"], 0), (["--version"], 0), ([], 2), ([URL, "--transport", "invalid"], 2), ([URL, "--ca-bundle", "a", "--insecure"], 2)]:
            with self.subTest(args=args), contextlib.redirect_stdout(self.stdout), contextlib.redirect_stderr(self.stderr):
                with self.assertRaises(SystemExit) as error:
                    m.main(args)
                self.assertEqual(error.exception.code, expected)

    def test_inspection_multiple_maps_and_zoom_transport(self):
        self.client.map_urls_for_game.return_value = [URL, URL + "2"]
        with patch.object(m, "describe_map_with_availability", return_value="details") as describe:
            self.assertEqual(self.invoke("--inspect", "--all-maps", "--zoom", "1", "--transport", "chrome"), 0)
        self.assertEqual(self.client.inspect_map.call_count, 2)
        describe.assert_called_with(self.info, True, "chrome", 1)
        self.factory.assert_called_once_with(verify=None, transport="chrome")

    def test_probe_success_and_failure_exit_codes(self):
        for status, image, code in [(200, True, 0), (403, False, 2), (200, False, 2)]:
            with patch.object(m, "probe_tile", return_value={"status": status, "is_image": image}) as probe:
                self.assertEqual(self.invoke("--probe-tile", "0,1,0,0"), code)
            probe.assert_called_with(self.info, self.info.tile_sets[0], 1, 0, 0, True, "auto")

    def test_invalid_probe_and_unknown_layer(self):
        for value in ["abc", "0,1,2", "99,1,0,0"]:
            with self.subTest(value=value):
                self.assertEqual(self.invoke("--probe-tile", value), 2)

    def test_tls_options_and_missing_ca(self):
        with patch.object(m, "describe_map_with_availability", return_value="details"):
            self.assertEqual(self.invoke("--inspect", "--insecure", "--tls-status"), 0)
            self.assertIs(self.factory.call_args.kwargs["verify"], False)
            ca = self.root / "ca.pem"
            ca.write_text("test CA")
            self.assertEqual(self.invoke("--inspect", "--ca-bundle", str(ca)), 0)
            self.assertEqual(self.factory.call_args.kwargs["verify"], str(ca.resolve()))
            self.assertEqual(self.invoke("--inspect", "--ca-bundle", str(self.root / "missing")), 2)

    def test_extraction_passes_options_and_opens_output(self):
        title = self.root / "game" / "world"
        def extract(*args, **kwargs):
            kwargs["run_log"].record("map", output=title)
            return [title / "map.png"]
        with patch.object(m, "process_map", side_effect=extract) as process, patch.object(m, "open_folder") as open_folder:
            self.assertEqual(self.invoke("--output", str(self.root), "--no-stitch", "--tileset", "0", "--concurrency", "0", "--retries", "0", "--request-delay", "-1", "--open-output"), 0)
        args = process.call_args.args
        self.assertEqual(args[3:6], (1, False, 0))
        self.assertEqual(args[7:10], (1, 0.0, "auto"))
        open_folder.assert_called_once_with(title)
        self.assertIn("Extraction complete", self.stdout.getvalue())

    def test_download_failure_returns_error_and_does_not_open_folder(self):
        with patch.object(m, "process_map", side_effect=m.MapGenieError("failed tiles")), patch.object(m, "open_folder") as opener:
            self.assertEqual(self.invoke("--output", str(self.root), "--open-output"), 2)
        opener.assert_not_called()
        self.assertIn("failed tiles", self.stderr.getvalue())

    def test_open_folder_failure_is_a_warning_after_success(self):
        def extract(*args, **kwargs):
            kwargs["run_log"].record("map", output=self.root / "game" / "world")
            return []
        with patch.object(m, "process_map", side_effect=extract), patch.object(m, "open_folder", side_effect=OSError("not supported")):
            self.assertEqual(self.invoke("--output", str(self.root), "--open-output"), 0)
        self.assertIn("WARNING", self.stderr.getvalue())

    def test_description_handles_missing_bounds_and_fallback(self):
        text = m.describe_map(self.info)
        self.assertIn("tiles=4 (2x2)", text)
        with patch.object(m, "find_highest_downloadable_zoom", return_value=(0, [{"zoom": 1, "accessible": False}, {"zoom": 0, "accessible": True}])):
            self.assertIn("target z1 rejected (z1)", m.describe_map_with_availability(self.info))
        self.info.tile_sets[0].bounds = {}
        self.assertIn("bounds unavailable", m.describe_map(self.info))

    def test_elapsed_time_and_progress(self):
        for value, expected in [(-1, "00:00"), (59, "00:59"), (60, "01:00"), (3661, "1:01:01")]:
            self.assertEqual(m.format_elapsed(value), expected)
        with contextlib.redirect_stdout(self.stdout):
            m._cli_progress("start", 0, 0)
            m._cli_progress("done", 1, 1)
        self.assertIn("100.00%", self.stdout.getvalue())

    def test_platform_folder_openers(self):
        # Resolve a real Path before replacing os.name (which controls Path's class).
        target = self.root.resolve()
        with patch.object(m.os, "name", "nt"), patch.object(m.os, "startfile", create=True) as opener:
            m.open_folder(target)
            opener.assert_called_once_with(target)
        for platform, command in [("darwin", "open"), ("linux", "xdg-open")]:
            with patch.object(m.os, "name", "posix"), patch.object(m.sys, "platform", platform), patch.object(m.subprocess, "Popen") as opener:
                m.open_folder(target)
                opener.assert_called_once_with([command, str(target)])
