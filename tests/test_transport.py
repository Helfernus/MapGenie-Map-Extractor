import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

import map_extractor as m
from tests.support import URL, image_bytes, make_map, probe, response
from tests.support import TempCase


class TransportTests(unittest.TestCase):
    def test_tile_url_forms(self):
        info = make_map()
        ts = info.tile_sets[0]
        cases = {
            "game/world/{z}/{x}/{y}.png": "https://tiles.mapgenie.io/games/game/world/2/3/4.png",
            "games/game/{z}/{x}/{y}.png": "https://tiles.mapgenie.io/games/game/2/3/4.png",
            "/games/game/{z}/{x}/{y}.png": "https://tiles.mapgenie.io/games/game/2/3/4.png",
            "https://custom.test/{z}/{x}/{y}.jpg": "https://custom.test/2/3/4.jpg",
            "//custom.test/{z}/{x}/{y}.jpg": "https://custom.test/2/3/4.jpg",
        }
        for pattern, expected in cases.items():
            ts.pattern = pattern
            with self.subTest(pattern=pattern):
                self.assertEqual(m.make_tile_url(info, ts, 2, 3, 4), expected)
        self.assertEqual(m.tiles_root("https://tiles.test/games/"), "https://tiles.test/games")

    def test_transport_resolution_and_missing_dependency(self):
        with patch.object(m, "CURL_CFFI_AVAILABLE", True):
            self.assertEqual(m._resolve_tile_transport(URL), "requests")
            self.assertEqual(m._resolve_tile_transport("https://rdr2map.com"), "chrome")
            self.assertEqual(m._resolve_tile_transport(URL, "chrome"), "chrome")
        with patch.object(m, "CURL_CFFI_AVAILABLE", False):
            with self.assertRaisesRegex(m.MapGenieError, "setup_windows.bat"):
                m._resolve_tile_transport(URL, "chrome")
        with self.assertRaises(m.MapGenieError):
            m._resolve_tile_transport(URL, "bad")
        with self.assertRaises(m.MapGenieError):
            m.MapGenieClient(transport="bad")

    def test_referer_origin_and_fetch_headers(self):
        url = "https://rdr2map.com/?foo=bar#marker"
        headers = m._tile_headers(url)
        self.assertEqual(headers["Referer"], "https://rdr2map.com/?foo=bar")
        self.assertEqual(headers["Origin"], "https://rdr2map.com")
        self.assertEqual(headers["Sec-Fetch-Site"], "cross-site")
        self.assertIn("User-Agent", headers)
        self.assertNotIn("User-Agent", m._tile_headers(url, True))
        canonical = m._tile_headers(URL)
        self.assertEqual(canonical["Sec-Fetch-Site"], "same-site")
        self.assertNotIn("Origin", canonical)
        self.assertNotIn("Referer", m._tile_headers(""))
        self.assertEqual(m._browser_origin("invalid"), "")
        self.assertEqual(m._browser_referer("invalid"), "invalid")
        self.assertFalse(m._is_mapgenie_host("mapgenie.io.evil.test"))
        self.assertTrue(m._is_mapgenie_host("tiles.mapgenie.io"))

    def test_thread_sessions_are_reused_only_for_matching_settings(self):
        with patch.object(m._thread_session, "local", threading.local(), create=True), patch.object(m.requests, "Session") as factory:
            first = m._thread_session(True, URL, "requests")
            self.assertIs(m._thread_session(True, URL, "requests"), first)
            self.assertEqual(factory.call_count, 1)
            m._thread_session(False, URL, "requests")
            self.assertEqual(factory.call_count, 2)

    def test_chrome_session_configuration_and_ca(self):
        factory = Mock()
        with patch.object(m._thread_session, "local", threading.local(), create=True), patch.multiple(
            m, CURL_CFFI_AVAILABLE=True, CurlOpt=SimpleNamespace(CAINFO=1), curl_requests=SimpleNamespace(Session=factory)
        ):
            m._thread_session("ca.pem", "https://rdr2map.com/", "chrome")
            self.assertEqual(factory.call_args.kwargs["curl_options"], {1: "ca.pem"})
            self.assertIs(factory.call_args.kwargs["verify"], True)
            self.assertEqual(factory.call_args.kwargs["impersonate"], "chrome")
            self.assertEqual(m._curl_verify_settings(False), (False, {}))

    def test_probe_reports_images_and_error_bodies(self):
        info = make_map()
        session = Mock()
        for data, status, expected in [(image_bytes(), 200, True), ("blocked", 403, False)]:
            session.get.return_value = response(data, status)
            with patch.object(m, "_thread_session", return_value=session):
                result = m.probe_tile(info, info.tile_sets[0], 1, 0, 0)
            self.assertEqual(result["is_image"], expected)
            self.assertEqual(result["status"], status)
            self.assertEqual(result["body_preview"], "" if expected else "blocked")
        session.get.side_effect = requests.Timeout("offline")
        with patch.object(m, "_thread_session", return_value=session), self.assertRaisesRegex(m.MapGenieError, "Tile probe failed"):
            m.probe_tile(info, info.tile_sets[0], 1, 0, 0)

    def test_image_signatures(self):
        for data in [image_bytes(), image_bytes(format="JPEG"), b"RIFF0000WEBPpayload"]:
            self.assertTrue(m._looks_like_image(data))
        for data in [b"", b"RIFF0000WAVE", b"<html>"]:
            self.assertFalse(m._looks_like_image(data))

    def test_storage_denial_is_distinct_from_waf_denial(self):
        xml = "<Error><Code>AccessDenied</Code></Error>"
        self.assertTrue(m._storage_access_denied(403, "application/xml", xml))
        for status, content_type, body in [(403, "text/html", xml), (401, "application/xml", xml), (403, "application/xml", "forbidden")]:
            self.assertFalse(m._storage_access_denied(status, content_type, body))

    def test_tls_status_and_insecure_setting(self):
        with patch.multiple(m, SYSTEM_TRUST_ENABLED=False, SYSTEM_TRUST_ERROR="unavailable"):
            self.assertIn("unavailable", m.MapGenieClient.tls_status())
        with patch.multiple(m, SYSTEM_TRUST_ENABLED=True, SYSTEM_TRUST_BACKEND="test roots"):
            self.assertIn("test roots", m.MapGenieClient.tls_status())
        with patch.object(m.urllib3, "disable_warnings") as disable:
            client = m.MapGenieClient(verify=False)
            self.addCleanup(client.session.close)
            self.assertIs(client.session.verify, False)
            disable.assert_called_once()


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.info = make_map()
        self.ts = self.info.tile_sets[0]

    def test_highest_zoom_and_cap(self):
        with patch.object(m, "probe_tile", return_value=probe()) as fetch:
            zoom, diagnostics = m.find_highest_downloadable_zoom(self.info, self.ts)
            self.assertEqual(zoom, 1)
            self.assertTrue(diagnostics[0]["accessible"])
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(m.find_highest_downloadable_zoom(self.info, self.ts, max_zoom=0)[0], 0)
        with self.assertRaisesRegex(m.MapGenieError, "below"):
            m.find_highest_downloadable_zoom(self.info, self.ts, max_zoom=-1)

    def test_missing_top_level_falls_back(self):
        for missing in [probe(404, False), probe(403, False, "application/xml", "<Code>AccessDenied</Code>")]:
            progress = Mock()
            with patch.object(m, "probe_tile", side_effect=lambda info, ts, z, *args: missing if z == 1 else probe()):
                zoom, levels = m.find_highest_downloadable_zoom(self.info, self.ts, progress=progress)
            self.assertEqual(zoom, 0)
            self.assertEqual([row["zoom"] for row in levels], [1, 0])
            self.assertIn("using highest downloadable", progress.call_args.args[0])

    def test_auth_rate_limit_and_server_errors_do_not_downgrade(self):
        for status in [401, 403, 429, 500, 503]:
            with self.subTest(status=status), patch.object(m, "probe_tile", return_value=probe(status, False)) as fetch:
                with self.assertRaises(m.MapGenieError):
                    m.find_highest_downloadable_zoom(self.info, self.ts)
                self.assertEqual(fetch.call_count, 1)

    def test_all_transport_errors_stop_and_partial_errors_allow_success(self):
        with patch.object(m, "probe_tile", side_effect=m.MapGenieError("offline")):
            with self.assertRaisesRegex(m.MapGenieError, "all probes failed"):
                m.find_highest_downloadable_zoom(self.info, self.ts)
        with patch.object(m, "probe_tile", side_effect=[m.MapGenieError("temporary"), probe()]):
            self.assertEqual(m.find_highest_downloadable_zoom(self.info, self.ts)[0], 1)

    def test_no_images_reports_checked_zooms(self):
        with patch.object(m, "probe_tile", return_value=probe(200, False)):
            with self.assertRaisesRegex(m.MapGenieError, "No downloadable zoom.*z1=.*z0="):
                m.find_highest_downloadable_zoom(self.info, self.ts)

    def test_probe_points_remain_in_bounds_and_deduplicate(self):
        self.assertEqual(m._probe_points(m.TileBounds(4, 4, 8, 8)), [(4, 8)])
        bounds = m.TileBounds(-4, 7, 10, 20)
        points = m._probe_points(bounds, 9)
        self.assertEqual(len(points), len(set(points)))
        self.assertTrue(all(-4 <= x <= 7 and 10 <= y <= 20 for x, y in points))


