# HTTP API

The web page uses this API; you can call it from scripts too. If `APP_PASSWORD` is set, send HTTP basic auth with
every request. Everything below is relative to the site root.

| Method | Path | |
|---|---|---|
| `GET` | `/healthz` | Health check (never needs a login) |
| `GET` | `/api/status` | Printer status including AMS slots with the estimated remaining weight (`spool`) |
| `GET` `POST` | `/api/models` | List and upload models (STL/3MF/OBJ). `DELETE /api/models/{name}` removes one, `GET /api/models/{name}/raw` returns the file |
| `GET` | `/api/slicer/profiles` | Quality and filament profiles for the printer (`?nozzle=0.4`) |
| `POST` | `/api/slice` | Start a slice job: `{"model", "slot", "filament_profile", "process", "infill", "supports", ...}`. Returns `{"job"}` |
| `GET` | `/api/slice/{job}` | Progress: `running`, `done` (with `result.name` and `plates`) or `error` |
| `GET` | `/api/camera/stream` | Live MJPEG (`multipart/x-mixed-replace`) |
| `GET` | `/api/camera/snapshot` | One JPEG |
| `PUT` | `/api/spools/{slot}` | Set `{"remaining_g", "initial_g"}` for a slot (`-1` = external spool) |
| `GET` `POST` | `/api/files` | List and upload sliced `.gcode.3mf` files (multipart, field `file`) |
| `DELETE` | `/api/files/{name}` | Delete a file |
| `GET` | `/api/files/{name}/plates/{n}/thumbnail` | Preview image of a plate |
| `POST` | `/api/print` | `{"file", "plate", "use_ams", "ams_mapping", "bed_leveling", "flow_cali", "vibration_cali", "timelapse"}` |
| `POST` | `/api/control` | `{"action": "pause"/"resume"/"stop"/"light_on"/"light_off"/"speed"/"refresh", "value"}` |
| `GET` | `/api/jobs` | History of sent jobs (`?limit=15`) |

Interactive documentation (Swagger UI) is available at `/docs` while the app runs.
