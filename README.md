# MapGenie Map Extractor

Download MapGenie-backed raster tiles, cache them locally, and stitch each layer into a lossless PNG. The extractor probes for the highest downloadable zoom, or a user-specified zoom cap. It supports canonical `mapgenie.io` map URLs and branded MapGenie frontends such as `rdr2map.com`.

## Changelog

### v1.2

- Added a segmented GUI download bar showing progress for each tile set, with completed sets distinguished from the active set.
- Added elapsed time, processing speed, tile-set time remaining, and an estimated time remaining for the full run. Estimates adapt to observed download and stitching speeds and account for cached tiles. They may initially show “Estimating…”.
- Added **Clear / Reset** to clear the completed run display and progress metrics. Reset is unavailable while a run is active.
- Added timestamped run logs for analysis, extraction, and tile probes. The event log and summary capture settings, results, errors, and elapsed time.
- Added **Open assets folder** and **Open run logs** actions after a run. Automatic folder opening now opens the title-specific assets folders.
- Added failed tile coordinates and error details to manifests, and added a [tile-set reference](TILESET_REFERENCE.md) with point-in-time zoom and bounds findings.
- Expanded tests for ETA calculations, run logging, CLI progress, and GUI controls.

### v1.1

- Added stop and resume support using cached tiles, with stopped runs recorded in the manifest.
- Added elapsed extraction time and improved handling of partial downloads.

## Requirements and setup

Use Python 3.11 or newer. The GUI requires Tkinter (included with the standard Windows Python installer; some Linux distributions package it separately). Runtime dependencies are listed in `requirements.txt`.

### Windows

1. Install Python 3.11+ with the Python launcher (`py`) or a working `python` command.
2. Run `setup_windows.bat`. It creates or updates a project-local `.venv`, installs dependencies there, and checks imports.
3. Run `run_gui.bat`. It uses that same `.venv`.

The setup script prefers `py -3`, then falls back to `python`. An existing `.venv` must also use Python 3.11+. To change its Python version, rename the old environment and rerun setup. Use `setup_windows.bat --no-pause` when running unattended.

For CLI commands on Windows, use the environment explicitly:

```powershell
.\.venv\Scripts\python.exe map_extractor.py "https://mapgenie.io/grand-theft-auto-3/maps/liberty-city" --inspect
```

### macOS / Linux

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
sh run_gui.sh
```

`run_gui.sh` uses `.venv/bin/python` when available, otherwise `python3`. Install your distribution's Tk package if needed, or use the CLI.

### Packaged Windows builds

A packaged EXE does not require a separate Python installation. Extract the complete release archive and keep each application’s `_internal` directory beside its EXE. The archived v1.0 and v1.1 builds predate the v1.2 changes. See [the release guide](First-Release-Instructions.md) for building from source.

## GUI workflow

1. Paste a map page URL, such as `https://mapgenie.io/grand-theft-auto-3/maps/liberty-city` or `https://rdr2map.com/`.
2. Choose an output folder.
3. Leave **Max zoom = auto** or enter a maximum zoom level.
4. Leave **Transport = auto** unless diagnosing a problem.
5. Click **Analyze** to discover layers, bounds, advertised zoom, and live tile availability.
6. Click **Download + Stitch** to download and optionally stitch each layer.

Controls:

- **Also discover sibling map pages** expands canonical `mapgenie.io` URLs only. Branded domains keep the supplied URL. All layers on each selected page are processed.
- **Stitch each tile set...** controls PNG creation. Clearing it downloads tiles only.
- **Open folder when done** opens the title-specific assets folder after successful extraction. When processing multiple maps, each title folder opens.
- After a run, **Open assets folder** opens the title folder or folders, and **Open run logs** opens that run’s timestamped log folder. Analysis runs show the log button only.
- **Workers / Delay / Attempts** control concurrency, request spacing in seconds, and total attempts per tile (including the first attempt).
- **Stop** halts after active tile requests finish. Downloaded tiles remain in the output cache; run again with the same URL, output folder, and zoom settings to reuse them and fetch the remaining tiles.
- **Max zoom** caps the level checked. It must be at or above the layer's minimum zoom.
- **Transport** controls discovery and tile requests; see the table below.
- **Custom CA bundle** selects a PEM bundle for HTTPS verification.
- **Disable HTTPS certificate verification** is an explicit diagnostic option, not a fix for a server block or unexpected page.

