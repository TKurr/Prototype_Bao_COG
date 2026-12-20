"""Run one verified-read strategy and report its costs."""

import hashlib
import io
import time
from dataclasses import asdict

from .bao import VerificationError
from .client import Client
from .geotiff import VerifiedMetadataReader, tile_spans
from .ranges import coalesce


def benchmark(base_url, manifest, level, window, max_gap, metadata_block, strategy):
    client = Client(base_url, manifest)
    started = time.perf_counter()
    digest = hashlib.sha256()
    metadata_requests = 0
    metadata_bytes = 0
    if strategy == "full":
        data = client.fetch_full()
        with io.BytesIO(data) as source:
            tiles = tile_spans(source, level, window, client.size)
        for tile in tiles:
            digest.update(data[tile.start:tile.end])
        planned_bytes = client.size
    else:
        with VerifiedMetadataReader(client, metadata_block) as source:
            tiles = tile_spans(source, level, window, client.size)
        metadata_requests = client.traffic.requests
        metadata_bytes = client.traffic.response_body_bytes
        ranges = tiles if strategy == "separate" else coalesce(tiles, max_gap)
        planned_bytes = sum(span.size for span in ranges)
        remaining = iter(tiles)
        tile = next(remaining, None)
        for span in ranges:
            data = client.fetch_span(span)
            while tile is not None and span.start <= tile.start and tile.end <= span.end:
                digest.update(data[tile.start - span.start:tile.end - span.start])
                tile = next(remaining, None)
        if tile is not None:
            raise VerificationError("The requested window was not fully verified")
    return {
        "strategy": strategy,
        "level": level,
        "window": window,
        "tile_ranges": len(tiles),
        "tile_bytes": sum(tile.size for tile in tiles),
        "planned_data_bytes": planned_bytes,
        "metadata_requests": metadata_requests,
        "metadata_response_body_bytes": metadata_bytes,
        **asdict(client.traffic),
        "elapsed_ms": (time.perf_counter() - started) * 1000,
        "verified_tile_sha256": digest.hexdigest(),
    }
