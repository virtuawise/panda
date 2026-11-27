---
name: install-bambu-panda-home
description: Guide a user through installing Bambu Panda Home on their own machine with Docker, step by step. Use when someone wants to install, set up, run, update or troubleshoot the installation of this project, or asks how to connect it to their Bambu Lab printer.
---

# Install Bambu Panda Home for a user

Goal: the user ends with the web page at http://localhost:8000 connected to their printer, and has sliced and started
a first print. The full human guide is `docs/install.md`; follow it, but do the technical steps for the user.

## Work like this

1. **Ask first, briefly:** which operating system, and whether they want to try it with the fake printer
   (`MOCK_PRINTER=1`) or connect their real printer now. Do not start with a long questionnaire.
2. **Check prerequisites yourself** (run the commands, do not ask the user to):
   `docker --version`, `docker compose version`, free disk space, and whether port 8000 is free
   (`lsof -i :8000` on macOS/Linux). If Docker is missing, point to the right installer in `docs/install.md` and wait.
3. **Printer values.** The user must supply three things; you cannot find them for them:
   IP address, serial number, access code. Explain where to find them (`docs/printer-setup.md`) and that **LAN-only
   mode and Developer mode must be on** on the printer. Never ask them to paste the access code into a public place.
4. **Create `.env`** from `.env.example` with their values. Always suggest setting `APP_PASSWORD`. Never commit or print
   the contents of `.env` back in full: show the file with the access code and password masked.
5. **Start:** `docker compose up -d --build` (first build takes minutes; the slicer downloads Bambu Studio).
   Wait with `docker compose ps` and `curl -s localhost:8000/healthz`.
6. **Verify end to end:** `curl -s localhost:8000/api/status` (add `-u user:password` if `APP_PASSWORD` is set) must
   show `"connected": true`. Slicer ready: `curl -s "localhost:8000/api/slicer/profiles?nozzle=0.4"` returns profiles
   (it can take a minute after start).
7. **First print walkthrough:** follow section 6 of `docs/install.md`. Do not start a real print for the user without
   them saying so, and never while the printer is busy.

## If something fails

| Symptom | Likely cause | Fix |
|---|---|---|
| `not connected` / "MQTT connection refused" | wrong access code, or Developer mode off | check both on the printer |
| "Printer not configured" | empty value in `.env` | fill it in, `docker compose up -d` |
| status fine, printing does nothing | Developer mode off, or wrong `PRINT_URL_TEMPLATE` | switch the template between `ftp://{name}` and `file:///sdcard/{name}` |
| upload hangs | port 990 blocked between app and printer, SD card missing or full | check network/VLAN rules and the card |
| "Slicer not available" | slicer container still starting, or crashed | `docker compose logs slicer`; wait a minute |
| very slow slicing | ARM machine, amd64 emulation | expected; the app itself is fine |
| port already in use | something else on 8000 | set `APP_PORT` in `.env` |

Logs: `docker compose logs --tail 100 app` and `... slicer`. Strip the access code before sharing logs.

## Updating and removing

`git pull && docker compose up -d --build` to update; `docker compose down` to stop; `docker compose down -v` also
deletes uploads and history (ask before doing that).

## Do not

- Expose the site to the internet without HTTPS and a login (see the README's security section).
- Open or forward the printer's ports to the internet.
- Edit the repository's code during installation; if something needs changing, use `.env`.