## CLI

The examples below use `python` to mean the interpreter in your environment: `.\.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on macOS/Linux. Replace `MAP_PAGE_URL` with the map's URL.

```sh
# Inspect configuration and probe live tile availability; no bulk download
python map_extractor.py "MAP_PAGE_URL" --inspect

# Download all layers and stitch PNGs
python map_extractor.py "MAP_PAGE_URL" --output ./output --open-output

# Cap zoom (must be within or above the layer's supported minimum)
python map_extractor.py "MAP_PAGE_URL" --zoom 10

# Download/cache only, or select one layer index
python map_extractor.py "MAP_PAGE_URL" --no-stitch
python map_extractor.py "MAP_PAGE_URL" --tileset 0

# Discover sibling canonical map pages
python map_extractor.py "MAP_PAGE_URL" --all-maps

# Tune workers, spacing and total attempts per tile
python map_extractor.py "MAP_PAGE_URL" --concurrency 2 --request-delay 0.25 --retries 6

# Force a transport for discovery and tiles
python map_extractor.py "MAP_PAGE_URL" --inspect --transport chrome
python map_extractor.py "MAP_PAGE_URL" --inspect --transport requests

# Probe one coordinate: layer index, zoom, x, y (use values from inspection)
python map_extractor.py "MAP_PAGE_URL" --probe-tile 0,10,508,508

# Inspect TLS settings or supply a custom PEM bundle
python map_extractor.py "MAP_PAGE_URL" --inspect --tls-status
python map_extractor.py "MAP_PAGE_URL" --inspect --ca-bundle "path/to/ca.pem"

python map_extractor.py --version
python map_extractor.py --help
```

`--retries` is retained for compatibility; its value is the total attempt count, not additional retries. Defaults are 4 workers, 0.12 seconds between tile requests, and 5 attempts. `--tileset` selects a layer during extraction; inspection describes all layers. `--probe-tile` specifies its own layer index. `--ca-bundle` and `--insecure` are mutually exclusive.

Successful commands exit with 0; handled failures and invalid arguments exit with 2. Failed tile downloads leave a manifest and cached tiles for resuming, and extraction reports failure before stitching that layer. Missing tiles (404 or storage-level XML `AccessDenied` after successful preflight) are recorded as holes, not failed downloads.

## Discovery and transport

| Selection | Page and public API discovery | Tile downloads |
| --- | --- | --- |
| `auto` | Requests first; one Chrome retry if configuration discovery fails | Requests for canonical MapGenie; Chrome for branded frontends |
| `requests` | Requests | Requests |
| `chrome` | Chrome impersonation via `curl_cffi` | Chrome impersonation via `curl_cffi` |

Discovery reads embedded JSON or public catalogue/full-map metadata. The tile host can differ from the page host. Chrome transport supplies browser TLS/HTTP behavior; it does not execute JavaScript or solve interactive challenges.

For each layer the extractor:

1. Resolves a URL template, coordinate bounds, and zoom range.
2. Probes downward from the advertised maximum or configured cap.
3. Downloads the highest level found accessible within that range.
4. Reuses non-empty cached tile files and limits queued download work.
5. Optionally streams a PNG with roughly one horizontal tile row in memory.

Zoom availability can change. For example, a map can advertise levels whose public tile objects are unavailable. XML storage `403 AccessDenied` and missing tiles allow preflight to continue downward; ordinary 401/403/429, server failures, and complete transport failures stop analysis instead of silently downgrading. Do not assume a fixed RDR2 zoom from an old release or example.

## Output and resume

```text
output/
  runs/
    YYYYMMDD-HHMMSS/
      events.jsonl
      summary.json
  <game>/
    <map>/
      map_info.json
      tileset_0_z<zoom>_manifest.json
      <map>__tileset-0__z<zoom>.png
      tiles/
        tileset_0/
          <zoom>/
            <x>/
              <y>.<extension>