class PacerTests(unittest.TestCase):
    def test_spacing_uses_monotonic_clock(self):
        now = [100.0]
        with patch.object(m.time, "monotonic", side_effect=lambda: now[0]), patch.object(m.time, "sleep", side_effect=lambda value: now.__setitem__(0, now[0] + value)):
            pacer = m.RequestPacer(0.25)
            pacer.wait()
            pacer.wait()
            self.assertEqual(now[0], 100.25)

    def test_shared_cooldown_and_retry_after_cap(self):
        with patch.object(m.time, "monotonic", return_value=100):
            pacer = m.RequestPacer(0.1)
            self.assertEqual(pacer.penalize(429, "999"), 300)
            self.assertEqual(pacer.penalize(429), 300)
            self.assertEqual(pacer.strikes, 1)
            self.assertGreater(pacer.request_delay, 0.1)

    def test_cooldown_backoff_and_invalid_retry_after(self):
        for value in [None, "invalid", ""]:
            self.assertIsNone(m.RequestPacer._retry_after_seconds(value))
        self.assertEqual(m.RequestPacer._retry_after_seconds("-2"), 0)
        with patch.object(m.time, "monotonic", side_effect=[0, 20]):
            pacer = m.RequestPacer()
            self.assertEqual(pacer.penalize(403), 12)
            self.assertEqual(pacer.penalize(403), 24)


