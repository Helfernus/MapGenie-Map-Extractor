# Windows release guide

This guide builds and validates a Windows package from the current source. It does not publish anything automatically. Existing v1.0 and v1.1 files in `release/` are historical artifacts and do not include subsequent source fixes.

## 1. Prepare a release version and isolated environment

Review `git status` and the source changes first. Before publishing a new version, update `APP_VERSION` in `map_extractor.py` and the changelog in `README.md`; use that same version in the release title, tag and archive name. Preserve historical release artifacts.

Use a supported Python version (3.11+; test Python 3.14 for the current Windows build). In PowerShell, from the repository root:

```powershell
py -3.14 -m venv .venv-build
.\.venv-build\Scripts\python.exe -m pip install -r requirements-dev.txt pyinstaller
.\.venv-build\Scripts\python.exe -m unittest discover -s tests -v
.\.venv-build\Scripts\python.exe -m coverage run -m unittest discover -s tests
.\.venv-build\Scripts\python.exe -m coverage report -m
.\.venv-build\Scripts\python.exe map_extractor.py --version
```

Stop if installation or tests fail. The runtime dependency ranges are not a lockfile; retain the exact build environment alongside the package for reproducibility:

```powershell
.\.venv-build\Scripts\python.exe -m pip freeze | Set-Content -Encoding utf8 build-requirements.txt
```

## 2. Validate source against the live service

Offline tests exercise behavior with controlled responses. They cannot establish current MapGenie/CDN availability. Run live checks on both a personal connection and a corporate connection when available:

```powershell
.\.venv-build\Scripts\python.exe map_extractor.py "https://mapgenie.io/grand-theft-auto-3/maps/liberty-city" --inspect --transport auto --tls-status
.\.venv-build\Scripts\python.exe map_extractor.py "https://mapgenie.io/grand-theft-auto-3/maps/liberty-city" --inspect --transport chrome
.\.venv-build\Scripts\python.exe map_extractor.py "https://rdr2map.com/" --inspect --transport chrome
```

Use reported bounds and a supported zoom for a small extraction or `--probe-tile`. Do not hard-code an old RDR2 maximum zoom as a release expectation. Confirm all expected layers are present and returned tiles are images.

## 3. Build CLI and GUI

Start with PyInstaller `--onedir`, which makes native-library issues easier to diagnose. The following commands use separate output directories and collect `curl_cffi` and its native dependencies:

```powershell
.\.venv-build\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --console --name MapExtractorCLI --hidden-import=_cffi_backend --collect-all curl_cffi map_extractor.py
.\.venv-build\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --windowed --name MapExtractor --hidden-import=_cffi_backend --collect-all curl_cffi gui.py
```

Outputs:

```text
dist/
  MapExtractorCLI/
    MapExtractorCLI.exe
    _internal/
  MapExtractor/
    MapExtractor.exe
    _internal/
```

Keep each complete directory together. Moving only an EXE breaks an onedir package. `.spec` files can be committed if they become maintained build configuration; generated build/dist directories are ignored.

## 4. Validate the frozen applications

```powershell
.\dist\MapExtractorCLI\MapExtractorCLI.exe --version
.\dist\MapExtractorCLI\MapExtractorCLI.exe --help
.\dist\MapExtractorCLI\MapExtractorCLI.exe "https://mapgenie.io/grand-theft-auto-3/maps/liberty-city" --inspect --transport chrome --tls-status
.\dist\MapExtractorCLI\MapExtractorCLI.exe "https://rdr2map.com/" --inspect --transport chrome
.\dist\MapExtractor\MapExtractor.exe
```

Check the following manually:

- GUI opens, defaults are correct, and Analyze succeeds.
- `auto`, `chrome`, and explicit `requests` selections reach discovery as documented.
- A small supported-zoom extraction produces a readable PNG and a manifest with no failed tiles.
- A second run reuses cached tiles.
- Disabling stitching downloads only tiles.
- Zoom caps, progress, elapsed time and output-folder opening work.
- An invalid URL or unavailable connection produces useful diagnostics.
- Custom CA settings work on an inspection proxy, if applicable.

Repeat with only the staged package on a clean Windows PC or Windows Sandbox, ideally without Python installed. Verify on the personal-network environment that previously failed. Testing Python source alone does not validate a frozen package.

A one-file build is optional after onedir passes. Replace `--onedir` with `--onefile` and repeat the same checks; one-file packaging changes startup and native-library loading behavior.

## 5. Stage a new archive and checksum

Use a new version directory. These commands refuse to replace an existing staging directory or ZIP:

```powershell
$releaseVersion = & .\.venv-build\Scripts\python.exe -c "from map_extractor import APP_VERSION; print(APP_VERSION)"
$releaseName = "MapGenie-Map-Extractor-v$releaseVersion-Windows-x64"
$releaseStage = Join-Path (Get-Location) "release\$releaseName"
$releaseZip = "$releaseStage.zip"
if ((Test-Path -LiteralPath $releaseStage) -or (Test-Path -LiteralPath $releaseZip)) {
    throw "Release destination already exists. Choose a new version."
}
New-Item -ItemType Directory -Path $releaseStage | Out-Null
Copy-Item -LiteralPath .\dist\MapExtractor -Destination (Join-Path $releaseStage GUI) -Recurse
Copy-Item -LiteralPath .\dist\MapExtractorCLI -Destination (Join-Path $releaseStage CLI) -Recurse
Copy-Item -LiteralPath .\README.md -Destination $releaseStage
Copy-Item -LiteralPath .\build-requirements.txt -Destination $releaseStage
Compress-Archive -Path $releaseStage -DestinationPath $releaseZip
$releaseHash = (Get-FileHash -LiteralPath $releaseZip -Algorithm SHA256).Hash.ToLowerInvariant()
"$releaseHash  $releaseName.zip" | Set-Content -Encoding ascii -LiteralPath "$releaseZip.sha256"
```

Open the ZIP, extract it elsewhere, and repeat a CLI inspection and GUI launch. Keep the checksum with the corresponding ZIP. Newly generated binaries/ZIPs are ignored by Git; upload them as release assets. Previously tracked v1.0 artifacts remain tracked.

## 6. Publish only after review

Review the final diff, version and test results. Create the intended Git commit/tag, then publish a GitHub Release with the portable ZIP, its checksum and release notes. Signing and an installer are optional separate steps; keep signing credentials outside the repository.

Release notes should identify the concrete fixes, supported platform/Python source requirements, known limitations and the distinction between offline tests and live/package checks. After publication, download the uploaded archive, verify its checksum and test it again on a clean machine.
