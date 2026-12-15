import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

import gui
import map_extractor as m


URL = "https://mapgenie.io/grand-theft-auto-3/maps/liberty-city"
GAMES = f"{m.DEFAULT_API_BASE_URL}/games"
MAP = {"id": 123, "slug": "liberty-city", "title": "Liberty City"}
CONFIG = {"tile_sets": [{
    "pattern": "grand-theft-auto-3/liberty-city/{z}/{x}/{y}.png",
    "min_zoom": 0, "max_zoom": 1,
    "bounds": {"1": {"x": {"min": 0, "max": 1}, "y": {"min": 0, "max": 1}}},
}]}
PAGE = "<script>window.mapData = " + json.dumps({"map": MAP, **CONFIG}) + ";</script>"
INTERSTITIAL = "<html><title>Just a moment...</title><body>Checking your browser</body></html>"


def response(url, body, status=200):
    result = requests.Response()
    result.status_code = status
    result.url = url
    result.encoding = "utf-8"
    result.headers["content-type"] = "text/html" if isinstance(body, str) else "application/json"
    result._content = (body if isinstance(body, str) else json.dumps(body)).encode()
    return result


def healthy(url, **kwargs):
    # Usable page data must still work when the optional catalogue is unavailable.
    return response(url, PAGE) if url == URL else response(url, INTERSTITIAL, 403)


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.chrome = Mock()
        self.chrome.get.side_effect = healthy
        self.chrome_factory = Mock(return_value=self.chrome)
        self.curl_patch = patch.multiple(
            m, CURL_CFFI_AVAILABLE=True,
            curl_requests=SimpleNamespace(Session=self.chrome_factory),
            CurlOpt=SimpleNamespace(CAINFO="CAINFO"),
        )
        self.curl_patch.start()
        self.addCleanup(self.curl_patch.stop)
        self.client = m.MapGenieClient(verify=True)
        self.client.session.trust_env = False
        self.addCleanup(self.client.session.close)

    def test_healthy_page_needs_no_chrome_even_when_catalogue_is_blocked(self):
        with patch.object(self.client.session, "get", side_effect=healthy):
            info = self.client.inspect_map(URL)
        self.assertEqual(info.map_id, 123)
        self.assertEqual(info.tile_sets[0].bounds_for(1).count, 4)
        self.chrome_factory.assert_not_called()

    def test_http_200_interstitial_and_non_json_api_retry_with_chrome(self):
        with patch.object(self.client.session, "get", side_effect=lambda url, **kw: response(url, INTERSTITIAL)):
            info = self.client.inspect_map(URL)
        self.assertEqual(info.map_id, 123)
        self.assertEqual(self.client.discovery_transport, "chrome")
        self.chrome_factory.assert_called_once()
        self.assertEqual([call.args[0] for call in self.chrome.get.call_args_list], [URL, GAMES])

    def test_failed_lookup_cache_is_cleared_for_retry(self):
        self.client._games_cache = []
        with patch.object(self.client.session, "get", return_value=response(URL, INTERSTITIAL)):
            self.client.inspect_map(URL)
        self.assertIn(GAMES, [call.args[0] for call in self.chrome.get.call_args_list])

    def test_blocked_page_can_still_use_public_api(self):
        game = {"id": 5, "slug": "grand-theft-auto-3", "maps": [MAP]}
        replies = {
            URL: response(URL, INTERSTITIAL, 403),
            GAMES: response(GAMES, [game]),
            f"{GAMES}/5/full": response(f"{GAMES}/5/full", game),
            f"{m.DEFAULT_API_BASE_URL}/maps/123/full": response(URL, CONFIG),
        }
        with patch.object(self.client.session, "get", side_effect=lambda url, **kw: replies[url]):
            info = self.client.inspect_map(URL)
        self.assertEqual(info.map_id, 123)
        self.chrome_factory.assert_not_called()

    def test_explicit_requests_does_not_retry_and_preserves_response_details(self):
        self.client.transport = "requests"
        with patch.object(self.client.session, "get", side_effect=lambda url, **kw: response(url, INTERSTITIAL)):
            with self.assertRaises(m.MapGenieError) as error:
                self.client.inspect_map(URL)
        text = str(error.exception)
        for detail in ["HTTP 200", "Just a moment...", "content-type=text/html", "Games API did not return JSON", GAMES]:
            self.assertIn(detail, text)
        self.chrome_factory.assert_not_called()

    def test_explicit_chrome_uses_chrome_for_page_and_api(self):
        self.client = m.MapGenieClient(verify=True, transport="chrome")
        self.addCleanup(self.client.session.close)
        with patch.object(self.client.session, "get") as plain_get:
            self.assertEqual(self.client.inspect_map(URL).map_id, 123)
        plain_get.assert_not_called()
        self.assertEqual([call.args[0] for call in self.chrome.get.call_args_list], [URL, GAMES])

    def test_both_transports_fail_with_bounded_attempts_and_diagnostics(self):
        self.chrome.get.side_effect = lambda url, **kw: response(url, INTERSTITIAL, 403)
        with patch.object(self.client.session, "get", side_effect=lambda url, **kw: response(url, INTERSTITIAL)) as plain_get:
            with self.assertRaises(m.MapGenieError) as error:
                self.client.inspect_map(URL)
        for detail in ["Requests:", "Chrome:", "HTTP 200", "HTTP 403", "Just a moment...", GAMES]:
            self.assertIn(detail, str(error.exception))
        self.assertEqual(plain_get.call_count, 2)
        self.assertEqual(self.chrome.get.call_count, 2)

    def test_missing_curl_reports_install_and_packaging_guidance(self):
        with patch.object(m, "CURL_CFFI_AVAILABLE", False), patch.object(
            self.client.session, "get", side_effect=lambda url, **kw: response(url, INTERSTITIAL)
        ):
            with self.assertRaises(m.MapGenieError) as error:
                self.client.inspect_map(URL)
        self.assertIn("setup_windows.bat", str(error.exception))
        self.assertIn("packaged EXE", str(error.exception))

    def test_chrome_keeps_effective_ca_proxy_and_timeout(self):
        self.client.discovery_transport = "chrome"
        settings = {"verify": "custom-ca.pem", "proxies": {"https": "http://proxy.invalid:8080"}}
        with patch.object(self.client.session, "merge_environment_settings", return_value=settings):
            self.client._get(URL, timeout=7)
            self.client._get(URL, timeout=8)
        self.chrome_factory.assert_called_once()
        options = self.chrome_factory.call_args.kwargs
        self.assertIs(options["verify"], True)
        self.assertEqual(options["curl_options"], {"CAINFO": "custom-ca.pem"})
        self.assertNotIn("User-Agent", options["headers"])
        self.chrome.get.assert_called_with(URL, timeout=8, proxy="http://proxy.invalid:8080")

    def test_tls_error_is_not_silenced_or_retried_without_verification(self):
        with patch.object(self.client.session, "get", side_effect=requests.exceptions.SSLError("bad certificate")):
            self.client.inspect_map(URL)
        self.assertIs(self.chrome_factory.call_args.kwargs["verify"], True)

    def test_gui_transport_reaches_discovery_with_all_tls_modes(self):
        for insecure, ca in [(False, ""), (True, ""), (False, __file__)]:
            with self.subTest(insecure=insecure, ca=ca):
                window = SimpleNamespace(
                    transport_var=Mock(get=Mock(return_value="chrome")),
                    insecure_var=Mock(get=Mock(return_value=insecure)),
                    ca_var=Mock(get=Mock(return_value=ca)),
                )
                with patch.object(gui, "MapGenieClient") as factory:
                    gui.ExtractorGUI._make_client(window)
                self.assertEqual(factory.call_args.kwargs["transport"], "chrome")

    def test_cli_transport_reaches_discovery(self):
        with patch.object(m, "MapGenieClient") as factory, patch.object(
            m, "describe_map_with_availability", return_value="map details"
        ), patch("builtins.print"):
            self.assertEqual(m.main([URL, "--inspect", "--transport", "chrome"]), 0)
        factory.assert_called_once_with(verify=None, transport="chrome")


if __name__ == "__main__":
    unittest.main()
