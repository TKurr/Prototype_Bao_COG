"""Local HTTP mirror for full rasters and Bao slices."""

import shutil
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .bao import VerificationError, run_bao


def mirror(raster, outboard, port, delay_ms):
    size = raster.stat().st_size

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path not in ("/file", "/slice"):
                self.send_error(404)
                return
            if url.path == "/slice":
                try:
                    query = parse_qs(url.query, strict_parsing=True)
                    start, count = int(query["start"][0]), int(query["count"][0])
                    if start < 0 or count <= 0 or start + count > size:
                        raise ValueError
                except (KeyError, ValueError):
                    self.send_error(400, "Invalid byte range")
                    return
            time.sleep(delay_ms / 1000)
            if url.path == "/file":
                with raster.open("rb") as source:
                    self.begin_response(size)
                    shutil.copyfileobj(source, self.wfile)
            else:
                try:
                    proof = run_bao("slice", start, count, raster, f"--outboard={outboard}")
                except VerificationError:
                    self.send_error(500, "Could not read Bao slice")
                    return
                self.begin_response(len(proof))
                self.wfile.write(proof)

        def begin_response(self, length):
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(length))
            self.end_headers()

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
