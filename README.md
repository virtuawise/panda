<p align="center">
  <img src="app/static/logo.svg" alt="Bambu Panda Home logo" width="96">
</p>

<h1 align="center">Bambu Panda Home</h1>

<p align="center">
  Slice a model in your browser and send it to your Bambu Lab printer, from anywhere in your home.<br>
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
