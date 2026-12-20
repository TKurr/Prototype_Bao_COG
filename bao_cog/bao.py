"""Bao CLI integration and publisher-side verification artifacts."""

import json
import os
import shutil
import subprocess


class VerificationError(RuntimeError):
    pass


def run_bao(*args, data=None):
    executable = os.environ.get("BAO_EXE") or shutil.which("bao")
    if not executable:
        raise ValueError("Install bao_bin 0.13.1 or set BAO_EXE to the Bao executable.")
    result = subprocess.run(
        [executable, *map(str, args)], input=data, capture_output=True, check=False
    )
    if result.returncode:
        raise VerificationError(result.stderr.decode(errors="replace").strip() or "Bao failed")
    return result.stdout


def verify_slice(root, span, proof):
    # Use the client's requested offset and length, never values claimed by the mirror.
    verified = run_bao("decode-slice", root, span.start, span.size, data=proof)
    if len(verified) != span.size:
        raise VerificationError("Bao returned fewer bytes than requested")
    return verified


def prepare(raster, outboard, manifest):
    if len({raster.resolve(), outboard.resolve(), manifest.resolve()}) != 3:
        raise ValueError("Raster, outboard, and manifest must have different paths")
    before = raster.stat()
    root = run_bao("hash", raster).decode("ascii").strip()
    run_bao("encode", raster, f"--outboard={outboard}")
    after = raster.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("Raster changed during preparation; rerun with an immutable input")
    manifest.write_text(
        json.dumps({"blake3": root, "size": before.st_size}, indent=2) + "\n",
        encoding="utf-8",
    )
