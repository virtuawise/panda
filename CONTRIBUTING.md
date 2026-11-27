# Contributing

Thanks for helping. Bug reports, printer-model support and small fixes are all welcome.

## Code layout

| Path | What it is |
|---|---|
| `app/main.py` | FastAPI app: page, API, uploads, job history, optional basic-auth login |
| `app/printer.py` | MQTT client, FTPS upload (implicit TLS) and a mock printer for development and tests |
| `app/threemf.py` | Reads plates, thumbnails and filament usage from a sliced `.3mf` |
| `app/spools.py` | Keeps the remaining-filament estimate per AMS slot (`/data/spools.json`) |
| `app/static/index.html` | The whole web page: Prepare, Device and Files tabs. three.js is vendored in `app/static/vendor/` |
| `slicer/server.py` | Small API around the Bambu Studio CLI (one slice at a time) |
| `slicer/profiles.py` | Resolves the `inherits` chain of Bambu Studio profiles, which the CLI does not do itself |
| `tests/` | Tests; they use the mock printer, no hardware needed |
| `tools/screenshots.py` | Regenerates the screenshots in `docs/images/` |

The app and the slicer are separate containers on purpose: a heavy slice can never take down the printer connection or
the camera.

## Run the tests

Python 3.12 is required.

```sh
pip install -r requirements.txt pytest
python -m pytest -q -p no:cacheprovider tests
```

Or in a container:

```sh
docker run --rm -v "$PWD":/src -w /src python:3.12-slim sh -c \
  "pip install -q -r requirements.txt pytest && python -m pytest -q -p no:cacheprovider tests"
```

## Run it without a printer

```sh
cp .env.example .env     # set MOCK_PRINTER=1
docker compose up -d --build
```

## New screenshots

Start from a clean demo and run the script (it uses the Chrome you have installed):

```sh
docker compose down -v && docker compose up -d --build     # MOCK_PRINTER=1 in .env
pip install playwright httpx
python tools/screenshots.py http://localhost:8000
```

## Guidelines

- The interface and messages are in English.
- No personal data in the repository: no IP addresses, serial numbers, access codes or host names. Use the
  documentation ranges (`192.0.2.0/24`) in tests and examples.
- Settings come from environment variables and are documented in `.env.example` and the README.
- Add or update a test for behaviour you change.
- A new Bambu Studio version goes in `slicer/Dockerfile` (`BS_VERSION`, `BS_BUILD` and the matching `BS_SHA256` of the
  Ubuntu 24.04 AppImage).

## Supporting another printer model

Status and printing use the local MQTT/FTPS protocol and should be mostly model independent. What is P2S specific are
the slicer profile names (`... @BBL P2S`) in `app/main.py` and `slicer/server.py`, the machine name in
`slicer/profiles.py` and the 256 mm plate size in `app/static/index.html`. A good change would make the printer model a
setting and derive those from it.

## AI assistants

`.claude/skills/bambu-panda-home/SKILL.md` and `AGENTS.md` describe the project for coding assistants such as Claude
Code, so they follow the same conventions.
