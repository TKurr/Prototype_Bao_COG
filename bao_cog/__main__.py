"""Benchmark verified byte-range reads from a local GeoTIFF mirror."""

import argparse
import json
from pathlib import Path

from .bao import VerificationError, prepare
from .benchmark import benchmark
from .mirror import mirror


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    publish = commands.add_parser("prepare")
    publish.add_argument("raster", type=Path)
    publish.add_argument("outboard", type=Path)
    publish.add_argument("manifest", type=Path)

    serve = commands.add_parser("serve")
    serve.add_argument("raster", type=Path)
    serve.add_argument("outboard", type=Path)
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--delay-ms", type=int, default=0)

    measure = commands.add_parser("benchmark")
    measure.add_argument("manifest", type=Path)
    measure.add_argument("--url", default="http://127.0.0.1:8765")
    measure.add_argument("--level", type=int, default=0)
    measure.add_argument("--window", nargs=4, type=int, metavar=("X", "Y", "WIDTH", "HEIGHT"), required=True)
    measure.add_argument("--max-gap", type=int, default=4096)
    measure.add_argument("--metadata-block", type=int, default=4096)
    measure.add_argument("--repeat", type=int, default=1)
    measure.add_argument("--strategy", choices=("all", "full", "separate", "merged"), default="all")
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            prepare(args.raster, args.outboard, args.manifest)
        elif args.command == "serve":
            if args.delay_ms < 0 or not args.outboard.is_file():
                raise ValueError("Supply an existing outboard and a nonnegative delay")
            with mirror(args.raster, args.outboard, args.port, args.delay_ms) as server:
                print(f"Mirror listening at http://127.0.0.1:{server.server_port}", flush=True)
                server.serve_forever()
        else:
            if min(args.metadata_block, args.repeat) <= 0 or args.max_gap < 0:
                raise ValueError("Block size and repeat must be positive; max gap must be nonnegative")
            manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
            strategies = ("full", "separate", "merged") if args.strategy == "all" else (args.strategy,)
            for trial in range(args.repeat):
                offset = trial % len(strategies)
                order = strategies[offset:] + strategies[:offset]
                rows = [
                    benchmark(
                        args.url, manifest, args.level, args.window, args.max_gap,
                        args.metadata_block, strategy,
                    )
                    for strategy in order
                ]
                if len({row["verified_tile_sha256"] for row in rows}) != 1:
                    raise VerificationError("Strategies did not return the same tile bytes")
                for row in rows:
                    print(json.dumps({"trial": trial + 1, "max_gap": args.max_gap, **row}))
    except (OSError, ValueError, KeyError, VerificationError) as error:
        parser.exit(1, f"error: {error}\n")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
