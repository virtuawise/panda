<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo.png">
    <img src="docs/images/logo-light.png" alt="Panda Home" width="320">
  </picture>
</p>

<p align="center">
  <b>Slice a model in your browser and send it to your Bambu Lab printer, from anywhere in your home.</b><br>
  A small self-hosted web app: one <code>docker compose up</code> and you are printing.
</p>

![Prepare a plate: pick a model, filament and quality, then slice](docs/images/sliced.png)

## What it does

- **Slices in the browser.** Upload an **STL, 3MF or OBJ**, pick the AMS slot, quality, infill, supports, walls, brim,
  number of copies and scale. Slicing is done by the official **Bambu Studio CLI** (same slicer and P2S profiles as the
  desktop app) in a separate container. You get a `.gcode.3mf` with print time and weight, ready to print.
- **3D preview** of your model on the 256 × 256 mm plate, in the colour of the selected spool.
- **Prints directly**: bed levelling, flow and vibration calibration, timelapse and AMS mapping per job.
- **Live status**: state, progress, layer, remaining time, nozzle and bed temperature. Pause, resume, stop, chamber
  light and speed profile.
- **Camera**: live view and photo button (the printer's RTSPS stream, converted to MJPEG).
- **Filament overview**: colour, type and humidity per AMS slot, an estimate of the remaining grams per spool (also for
  spools without a Bambu tag), and a warning when a print needs more than what is left.
- **History** of sent jobs with the filament they used.
- Already sliced in Bambu Studio? Upload the `.gcode.3mf` and print it from the **Files** tab.

Everything runs on your own network. The printer talks to the app over its local protocol (MQTT and FTPS); nothing goes
through a cloud.

> **Status:** built for and tested with the **Bambu Lab P2S**. The slicer profile names are P2S ones. Other Bambu Lab models use a similar
> local protocol and may work for status and printing, but the slicer part needs different profiles, see
> [CONTRIBUTING.md](CONTRIBUTING.md). Pull requests welcome.

## Why not just use Bambu Studio?

Bambu Studio is an excellent desktop app, and Panda Home does not replace it for modelling work. It slices with the
**same engine and the same P2S profiles** (it runs the official Bambu Studio CLI), so the result is the same. What is
different is *where* and *how* you use it:

| | Bambu Studio on your computer | Panda Home |
|---|---|---|
| **Where it runs** | Installed on one computer | In a browser, on any device in your home: phone, tablet, laptop, Linux or Chromebook, nothing to install |
| **Who can use it** | The person at that computer | Everyone in the household on the same site, with a shared view of the printer, history and filament |
| **Starting a print** | Computer with the project open, on your desk | From the couch or the next room: open the page, pick a file, slice, print. The server does the slicing, so a weak laptop or phone is enough |
| **Filament** | Shows what the AMS reports | Also keeps an **estimate of the grams left on every spool**, including spools without a Bambu tag, deducts the real use after each print, and warns you *before* a print that needs more than is left |
| **Always on** | Only while your computer is on and the app is open | A small server that stays on: status, history and camera are there whenever you look |
| **Automation** | Manual | A documented [HTTP API](docs/api.md) for scripts, Home Assistant, shortcuts or a button on a shelf |
| **Setup per person** | Install, update, sign in, set up the printer on every machine | Set it up once on the server |
| **Cloud** | Works with Bambu's cloud or in LAN mode | Local only: no cloud account, nothing leaves your network |

**What Panda Home does not do:** it is not a model editor. There is no painting, no cutting, no arranging of many
objects or multi-colour assignment, and fewer slicer settings than the desktop app. For a quick print of an STL, 3MF or
OBJ it is faster; for a complex project, prepare it in Bambu Studio and send the sliced `.gcode.3mf` to the **Files**
tab. The two work well together.

## Screenshots

| Preparing | Starting a print |
|---|---|
| ![Prepare tab](docs/images/prepare.png) | ![Print dialog](docs/images/print-dialog.png) |

| Device: status, controls and filament | Sliced files |
|---|---|
| ![Device tab](docs/images/device.png) | ![Files tab](docs/images/files.png) |

## Quick start (Docker)

> New to Docker? The step-by-step guide in **[docs/install.md](docs/install.md)** covers Windows, macOS, Linux and NAS
> devices, including how to prepare the printer. Using Claude Code? Open this folder and ask it to *install Bambu Panda
> Home*: the `install-bambu-panda-home` skill walks you through it.

You need [Docker](https://docs.docker.com/get-docker/) with Compose, a Bambu Lab printer on the same network, and the
printer's **IP address**, **serial number** and **LAN access code** (see [docs/printer-setup.md](docs/printer-setup.md)
for where to find them and the two printer settings that must be on).

```sh
git clone https://github.com/virtuawise/panda.git
cd panda
cp .env.example .env          # fill in PRINTER_HOST, PRINTER_SERIAL and PRINTER_ACCESS_CODE
docker compose up -d --build
```

Open **http://localhost:8000**. The first build takes a few minutes: the slicer image downloads Bambu Studio
(a few hundred MB, checksum verified).

**Try it without a printer first:** put `MOCK_PRINTER=1` in `.env`. You get a fake printer with a fake AMS, so you can
slice, "print" and click around.

To update later: `git pull && docker compose up -d --build`. Your uploads and history live in the `data` volume and
survive updates.

### Apple Silicon and other ARM machines

Bambu Studio is only released for x86-64 Linux. The compose file asks for `linux/amd64`, and Docker runs the slicer
through emulation. It works, but slicing is slower than on an x86-64 machine. The web app itself runs natively.

## Example `.env` files

Copy `.env.example` to `.env` and adjust it. These are complete examples for the most common situations; the values
are made up, use your own.

**1. Your printer, on a home network you trust** (the minimum):

```ini
PRINTER_HOST=192.168.1.50
PRINTER_SERIAL=01P00A000000000
PRINTER_ACCESS_CODE=12345678
```

**2. Your printer, with a login** (recommended as soon as anyone else is on the network):

```ini
PRINTER_HOST=192.168.1.50
PRINTER_SERIAL=01P00A000000000
PRINTER_ACCESS_CODE=12345678

APP_USER=family
APP_PASSWORD=a-long-passphrase-that-only-you-know
```

**3. Try it without a printer** (a fake printer with a fake AMS; nothing is sent anywhere):

```ini
MOCK_PRINTER=1
```

**4. Printer that cannot find the uploaded file** (status works, printing does nothing): switch the URL form.

```ini
PRINTER_HOST=192.168.1.50
PRINTER_SERIAL=01P00A000000000
PRINTER_ACCESS_CODE=12345678
PRINT_URL_TEMPLATE=file:///sdcard/{name}
```

**5. Behind a reverse proxy that already does the login** (Caddy, Traefik, an identity provider, a VPN): leave
`APP_PASSWORD` empty so you are not asked twice, and change the port if 8000 is taken.

```ini
PRINTER_HOST=192.168.1.50
PRINTER_SERIAL=01P00A000000000
PRINTER_ACCESS_CODE=12345678
APP_PORT=8080
```

**6. Big models:** allow larger uploads (the default is 200 MB).

```ini
MAX_UPLOAD_MB=500
```

After changing `.env`, apply it with `docker compose up -d`. Check the result with
`docker compose logs --tail 20 app` and the badge in the top right of the page (*connected* / *demo*).

## Configuration

Everything is set with environment variables, normally through `.env`:

| Variable | Default | Meaning |
|---|---|---|
| `PRINTER_HOST` | – | IP address of the printer (give it a fixed IP in your router) |
| `PRINTER_SERIAL` | – | Serial number of the printer |
| `PRINTER_ACCESS_CODE` | – | LAN access code shown on the printer |
| `MOCK_PRINTER` | – | `1` = fake printer, to try the app without hardware |
| `APP_PASSWORD` | – | Set this to protect the whole site with a login (HTTP basic auth). See *Security* |
| `APP_USER` | `admin` | User name for that login |
| `PRINT_URL_TEMPLATE` | `file:///sdcard/{name}` in code, `ftp://{name}` in `.env.example` | How the printer is told where to find the uploaded file. If the printer cannot find the file, switch to the other form |
| `MAX_UPLOAD_MB` | `200` | Maximum upload size |
| `APP_PORT` | `8000` | Port on your computer (compose only) |
| `SLICER_URL` | – | URL of the slicer service. Compose sets it; leave empty to run without slicing (you can then only upload sliced files) |
| `DATA_DIR` | `/data` | Where uploads, history and spool estimates are stored |
| `LOG_LEVEL` | `INFO` | Python log level |

## Security: read this before exposing it

The app can start prints and move your printer. **By default it has no login.** That is fine on a trusted home
network, but:

- Set `APP_PASSWORD` in `.env` if anyone else uses your network. The whole site, including the camera and API, then asks
  for a user name and password.
- **Do not put it on the internet as is.** Basic auth sends the password in clear text unless you add HTTPS. Use a
  reverse proxy that does TLS (Caddy, Traefik, nginx) and, better, an identity provider or VPN
  (Tailscale, WireGuard) in front of it.
- The printer itself must never be exposed. The app only needs a LAN connection to it.

## Running without Docker

The web app is a plain FastAPI application (Python 3.12):

```sh
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export MOCK_PRINTER=1 DATA_DIR=./data      # or your printer settings
uvicorn app.main:app --port 8000
```

You need `ffmpeg` on the path for the camera. Slicing needs the slicer service, which wraps Bambu Studio and only
runs on x86-64 Linux, so the easiest way to get it is still the slicer container: add
`ports: ["8001:8000"]` to the `slicer` service, run `docker compose up -d slicer` and set
`SLICER_URL=http://localhost:8001`. Without a slicer you can still upload files sliced
in Bambu Studio and print them.

### Kubernetes and other setups

The two images (`Dockerfile` and `slicer/Dockerfile`) are all you need: the app listens on port 8000, keeps its data
in `/data` (one small persistent volume) and talks to the slicer over HTTP (`SLICER_URL`). Run it as a single replica,
since the printer accepts one MQTT session. `/healthz` is the health check endpoint.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| The page says "Printer not configured" | `PRINTER_HOST`, `PRINTER_SERIAL` or `PRINTER_ACCESS_CODE` is empty |
| "MQTT connection refused" | Wrong access code, or Developer mode is off on the printer |
| Status works, printing does not | Developer mode is off, or `PRINT_URL_TEMPLATE` is wrong for your printer: try the other form |
| Uploading to the printer hangs | FTPS (port 990) is blocked between the app and the printer, or the SD card is missing or full |
| "There is no SD card in the printer" | Insert an SD card; the printer only accepts files from it |
| "Slicer not available" | The slicer container is still starting (it takes about a minute), or `SLICER_URL` is not set |
| Slicing is slow | You are on an ARM machine and the slicer runs under emulation |
| No camera image | Enable *LAN mode liveview* on the printer |

Logs: `docker compose logs -f app` and `docker compose logs -f slicer`.

## Working on it

See [CONTRIBUTING.md](CONTRIBUTING.md) for the code layout, running the tests and taking new screenshots. The repository
includes two **Claude Code skills** in `.claude/skills/`: `install-bambu-panda-home` walks a user through installing and
troubleshooting, and `bambu-panda-home` teaches an AI coding assistant how the project is built, so you can ask it to add
a feature or support another printer model.

The HTTP API is documented in [docs/api.md](docs/api.md).

## Licence

[MIT](LICENSE). Bambu Studio, which the slicer image downloads, is AGPL-3.0; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Not affiliated with Bambu Lab.
