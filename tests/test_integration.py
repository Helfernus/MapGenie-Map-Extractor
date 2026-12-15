import contextlib
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from PIL import Image

import map_extractor as m
from tests.support import TempCase, image_bytes


class LocalHTTPTests(TempCase):
    def test_cli_discovery_download_stitch_and_cached_resume_over_real_http(self):
        colors = {(0, 0): "red", (1, 0): "blue", (0, 1): "green", (1, 1): "white"}
        hits = []
        payload = {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                if self.path == "/game/maps/world":
                    data = ("<script>window.mapData = " + json.dumps(payload) + ";</script>").encode()
                    content_type = "text/html"
                elif self.path == "/api/v1/games":
                    data, content_type = b"[]", "application/json"
                elif self.path.startswith("/tiles/1/"):
                    pieces = self.path.split("/")
                    point = int(pieces[-2]), int(pieces[-1].split(".")[0])
                    data, content_type = image_bytes(colors[point]), "image/png"
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        payload.update({"map": {"id": 10, "slug": "world"}, "tile_sets": [{
            "pattern": base + "/tiles/{z}/{x}/{y}.png", "min_zoom": 1, "max_zoom": 1,
            "bounds": {"1": {"x": {"min": 0, "max": 1}, "y": {"min": 0, "max": 1}}},
        }]})
        original_client = m.MapGenieClient

        def client(**kwargs):
            result = original_client(**kwargs)
            result.session.trust_env = False
            self.addCleanup(result.session.close)
            return result

        # The server is loopback-only. Clear proxy selection for the worker sessions, too.
        def worker_session(*args):
            session = m.requests.Session()
            session.trust_env = False
            self.addCleanup(session.close)
            return session

        try:
            with patch.object(m, "DEFAULT_API_BASE_URL", base + "/api/v1"), patch.object(
                m, "MapGenieClient", side_effect=client
            ), patch.object(m, "_thread_session", side_effect=worker_session), contextlib.redirect_stdout(io.StringIO()):
                args = [base + "/game/maps/world", "--output", str(self.root), "--transport", "requests", "--request-delay", "0"]
                self.assertEqual(m.main(args), 0)
                first_tile_hits = sum(path.startswith("/tiles/") for path in hits)
                self.assertEqual(m.main(args), 0)
                self.assertEqual(sum(path.startswith("/tiles/") for path in hits), first_tile_hits + 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

        # A noncanonical page derives the game slug from its absolute tile pattern.
        manifests = list(self.root.rglob("tileset_0_z1_manifest.json"))
        self.assertEqual(len(manifests), 1)
        manifest = json.loads(manifests[0].read_text())
        self.assertEqual(manifest["download"]["cached"], 4)
        with Image.open(next(self.root.rglob("world__tileset-0__z1.png"))) as image:
            self.assertEqual(image.size, (4, 4))
            self.assertEqual(image.getpixel((0, 0)), (255, 0, 0, 255))
            self.assertEqual(image.getpixel((3, 0)), (0, 0, 255, 255))
            self.assertEqual(image.getpixel((0, 3)), (0, 128, 0, 255))
            self.assertEqual(image.getpixel((3, 3)), (255, 255, 255, 255))
