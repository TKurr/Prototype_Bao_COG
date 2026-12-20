"""Fetch and authenticate files and byte ranges from the mirror."""

import time
from dataclasses import dataclass
from urllib.parse import urlencode
from urllib.request import urlopen

from .bao import VerificationError, run_bao, verify_slice


@dataclass
class Traffic:
    requests: int = 0
    response_body_bytes: int = 0
    verification_ms: float = 0


class Client:
    def __init__(self, base_url, manifest):
        self.url = base_url.rstrip("/")
        self.root = manifest["blake3"]
        self.size = manifest["size"]
        if len(bytes.fromhex(self.root)) != 32 or not isinstance(self.size, int) or self.size <= 0:
            raise ValueError("Invalid publisher manifest")
        self.traffic = Traffic()

    def get(self, path, limit):
        with urlopen(self.url + path, timeout=60) as response:
            body = response.read(limit + 1)
        if len(body) > limit:
            raise VerificationError("Mirror response exceeded the expected size bound")
        self.traffic.requests += 1
        self.traffic.response_body_bytes += len(body)
        return body

    def fetch_span(self, span):
        query = urlencode({"start": span.start, "count": span.size})
        # Bao uses 1 KiB BLAKE3 chunks and 64 bytes per internal node. This
        # generous bound includes boundary chunks and the paths to the root.
        bound = span.size + 2048 + 64 * ((span.size + 1023) // 1024 + 2 * self.size.bit_length())
        proof = self.get(f"/slice?{query}", bound)
        started = time.perf_counter()
        verified = verify_slice(self.root, span, proof)
        self.traffic.verification_ms += (time.perf_counter() - started) * 1000
        return verified

    def fetch_full(self):
        data = self.get("/file", self.size)
        started = time.perf_counter()
        if len(data) != self.size or run_bao("hash", data=data).decode("ascii").strip() != self.root:
            raise VerificationError("Full raster does not match the publisher manifest")
        self.traffic.verification_ms += (time.perf_counter() - started) * 1000
        return data
