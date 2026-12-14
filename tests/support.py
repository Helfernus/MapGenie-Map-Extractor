import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image
import requests

import map_extractor as m


URL = "https://mapgenie.io/game/maps/world"


def make_map(bounds=None, min_zoom=0, max_zoom=1, extension="png", source=URL):
    bounds = bounds or {1: m.TileBounds(0, 1, 0, 1)}
    tile_set = m.TileSetInfo(0, "Atlas", f"game/world/{{z}}/{{x}}/{{y}}.{extension}",
                             extension, min_zoom, max_zoom, bounds, {})
    return m.MapInfo("game", "world", "World", 10, "https://tiles.mapgenie.io", [tile_set], source)


def image_bytes(color="red", size=(2, 2), format="PNG"):
    stream = io.BytesIO()
    Image.new("RGBA" if format == "PNG" else "RGB", size, color).save(stream, format=format)
    return stream.getvalue()


def response(body=b"", status=200, content_type="image/png", url=URL):
    r = requests.Response()
    r.status_code, r.url, r.encoding = status, url, "utf-8"
    if isinstance(body, (dict, list)):
        body, content_type = json.dumps(body), "application/json"
    r._content = body.encode() if isinstance(body, str) else body
    r.headers["content-type"] = content_type
    return r


def probe(status=200, is_image=True, content_type="image/png", body_preview=""):
    return dict(status=status, is_image=is_image, content_type=content_type, body_preview=body_preview)


class TempCase(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.info = make_map()
        self.ts = self.info.tile_sets[0]

    def tile(self, x, y, data=None, zoom=1):
        path = self.root / "tiles" / "tileset_0" / str(zoom) / str(x) / f"{y}.{self.ts.extension}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(image_bytes() if data is None else data)
        return path