```

The GUI and CLI create a run folder for each analysis, extraction, or tile probe. The timestamp uses local time. If a name already exists, the next available second is used. The GUI log and CLI output show the folder path. `events.jsonl` is written as work progresses. `summary.json` records the final status, elapsed time, settings, and events when the run exits. Extraction events include map metadata, tile manifests, and stitched file paths. Analysis events include the map description and availability results. Failed and stopped runs are recorded too. A forcibly terminated process may leave only the event file. Logs contain source URLs and local paths, so review them before sharing.

The manifest records selected and advertised zoom, preflight results, request policy and download counts. A stopped run is marked in the manifest. With a zoom cap, `highest_downloadable_zoom` means the highest accessible zoom at or below that cap. Existing non-empty cached files are reused; rerunning the same URL, output folder, and zoom settings counts cached tiles and fetches the remaining coordinates. Delete an affected cache file to redownload corrupt content. Missing or unreadable tiles encountered during stitching are transparent; the first tile used to establish dimensions must be readable.

* Alt + 192 └
* Alt + 196 ─
* Alt + 195 ├
## Troubleshooting

### Configuration not found on some machines

This means the page and API did not provide configuration the parser could use. It does not mean a corporate certificate is required. Different networks can receive bot checks, consent/login pages, redirects, or other unexpected responses, including HTTP 200 pages. Corporate proxies may change the outbound IP and TLS connection seen by the website.

Current source applies the transport selector to discovery, retries failed automatic discovery with Chrome, and reports HTTP status, final URL, content type, size, HTML title and underlying API errors. Update the source and dependencies, then try `--inspect --transport chrome --tls-status`. If it still fails, include the complete diagnostics and check whether the URL opens in a browser on that machine. Disabling TLS verification does not fix unexpected page content.

### Certificate verification errors

An HTTPS-inspection proxy may present an organization-specific CA. Windows native ROOT/CA certificates are merged with certifi when the optional `truststore` backend is unavailable. `--tls-status` reports the discovery trust backend; Chrome uses curl's trust handling with the selected CA bundle. If required, supply an IT-provided PEM file with `--ca-bundle`. `--insecure` disables verification and should only be used for temporary diagnosis.

### Download failures

Inspect the log and layer manifest. Retry after a rate limit or transient failure clears; successful cached tiles are reused. A successful low-zoom run does not establish availability at higher zooms. Analysis and tile probes require network access even when some tiles are cached.

## Development and tests

Install optional development dependencies into the same environment:

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
python -m coverage run -m unittest discover -s tests
python -m coverage report -m
```

The suite uses synthetic HTTP responses, temporary directories, and generated images. It covers discovery, parsing, transports, zoom selection, pacing, caching/retries, manifests, PNG pixels, CLI behavior, GUI logic, and a local HTTP end-to-end extraction. It does not depend on MapGenie's live availability. Tk variable tests use a Tcl interpreter without opening a window.

Platform-specific launcher tests run on their host OS. The GitHub Actions workflow runs the suite on Windows and Ubuntu with Python 3.11 and 3.14, enforcing at least 90% combined statement/branch coverage.

For a release, also perform the live and packaged GUI checks in [First-Release-Instructions.md](First-Release-Instructions.md). Unit tests cannot establish current CDN access or frozen executable compatibility on another machine.

## Limitations

- MapGenie can change its page/API formats and access rules.
- The extractor requires bounded tile coordinates; it does not crawl an unbounded grid.
- PNG stitching uses bounded row memory, but very wide maps and disk usage can still be large.
- Downloaded artwork remains subject to the source site's terms and applicable rights.
