---
name: bambu-panda-home
description: Work on Bambu Panda Home, the self-hosted web app that slices models with the Bambu Studio CLI and sends them to a Bambu Lab printer over the local MQTT/FTPS protocol. Use when adding features, fixing bugs, supporting another printer model, updating the Bambu Studio version, changing the web page or taking new screenshots.
---

# Bambu Panda Home

A small FastAPI app plus a slicer container. People run it with `docker compose up`. Keep that path simple: no
Kubernetes, identity provider or cloud account may be required.

## Map of the code

| Path | Role |
|---|---|
| `app/main.py` | All HTTP routes, job history (`jobs.jsonl`), upload handling, slice job orchestration, optional basic-auth middleware (`APP_PASSWORD`) |
| `app/printer.py` | `BambuPrinter` (MQTT on 8883, implicit FTPS on 990, RTSPS camera on 322) and `MockPrinter` for development and tests |
| `app/threemf.py` | Reads plates, thumbnails and filament usage from a sliced `.gcode.3mf` |
| `app/spools.py` | Remaining-filament estimate per AMS slot; deducts the slicer's usage when a print ends |
| `app/static/index.html` | The entire front end: vanilla JS, three.js vendored under `app/static/vendor/`, no build step |
| `slicer/server.py` | Wraps the Bambu Studio CLI; one slice at a time |
| `slicer/profiles.py` | Flattens the `inherits`/`include` chain of Bambu Studio profiles (the CLI does not) |
| `tools/screenshots.py` | Regenerates `docs/images/*.png` against a demo instance |

The slicer is separate so a heavy slice cannot disturb the printer connection or camera stream.

## Rules for changes

1. **Language:** interface text, API error messages, comments and docs are English.
2. **No personal data:** no IP addresses, serial numbers, access codes, host names or credentials anywhere. Tests use
   `192.0.2.x`. Configuration is through environment variables, documented in `.env.example` and the README table.
3. **Docker first:** `docker-compose.yml` must keep working with only `.env` filled in (or `MOCK_PRINTER=1`).
4. **Security:** the app can start prints. Keep `APP_PASSWORD` basic auth covering every route except `/healthz`, and keep
   the README's security section accurate if you add routes or change defaults.
5. **Tests:** add or update one for behaviour you change. Run `python -m pytest -q -p no:cacheprovider tests` (Python 3.12;
   Python 3.9 fails on the type annotations).
6. **Front end:** every user-visible string lives in `index.html`; escape anything coming from the printer or from file
   names with `esc()` before putting it in `innerHTML`.
7. **Real printer:** never send commands to a real printer unless the user asked for it, and never during a print. For
   development use `MOCK_PRINTER=1`.

## Common tasks

- **Run a demo without a printer:** `cp .env.example .env`, set `MOCK_PRINTER=1`, `docker compose up -d --build`, open
  http://localhost:8000.
- **New screenshots:** clean demo (`docker compose down -v && docker compose up -d --build`), then
  `python tools/screenshots.py http://localhost:8000` (needs `playwright` and Chrome). The script uploads a demo model,
  slices it, starts a mock print and writes the images; review them visually before committing.
- **Update Bambu Studio:** change `BS_VERSION`, `BS_BUILD` and `BS_SHA256` in `slicer/Dockerfile`
  (Ubuntu 24.04 AppImage from the Bambu Studio GitHub releases). Rebuild the slicer image and slice a model to check.
- **Another printer model:** the P2S-specific parts are the `@BBL P2S` profile names (`app/main.py`, `slicer/server.py`),
  the machine name in `slicer/profiles.py` and the 256 mm plate in the viewer. Make the model a setting rather than
  adding a second copy of the code.
- **New setting:** read it with `os.getenv` in `app/main.py`, add it to `.env.example`, the README table and, if it
  needs a test, `tests/`.

## Known quirks

- The printer only accepts files from its SD card; the app returns 409 when no card is present.
- It needs LAN-only mode and Developer mode on the printer, otherwise MQTT commands are refused.
- On ARM machines the slicer runs under amd64 emulation and is slow; the app itself is fine.
- One MQTT session per printer: run a single replica of the app.
