import json
import unittest
from unittest.mock import patch

import map_extractor as m
from tests.support import URL, make_map, response


class ParsingTests(unittest.TestCase):
    def test_url_parsing(self):
        cases = {
            URL: ("game", "world"),
            URL + "/?foo=1#bar": ("game", "world"),
            "https://rdr2map.com/": ("rdr2", "world"),
            "https://www.rdr2map.com/": ("rdr2", "world"),
            "https://example.com/Some Map": ("example", "some-map"),
            "https://example.com": ("example", "world"),
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(m.MapGenieClient.parse_map_url(url), expected)

    def test_invalid_urls(self):
        for url in ["", "mapgenie.io/game/maps/world", "file:///tmp/map", "https:///missing"]:
            for parser in [m.MapGenieClient.parse_map_url, m.MapGenieClient.source_host]:
                with self.subTest(url=url, parser=parser), self.assertRaises(m.MapGenieError):
                    parser(url)

    def test_embedded_json_variants_and_escaped_braces(self):
        payload = {"a": [{"text": 'braces } ] and escaped quote " and slash \\'}]}
        for prefix in ["window.mapData", "window['mapData']", 'window["mapData"]', "const mapData", "let mapData", "var mapData"]:
            with self.subTest(prefix=prefix):
                html = f"<script>{prefix} = \n{json.dumps(payload)};</script>"
                self.assertEqual(m.MapGenieClient._extract_named_json(html, "window.mapData"), payload)

    def test_embedded_arrays(self):
        self.assertEqual(m.MapGenieClient._extract_assigned_json('x = [1, {"a": [2]}];', "x = "), [1, {"a": [2]}])

    def test_invalid_assignments_do_not_borrow_later_objects(self):
        for html in ["no assignment", "x = ", "x = null; other = {};", "x = {bad}", 'x = {"a": 1']:
            with self.subTest(html=html), self.assertRaises(m.MapGenieError):
                m.MapGenieClient._extract_assigned_json(html, "x = ")
        with self.assertRaises(m.MapGenieError):
            m.MapGenieClient._extract_named_json("nothing", "window.mapData")

    def test_tile_pattern_aliases(self):
        for key in ["pattern", "url", "tile_url", "tileUrl"]:
            self.assertEqual(m.MapGenieClient._tile_pattern({key: "a.png"}), "a.png")
        self.assertEqual(m.MapGenieClient._tile_pattern({"tiles": ["a.png"]}), "a.png")
        self.assertIsNone(m.MapGenieClient._tile_pattern({"tiles": []}))

    def test_extension_inference(self):
        for pattern, raw, expected in [
            ("game/{z}/{x}/{y}.jpg", {}, "jpg"),
            ("https://tiles.test/{y}.WEBP?key=1", {}, "webp"),
            ("/{y}.jpeg?x=1", {}, "jpeg"),
            ("/{y}", {}, "png"),
            ("/{y}.jpg", {"extension": ".PNG"}, "png"),
            ("/{y}", {"ext": "webp"}, "webp"),
        ]:
            with self.subTest(pattern=pattern, raw=raw):
                self.assertEqual(m.MapGenieClient._extension_from_pattern(pattern, raw), expected)

    def test_bounds_dimensions_and_rescaling(self):
        ts = make_map({2: m.TileBounds(2, 3, 4, 5)}).tile_sets[0]
        self.assertEqual(ts.bounds_for(2).count, 4)
        self.assertEqual(ts.bounds_for(3), m.TileBounds(4, 7, 8, 11))
        self.assertEqual(ts.bounds_for(1), m.TileBounds(1, 1, 2, 2))
        ts.bounds = {}
        with self.assertRaisesRegex(ValueError, "no per-zoom bounds"):
            ts.bounds_for(0)

    def test_reversed_bounds_are_rejected(self):
        for args in [(2, 1, 0, 1), (0, 1, 2, 1)]:
            with self.assertRaises(ValueError):
                m.TileBounds(*args)

    def test_normalise_bounds_ignores_malformed_entries(self):
        item = {"x": {"min": "0", "max": 1}, "y": {"min": 2, "max": 3}}
        self.assertEqual(m.MapGenieClient._normalise_bounds([item, None]), {0: m.TileBounds(0, 1, 2, 3)})
        self.assertEqual(m.MapGenieClient._normalise_bounds({"2": item, "bad": item, "3": {}}), {2: m.TileBounds(0, 1, 2, 3)})
        self.assertEqual(m.MapGenieClient._normalise_bounds(None), {})

    def test_tile_payload_shapes(self):
        row = {"pattern": "a.png"}
        for payload in [{"tile_sets": [None, row]}, {"data": {"tileSets": [row]}}, [{"style": {"config": {"tile_sets": [row]}}}]]:
            with self.subTest(payload=payload):
                rows, container = m.MapGenieClient._find_tile_sets_payload(payload)
                self.assertEqual(rows, [row])
                self.assertIsInstance(container, dict)
        rows, _ = m.MapGenieClient._find_tile_sets_payload({"sources": {"raster": {"tiles": ["a.png"]}, "vector": {}}})
        self.assertEqual(rows[0]["name"], "raster")
        self.assertEqual(rows[0]["pattern"], "a.png")

    def test_recursive_payload_limit(self):
        payload = {"tile_sets": [{"pattern": "a.png"}]}
        for _ in range(12):
            payload = {"data": payload}
        self.assertEqual(m.MapGenieClient._find_tile_sets_payload(payload), ([], {}))
        self.assertEqual(m.MapGenieClient._find_tile_sets_payload(payload, 9), ([], {}))

    def test_tile_set_aliases_and_zoom_validation(self):
        ts = m.MapGenieClient._tile_set_info({"url": "a/{y}.jpg", "label": "Layer", "minZoom": 1, "maxzoom": 2}, 3)
        self.assertEqual((ts.name, ts.index, ts.extension, ts.min_zoom, ts.max_zoom), ("Layer", 3, "jpg", 1, 2))
        self.assertIsNone(m.MapGenieClient._tile_set_info({}, 0))
        for minimum, maximum in [(-1, 2), (2, 1)]:
            with self.assertRaises(m.MapGenieError):
                m.MapGenieClient._tile_set_info({"pattern": "x", "min_zoom": minimum, "max_zoom": maximum}, 0)

    def test_pattern_slugs(self):
        for pattern in ["game/world/{z}/{x}/{y}.png", "/games/game/world/{z}.png", "//tiles.test/games/game/world/{z}.png", r"https:\/\/tiles.test\/games\/game\/world\/{z}.png"]:
            self.assertEqual(m.MapGenieClient._infer_pattern_slugs(pattern), ("game", "world"))
        for pattern in ["{z}/{x}/{y}.png", "x.png"]:
            self.assertEqual(m.MapGenieClient._infer_pattern_slugs(pattern), (None, None))

    def test_tile_base_url_aliases(self):
        for key in ["tiles_base_url", "tilesBaseUrl", "tile_base_url", "tileBaseUrl"]:
            self.assertEqual(m.MapGenieClient._config_tiles_base_url(None, {"config": {key: "https://tiles.test/"}}), "https://tiles.test")
        self.assertIsNone(m.MapGenieClient._config_tiles_base_url({"tiles_base_url": "file:///a"}))

    def test_map_candidate_precedence(self):
        a, b = {"id": 1, "slug": "one"}, {"id": 2, "slug": "two"}
        game = {"maps": [a, b], "default_map_id": 2}
        self.assertIs(m.MapGenieClient._map_candidate(game, "two", 1), a)
        self.assertIs(m.MapGenieClient._map_candidate(game, "one", None), a)
        self.assertIs(m.MapGenieClient._map_candidate(game, None, None), b)
        self.assertIsNone(m.MapGenieClient._map_candidate({"maps": [a, b]}, None, None))
        self.assertIs(m.MapGenieClient._map_candidate({"maps": [a]}, None, None), a)
        self.assertIsNone(m.MapGenieClient._map_candidate(None, None, None))


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        self.client = m.MapGenieClient(transport="requests")
        self.addCleanup(self.client.session.close)

    def test_catalogue_wrappers_cache_and_force(self):
        for wrapper in [None, "data", "games", "results"]:
            self.client._games_cache = None
            body = [{"id": 1}, "ignore"]
            with patch.object(self.client, "_get", return_value=response({wrapper: body} if wrapper else body)) as get:
                self.assertEqual(self.client.fetch_games(), [{"id": 1}])
                self.client.fetch_games()
                self.assertEqual(get.call_count, 1)
                self.client.fetch_games(force=True)
                self.assertEqual(get.call_count, 2)

    def test_invalid_catalogue_and_full_api_diagnostics(self):
        with patch.object(self.client, "_get", return_value=response({"unexpected": True})):
            with self.assertRaises(m.MapGenieError):
                self.client.fetch_games()
        for body in [[], "not-json"]:
            diagnostics = []
            with patch.object(self.client, "_get", return_value=response(body)):
                self.assertIsNone(self.client._fetch_full("maps", 1, diagnostics))
            self.assertTrue(diagnostics)
        with patch.object(self.client, "_get", return_value=response({"id": 1})):
            self.assertEqual(self.client.fetch_game_full(1), {"id": 1})
            self.assertEqual(self.client.fetch_map_full(1), {"id": 1})

    def test_find_game_by_domain_slug_or_map(self):
        a = {"id": 1, "slug": "first", "domain": "a.test", "maps": [{"slug": "world"}]}
        b = {"id": 2, "slug": "second", "domain": "b.test", "maps": [{"slug": "island"}]}
        with patch.object(self.client, "fetch_games", return_value=[a, b]):
            self.assertIs(self.client.find_game("unknown", source_host="www.b.test"), b)
            self.assertIs(self.client.find_game("first"), a)
            self.assertIs(self.client.find_game("unknown", "island"), b)
            self.assertIsNone(self.client.find_game("unknown"))
        b["domain"] = "a.test"
        with patch.object(self.client, "fetch_games", return_value=[a, b]):
            self.assertIs(self.client.find_game("second", source_host="a.test"), b)
            self.assertIs(self.client.find_game("unknown", "island", "a.test"), b)
        b["maps"] = a["maps"]
        with patch.object(self.client, "fetch_games", return_value=[a, b]):
            self.assertIs(self.client.find_game("second-remaster", "world"), b)

    def test_sibling_sort_filter_and_deduplication(self):
        game = {"maps": [{"slug": "late", "order": 2}, {"slug": "early", "order": 1}, {"slug": "off", "enabled": False}, None, {}]}
        with patch.object(self.client, "find_game", return_value=game):
            self.assertEqual([row["slug"] for row in self.client.list_game_maps("game")], ["early", "late"])
            self.assertEqual(self.client.map_urls_for_game(URL), [URL, "https://mapgenie.io/game/maps/early", "https://mapgenie.io/game/maps/late"])
        self.assertEqual(self.client.map_urls_for_game("https://rdr2map.com/"), ["https://rdr2map.com/"])

    def test_sibling_html_fallback_and_failure(self):
        html = '<a href="/game/maps/other">Other</a><a href="/game/maps/world?x=1">World</a>'
        with patch.object(self.client, "list_game_maps", return_value=[]), patch.object(self.client, "_get", return_value=response(html)):
            self.assertEqual(self.client.map_urls_for_game(URL), [URL, "https://mapgenie.io/game/maps/other"])
        with patch.object(self.client, "list_game_maps", return_value=[]), patch.object(self.client, "_get", side_effect=m.MapGenieError("offline")):
            self.assertEqual(self.client.map_urls_for_game(URL), [URL])

    def test_game_fallback_selects_requested_map_not_first_sibling(self):
        sibling = {"id": 11, "slug": "other", "tile_sets": [{"pattern": "wrong/{z}/{x}/{y}.png"}]}
        target = {"id": 10, "slug": "world", "tile_sets": [{"pattern": "game/world/{z}/{x}/{y}.jpg"}]}
        game = {"id": 1, "slug": "game", "maps": [sibling, target]}
        with patch.object(self.client, "_get", return_value=response("<title>Map</title>")), patch.object(
            self.client, "find_game", return_value=game
        ), patch.object(self.client, "_fetch_full", side_effect=[game, None]):
            info = self.client.inspect_map(URL)
        self.assertEqual(info.tile_sets[0].pattern, "game/world/{z}/{x}/{y}.jpg")
        self.assertEqual(info.tile_sets[0].extension, "jpg")
        