class SystemTrustTests(TempCase):
    def test_windows_bundle_merges_and_deduplicates_roots(self):
        certifi_file = self.root / "certifi.pem"
        certifi_file.write_text("CERTIFI ROOT\n", encoding="ascii")
        fake_os = SimpleNamespace(name="nt", getpid=lambda: 12345)
        fake_ssl = SimpleNamespace(
            enum_certificates=lambda store: [(b"der", "x509_asn", True), (b"ignored", "pkcs_7_asn", True)],
            DER_cert_to_PEM_cert=lambda der: "WINDOWS ROOT\n",
        )
        with patch.object(m, "os", fake_os), patch.object(m, "ssl", fake_ssl), patch.object(
            m.certifi, "where", return_value=str(certifi_file)
        ), patch.object(m.tempfile, "gettempdir", return_value=str(self.root)):
            path = m._build_windows_system_ca_bundle()
        self.assertIn("CERTIFI ROOT", path.read_text())
        self.assertEqual(path.read_text().count("WINDOWS ROOT"), 1)

    def test_non_windows_empty_store_and_store_failure(self):
        with patch.object(m, "os", SimpleNamespace(name="posix")):
            self.assertIsNone(m._build_windows_system_ca_bundle())
        fake_ssl = SimpleNamespace(enum_certificates=Mock(return_value=[]))
        with patch.object(m, "os", SimpleNamespace(name="nt")), patch.object(m, "ssl", fake_ssl):
            self.assertIsNone(m._build_windows_system_ca_bundle())
            fake_ssl.enum_certificates.side_effect = OSError("unavailable")
            self.assertIsNone(m._build_windows_system_ca_bundle())
