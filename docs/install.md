# Installation guide

This guide takes you from nothing to your first print. It needs no programming knowledge. Plan on 20 minutes, most of
which is waiting for the first download.

**Contents:** [1. What you need](#1-what-you-need) · [2. Prepare the printer](#2-prepare-the-printer) ·
[3. Install Docker](#3-install-docker) · [4. Download and configure](#4-download-and-configure) ·
[5. Start it](#5-start-it) · [6. Your first print](#6-your-first-print) · [Keeping it running](#keeping-it-running) ·
[Updating, backup and removal](#updating-backup-and-removal)

## 1. What you need

- A **Bambu Lab printer** on your home network (built and tested on the P2S). Wi-Fi or cable both work.
- A **computer or mini-server that stays on** while you want to use the site: a PC, a Mac, a Linux box, a NAS or a
  Raspberry Pi 5-class machine all work. It must be on the **same network** as the printer.
- About **3 GB of free memory** and **3 GB of disk space** for the containers.
- An **SD card** in the printer. It only prints files that are on its card.

> **Which computer?** The slicer inside is built for x86-64 Linux. On an Intel/AMD PC or Mac that is native. On Apple
> Silicon Macs and ARM boards (Raspberry Pi) it runs through emulation, which works but slices more slowly.

## 2. Prepare the printer

Do this when the printer is idle.

1. Give the printer a **fixed IP address**: in your router, reserve an address for it (look for *DHCP reservation* or
   *static lease*). Write the address down.
2. On the printer's screen open the **network settings** and switch on **LAN-only mode**. Write down the **access code**
   (a short code of 8 characters) that is shown there.
3. Then switch on **Developer mode**. It only appears after LAN-only mode is on. Without it the printer refuses
   commands from other programs.
4. If you want the camera in the web page, also switch on **LAN mode liveview**.
5. Find the **serial number**: it is on the label on the printer, and in Bambu Studio on the Device tab.

You now have three values: **IP address**, **serial number** and **access code**. More detail and the network ports
involved are in [printer-setup.md](printer-setup.md).

> LAN-only mode means the printer no longer works with the Bambu Handy app and cloud features. Bambu Studio on your
> computer keeps working in LAN mode.

## 3. Install Docker

Docker runs the app and the slicer in containers, so you install nothing else.

| System | What to do |
|---|---|
| **Windows 10/11** | Install [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/). Accept the WSL 2 option and restart when asked. |
| **macOS** | Install [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/) (Intel or Apple Silicon). |
| **Linux** | Install [Docker Engine and the Compose plugin](https://docs.docker.com/engine/install/). |
| **NAS (Synology, Unraid, TrueNAS, …)** | Use its Docker / Container Manager app and import `docker-compose.yml`. |

Open a terminal (on Windows: PowerShell) and check that both commands answer:

```sh
docker --version
docker compose version
```

## 4. Download and configure

Get the project, either with git:

```sh
git clone https://github.com/virtuawise/panda.git
cd panda
```

or by clicking **Code → Download ZIP** on GitHub, unzipping it and opening a terminal in that folder.

Create your settings file from the example and open it in any text editor:

```sh
cp .env.example .env          # on Windows PowerShell: copy .env.example .env
```

Fill in the three values from step 2:

```ini
PRINTER_HOST=192.168.1.50          # your printer's IP address
PRINTER_SERIAL=01P00A000000000     # your serial number
PRINTER_ACCESS_CODE=12345678       # your access code
```

**Set a password** if anyone else is on your network (strongly recommended):

```ini
APP_USER=admin
APP_PASSWORD=choose-something-long
```

Leave everything else as it is. Want to try the page before touching the printer? Leave the three printer values
empty and put `MOCK_PRINTER=1` in the file.

## 5. Start it

```sh
docker compose up -d --build
```

The first time this downloads and builds both parts. It takes a few minutes, mostly for the slicer (it downloads
Bambu Studio and checks its checksum). Later starts take seconds.

Open **http://localhost:8000** in your browser (from another device: `http://<computer-ip>:8000`).

The top right of the page shows the connection:

| Badge | Meaning |
|---|---|
| **connected** (green) | Everything works |
| **demo** (green) | `MOCK_PRINTER=1`: the fake printer |
| **not connected** (red) | Check the values in `.env` and Developer mode, see the [troubleshooting table](../README.md#troubleshooting) |

If the slice button stays grey, wait a minute: the slicer container is still starting.

## 6. Your first print

1. On the **Prepare** tab, drop an **STL, 3MF or OBJ** file on the page. You see it on the build plate.
2. Under **Filament**, click the AMS slot with the filament you loaded.
3. Pick the **quality** and **infill** (the defaults are fine for a first print).
4. Click **Slice plate**. When it is done you see the print time and the filament weight.
5. Click **Print plate**, choose what the printer should do first (bed levelling is on by default) and click
   **Start print**.
6. The page switches to the **Device** tab, where you follow progress and temperatures, pause or stop, and open the
   camera.

Already sliced in Bambu Studio? Use **Export plate sliced file** there and upload the `.gcode.3mf` on the **Files**
tab.

## Keeping it running

- `docker compose up -d` already restarts it after a reboot (the containers have `restart: unless-stopped`).
  On Windows and macOS Docker Desktop has to be running; enable *Start Docker Desktop when you sign in*.
- Logs: `docker compose logs -f app` and `docker compose logs -f slicer`.
- Stop: `docker compose stop`. Start again: `docker compose start`.

## Updating, backup and removal

**Update:**

```sh
git pull
docker compose up -d --build
```

(If you downloaded the ZIP: download the new ZIP, copy your `.env` into the new folder and run the second command.)

**Backup:** your uploads, job history and spool estimates live in the Docker volume called `data`
(`bambu-panda-home_data`). Copy it out with:

```sh
docker run --rm -v bambu-panda-home_data:/data -v "$PWD":/backup alpine tar czf /backup/bambu-data.tgz -C /data .
```

**Remove everything:**

```sh
docker compose down -v        # -v also deletes the data volume
```

## Need help?

Start with the [troubleshooting table](../README.md#troubleshooting). If that does not solve it, open an issue and
include the output of `docker compose logs app` (remove your access code first).
