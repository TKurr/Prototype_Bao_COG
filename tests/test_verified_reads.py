import json
import tempfile
from pathlib import Path
from threading import Thread
import unittest
from unittest.mock import patch

import numpy as np
import tifffile

from bao_cog.bao import VerificationError, prepare, verify_slice
from bao_cog.benchmark import benchmark
from bao_cog.client import Client
from bao_cog.mirror import mirror
from bao_cog.ranges import Span


class VerifiedReadsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        directory = Path(temp.name)
        raster, outboard, manifest = (directory / name for name in ("map.tif", "outboard", "root.json"))
        pixels = np.arange(128 * 128, dtype=np.uint16).reshape(128, 128)
        tifffile.imwrite(raster, pixels, tile=(32, 32))
        prepare(raster, outboard, manifest)
        cls.manifest = json.loads(manifest.read_text(encoding="utf-8"))
        server = mirror(raster, outboard, 0, 0)
        cls.addClassCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}"

    def read_window(self, strategy):
        return benchmark(self.url, self.manifest, 0, (0, 0, 64, 64), 4096, 1024, strategy)

    def test_merged_and_separate_match_full_download(self):
        full, separate, merged = (self.read_window(mode) for mode in ("full", "separate", "merged"))
        hashes = {result["verified_tile_sha256"] for result in (full, separate, merged)}
        self.assertEqual(len(hashes), 1)
        self.assertEqual(separate["tile_ranges"], 4)
        self.assertLess(merged["requests"], separate["requests"])
        self.assertGreater(merged["planned_data_bytes"], merged["tile_bytes"])

    def test_modified_metadata_fails_before_tiff_parsing(self):
        original_get = Client.get

        def corrupt_metadata(client, path, limit):
            self.assertTrue(path.startswith("/slice?start=0&"))
            proof = original_get(client, path, limit)
            return proof[:-1] + bytes([proof[-1] ^ 1])

        with patch.object(Client, "get", corrupt_metadata):
            with self.assertRaises(VerificationError):
                self.read_window("separate")

    def test_modified_and_wrong_offset_tile_proofs_are_rejected(self):
        client = Client(self.url, self.manifest)
        span = Span(8192, 9216)
        proof = client.get("/slice?start=8192&count=1024", 8192)
        self.assertEqual(len(verify_slice(client.root, span, proof)), span.size)
        with self.assertRaises(VerificationError):
            verify_slice(client.root, span, proof[:-1] + bytes([proof[-1] ^ 1]))
        with self.assertRaises(VerificationError):
            verify_slice(client.root, Span(9216, 10240), proof)


if __name__ == "__main__":
    unittest.main()
