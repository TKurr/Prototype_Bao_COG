# Evaluating Range Coalescing for Partial Integrity Verification of Cloud-Optimized GeoTIFFs with Bao

This IF4020 prototype compares three ways to read the tiles for an image window: download and verify the whole GeoTIFF, request and verify each tile range separately, or merge nearby ranges and verify each merged response. The client reads TIFF metadata through the same Bao verifier before using it to select tiles. It verifies and fingerprints the original compressed tile bytes; it does not render a map.

The application lives in `bao_cog/`, the integration tests in `tests/`, and the paper workspace is `doc/`.

## Run the prototype

Requires Python 3.12 (tested) and the [Bao CLI](https://github.com/oconnor663/bao). With Rust/Cargo installed:

```powershell
python -m pip install -r requirements.txt
cargo install bao_bin --version 0.13.1 --locked
```

If `bao` is not on `PATH`, set `$env:BAO_EXE` to the executable's full path.

For a real raster, download the [Sentinel-2 B05 band](https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/30/U/WA/2020/7/S2B_30UWA_20200730_0_L2A/B05.tif) from the public [Sentinel-2 COG dataset](https://registry.opendata.aws/sentinel-2-l2a-cogs/).

```powershell
curl.exe --fail --location "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/30/U/WA/2020/7/S2B_30UWA_20200730_0_L2A/B05.tif" --output sentinel-B05.tif
python -m bao_cog prepare sentinel-B05.tif sentinel-B05.bao root.json
python -m bao_cog serve sentinel-B05.tif sentinel-B05.bao --delay-ms 20
```

Treat `prepare` as the publisher step. Keep `root.json` on the trusted client side; the mirror only serves files and proofs. Run the benchmark in another terminal:

```powershell
python -m bao_cog benchmark root.json --level 0 --window 128 128 900 900 --max-gap 16384 --repeat 5
python -m bao_cog benchmark root.json --level 1 --window 128 128 900 900 --max-gap 16384 --repeat 5
python -m unittest -v
```

Level `0` is full resolution; higher levels reference the file's overview images. The window is `X Y WIDTH HEIGHT` in pixels at the selected level. Use `--strategy` to run one method instead of all three. `--max-gap` is the maximum number of intervening bytes that the client is willing to fetch to combine adjacent ranges.

The prototype uses an HTTP `/slice` endpoint that returns a Bao proof together with the requested bytes. A regular COG server that supports HTTP `Range` requests would need a way to serve those proofs.

## Interpreting the output

Each JSON line records one strategy in one trial. With all strategies enabled, their compressed tile fingerprints must match before results are emitted.

- `response_body_bytes` includes actual Bao responses (proofs and boundary-chunk bytes), TIFF metadata requests, and any gap bytes. It excludes HTTP headers.
- `planned_data_bytes` counts the requested raster bytes before Bao framing and excludes metadata in partial modes. Compare it against `tile_bytes` to see how much additional data a merged range requests.
- `elapsed_ms` includes transfer, verification, TIFF metadata parsing, and Bao process startup. `verification_ms` measures the client-side calls to Bao, including process startup.
- Requests are sequential and each strategy starts with an empty metadata cache. `--delay-ms` adds a fixed server-side delay per request; it does not emulate a bandwidth limit or a real WAN. The full-file baseline holds the file in memory. Use these limits when interpreting performance.

The experiment assumes a fixed raster version and an authentic publisher manifest. Verification detects data that does not match that version; it does not prove that the raster is the latest release or that its geospatial measurements are correct.

## Pilot result

Sentinel-2 B05, overview level 2, window `128 128 900 900`, 20 ms fixed delay per request, and three trials per strategy. All strategies verified the same tile bytes.

| Strategy | Requests | Response body bytes | Median elapsed time |
| --- | ---: | ---: | ---: |
| Full download | 1 | 34,646,840 | 221.0 ms |
| Separate tile ranges | 26 | 1,243,216 | 1,818.8 ms |
| Merge contiguous ranges only | 6 | 1,202,096 | 444.8 ms |
| Merge gaps up to 32 KiB | 2 | 1,282,128 | 189.5 ms |

Merging across gaps used 80,032 more response bytes than merging only contiguous ranges, but saved four requests. These timings are specific to this raster, window, and local Bao CLI setup; they do not establish a general speedup.
