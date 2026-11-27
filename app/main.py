"""bambu-panda-home: slice models and send them to a Bambu Lab printer from a web page."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .printer import SPEED_LEVELS, BambuPrinter, MockPrinter
from .spools import SpoolStore, signature
from .threemf import NotSlicedError, read_plates, read_thumbnail

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bambu-print")

DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
FILES_DIR = DATA_DIR / "files"
JOBS_LOG = DATA_DIR / "jobs.jsonl"
MAX_UPLOAD = int(os.getenv("MAX_UPLOAD_MB", "200")) * 1024 * 1024
STATIC = Path(__file__).parent / "static"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.3mf$")
MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.(stl|3mf|obj)$", re.I)
MODELS_DIR = DATA_DIR / "models"
SLICER_URL = os.getenv("SLICER_URL", "").rstrip("/")


def make_printer() -> BambuPrinter:
    if os.getenv("MOCK_PRINTER", "").lower() in ("1", "true", "yes"):
        return MockPrinter(DATA_DIR / "mock-sdcard")
    return BambuPrinter(
        host=os.getenv("PRINTER_HOST", ""),
        serial=os.getenv("PRINTER_SERIAL", ""),
        access_code=os.getenv("PRINTER_ACCESS_CODE", ""),
        url_template=os.getenv("PRINT_URL_TEMPLATE", "file:///sdcard/{name}"),
    )


printer = make_printer()
spools = SpoolStore(DATA_DIR / "spools.json")


def _num(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_trays(p: dict) -> list[dict]:
    """AMS slots (and the external spool as slot -1) from a printer report."""
    trays = []
    ams = p.get("ams") or {}
    for unit in ams.get("ams", []) or []:
        for tray in unit.get("tray", []) or []:
            remain = _num(tray.get("remain"))
            trays.append({
                "slot": int(unit.get("id", 0)) * 4 + int(tray.get("id", 0)),
                "type": tray.get("tray_type", ""),
                "color": (tray.get("tray_color") or "")[:6],
                "brand": tray.get("tray_sub_brands") or "",
                "filament_id": tray.get("tray_info_idx") or "",
                "remain_pct": remain if remain is not None and remain >= 0 else None,
                "humidity": _num(unit.get("humidity_raw")),
                "temp": _num(unit.get("temp")),
            })
    ext = p.get("vt_tray") or {}
    if ext.get("tray_type"):
        trays.append({"slot": -1, "type": ext["tray_type"], "color": (ext.get("tray_color") or "")[:6],
                      "brand": ext.get("tray_sub_brands") or "", "remain_pct": None,
                      "filament_id": ext.get("tray_info_idx") or "",
                      "humidity": None, "temp": None})
    return trays


def watch_spools(stop: threading.Event) -> None:
    while not stop.wait(5):
        try:
            p = printer.snapshot().get("print", {})
            spools.sync_trays(parse_trays(p))
            entry = spools.tick(p.get("gcode_state"), p.get("mc_percent"))
            if entry:
                log_job(entry)
        except Exception:  # noqa: BLE001 - keep the watcher alive
            log.exception("Tracking filament failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    printer.start()
    stop = threading.Event()
    threading.Thread(target=watch_spools, args=(stop,), daemon=True).start()
    yield
    stop.set()
    printer.stop()


app = FastAPI(title="bambu-panda-home", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")

# Optional login. Set APP_PASSWORD (and optionally APP_USER, default "admin") to protect the whole site with HTTP basic
# auth. Leave it empty when a reverse proxy already handles authentication, or when the site is LAN-only.
APP_USER = os.getenv("APP_USER", "admin")
APP_PASSWORD = os.getenv("APP_PASSWORD", "")


def _credentials_ok(header: str) -> bool:
    try:
        scheme, _, token = header.partition(" ")
        user, _, password = base64.b64decode(token).decode().partition(":")
    except Exception:  # noqa: BLE001 - any malformed header simply fails the login
        return False
    return (scheme.lower() == "basic"
            and secrets.compare_digest(user.encode(), APP_USER.encode())
            and secrets.compare_digest(password.encode(), APP_PASSWORD.encode()))


if APP_PASSWORD:
    @app.middleware("http")
    async def basic_auth(request, call_next):
        if request.url.path == "/healthz" or _credentials_ok(request.headers.get("authorization", "")):
            return await call_next(request)
        return JSONResponse({"detail": "Login required"}, status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="Bambu Panda Home", charset="UTF-8"'})


def safe_name(raw: str) -> str:
    name = Path(raw or "").name.replace(" ", "_")
    name = re.sub(r"[^A-Za-z0-9._-]", "", name)
    if not NAME_RE.match(name):
        raise HTTPException(400, "File name must end in .3mf and may only contain letters, digits, . _ -")
    return name


def file_path(name: str) -> Path:
    path = FILES_DIR / safe_name(name)
    if not path.is_file():
        raise HTTPException(404, "File not found")
    return path


def log_job(entry: dict) -> None:
    with JOBS_LOG.open("a") as fp:
        fp.write(json.dumps(entry) + "\n")


# -- Pages -----------------------------------------------------------------
@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict:
    return {"ok": True}


# -- Status ----------------------------------------------------------------
@app.get("/api/status")
def status() -> dict:
    p = printer.snapshot().get("print", {})
    lights = {l.get("node"): l.get("mode") for l in p.get("lights_report", []) or []}
    trays = parse_trays(p)
    tray_now = _num((p.get("ams") or {}).get("tray_now"))
    for tray in trays:
        tray["spool"] = spools.view(tray["slot"])
        tray["active"] = tray_now is not None and (
            tray["slot"] == tray_now or (tray["slot"] == -1 and tray_now == 254))
    speed_names = {int(v): k for k, v in SPEED_LEVELS.items()}
    return {
        "configured": printer.configured,
        "connected": printer.connected,
        "mock": printer.mock,
        "error": printer.last_error,
        "last_update": printer.last_update or None,
        "host": printer.host,
        "serial": printer.serial,
        "state": p.get("gcode_state", "UNKNOWN"),
        "job": p.get("subtask_name"),
        "percent": p.get("mc_percent"),
        "remaining_min": p.get("mc_remaining_time"),
        "layer": p.get("layer_num"),
        "layers": p.get("total_layer_num"),
        "nozzle": [p.get("nozzle_temper"), p.get("nozzle_target_temper")],
        "bed": [p.get("bed_temper"), p.get("bed_target_temper")],
        "chamber": p.get("chamber_temper"),
        "speed": speed_names.get(p.get("spd_lvl")),
        "light": lights.get("chamber_light"),
        "print_error": p.get("print_error") or None,
        "ams": trays,
        "camera": printer.camera_url is not None,
        "sdcard": p.get("sdcard"),
        "slicer": bool(SLICER_URL),
    }


# -- Camera ----------------------------------------------------------------
MAX_STREAMS = 2
STREAM_MAX_S = 3600
_streams = 0


def camera_cmd(url: str, *output: str) -> list[str]:
    return ["ffmpeg", "-hide_banner", "-loglevel", "error", "-rtsp_transport", "tcp",
            "-i", url, "-an", *output]


def require_camera() -> str:
    url = printer.camera_url
    if not url:
        raise HTTPException(404, "Camera not available")
    return url


@app.get("/api/camera/snapshot")
async def camera_snapshot() -> Response:
    cmd = camera_cmd(require_camera(), "-frames:v", "1", "-q:v", "4", "-f", "image2pipe",
                     "-vcodec", "mjpeg", "pipe:1")
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        data, _ = await asyncio.wait_for(proc.communicate(), 20)
    except asyncio.TimeoutError:
        proc.kill()
        raise HTTPException(504, "Camera does not respond") from None
    if not data:
        raise HTTPException(502, "No image from the camera. Is 'LAN mode liveview' enabled on the printer?")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/api/camera/stream")
async def camera_stream() -> StreamingResponse:
    global _streams
    url = require_camera()
    if _streams >= MAX_STREAMS:
        raise HTTPException(429, "Too many viewers at the moment")
    cmd = camera_cmd(url, "-t", str(STREAM_MAX_S), "-vf", "fps=5,scale=1280:-2", "-q:v", "6",
                     "-f", "mpjpeg", "-boundary_tag", "frame", "pipe:1")
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    _streams += 1

    async def frames():
        global _streams
        try:
            while chunk := await proc.stdout.read(65536):
                yield chunk
        finally:
            _streams -= 1
            if proc.returncode is None:
                proc.kill()

    return StreamingResponse(frames(), media_type="multipart/x-mixed-replace;boundary=frame",
                             headers={"Cache-Control": "no-store"})


# -- Files -----------------------------------------------------------------
@app.get("/api/files")
def list_files() -> list[dict]:
    out = []
    for path in sorted(FILES_DIR.glob("*.3mf"), key=lambda f: f.stat().st_mtime, reverse=True):
        try:
            plates = read_plates(path)
        except NotSlicedError:
            plates = []
        st = path.stat()
        out.append({"name": path.name, "size": st.st_size, "uploaded": st.st_mtime, "plates": plates})
    return out


@app.post("/api/files")
def upload_file(file: UploadFile = File(...)) -> dict:
    name = safe_name(file.filename or "")
    tmp = FILES_DIR / f".upload-{os.getpid()}-{time.time_ns()}"
    size = 0
    try:
        with tmp.open("wb") as out:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, f"File larger than {MAX_UPLOAD // 1024 // 1024} MB")
                out.write(chunk)
        try:
            plates = read_plates(tmp)
        except NotSlicedError as exc:
            raise HTTPException(422, str(exc)) from exc
        tmp.replace(FILES_DIR / name)
    finally:
        tmp.unlink(missing_ok=True)
    return {"name": name, "size": size, "plates": plates}


@app.delete("/api/files/{name}")
def delete_file(name: str) -> dict:
    file_path(name).unlink()
    return {"deleted": name}


@app.get("/api/files/{name}/plates/{plate}/thumbnail")
def thumbnail(name: str, plate: int) -> Response:
    data = read_thumbnail(file_path(name), plate)
    if data is None:
        raise HTTPException(404, "No preview")
    return Response(data, media_type="image/png", headers={"Cache-Control": "max-age=3600"})


# -- Models and slicing ----------------------------------------------------
def call_slicer(method: str, path: str, **kwargs) -> httpx.Response:
    if not SLICER_URL:
        raise HTTPException(503, "Slicer not configured")
    try:
        with httpx.Client(timeout=httpx.Timeout(1000, connect=5)) as client:
            return client.request(method, SLICER_URL + path, **kwargs)
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Slicer not reachable: {exc}") from exc


def safe_model(raw: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]", "", Path(raw or "").name.replace(" ", "_"))
    if not MODEL_RE.match(name):
        raise HTTPException(400, "File name must end in .stl, .3mf or .obj")
    return name


def model_path(name: str) -> Path:
    path = MODELS_DIR / safe_model(name)
    if not path.is_file():
        raise HTTPException(404, "Model not found")
    return path


@app.get("/api/models")
def list_models() -> list[dict]:
    out = []
    for path in sorted(MODELS_DIR.glob("*"), key=lambda f: f.stat().st_mtime, reverse=True):
        if MODEL_RE.match(path.name):
            st = path.stat()
            out.append({"name": path.name, "size": st.st_size, "uploaded": st.st_mtime})
    return out


@app.post("/api/models")
def upload_model(file: UploadFile = File(...)) -> dict:
    name = safe_model(file.filename or "")
    tmp = MODELS_DIR / f".upload-{os.getpid()}-{time.time_ns()}"
    size = 0
    try:
        with tmp.open("wb") as out:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, f"File larger than {MAX_UPLOAD // 1024 // 1024} MB")
                out.write(chunk)
        tmp.replace(MODELS_DIR / name)
    finally:
        tmp.unlink(missing_ok=True)
    return {"name": name, "size": size}


@app.delete("/api/models/{name}")
def delete_model(name: str) -> dict:
    model_path(name).unlink()
    return {"deleted": name}


@app.get("/api/models/{name}/raw")
def model_raw(name: str) -> FileResponse:
    return FileResponse(model_path(name), media_type="application/octet-stream",
                        headers={"Cache-Control": "no-cache"})


@app.get("/api/slicer/profiles")
def slicer_profiles(nozzle: str = "0.4") -> dict:
    resp = call_slicer("GET", "/profiles", params={"nozzle": nozzle})
    if resp.status_code != 200:
        raise HTTPException(502, "Fetching profiles failed")
    return resp.json()


def pick_filament_profile(tray: dict | None, presets: list[dict]) -> str:
    """Slicer profile for a spool: same Bambu filament id, else a generic profile of its type."""
    fid = (tray or {}).get("filament_id") or ""
    ftype = (tray or {}).get("type") or "PLA"
    candidates = [
        lambda p: fid and p["id"] == fid and p["vendor"] == "Generic",
        lambda p: fid and p["id"] == fid,
        lambda p: p["name"].startswith(f"Generic {ftype} @BBL P2S"),
        lambda p: p["name"].startswith("Generic PLA @BBL P2S"),
    ]
    for match in candidates:
        found = next((p for p in presets if match(p)), None)
        if found:
            return found["name"]
    raise HTTPException(422, "No matching filament profile found")


class SliceRequest(BaseModel):
    model: str
    slot: int = Field(-1, ge=-1, le=15)
    filament_profile: str | None = None
    nozzle: str = "0.4"
    process: str = "0.20mm Standard @BBL P2S"
    infill: int | None = Field(15, ge=0, le=100)
    walls: int | None = Field(None, ge=1, le=20)
    supports: str = "none"
    brim: bool = False
    bed: str = "Textured PEI Plate"
    copies: int = Field(1, ge=1, le=100)
    scale: float = Field(100, ge=10, le=1000)


def run_slice(req: SliceRequest) -> dict:
    src = model_path(req.model)
    profile = req.filament_profile
    if not profile:
        tray = next((t for t in parse_trays(printer.snapshot().get("print", {})) if t["slot"] == req.slot), None)
        profile = pick_filament_profile(tray, slicer_profiles(req.nozzle)["filaments"])
    options = req.model_dump(exclude={"model", "slot", "filament_profile"})
    options["filaments"] = [profile]
    with src.open("rb") as fp:
        resp = call_slicer("POST", "/slice", files={"file": (src.name, fp)}, data={"options": json.dumps(options)})
    if resp.status_code != 200:
        try:
            detail = resp.json().get("detail")
        except ValueError:
            detail = None
        raise HTTPException(resp.status_code if resp.status_code in (413, 422, 504) else 502,
                            detail or "Slicing failed")
    stem = re.sub(r"\.(stl|3mf|obj)$", "", src.name, flags=re.I)
    name = safe_name(f"{stem}.gcode.3mf")
    target = FILES_DIR / name
    tmp = FILES_DIR / f".slice-{os.getpid()}-{time.time_ns()}"
    tmp.write_bytes(resp.content)
    try:
        plates = read_plates(tmp)
        tmp.replace(target)
    except NotSlicedError as exc:
        raise HTTPException(502, f"Slicer returned an invalid file: {exc}") from exc
    finally:
        tmp.unlink(missing_ok=True)
    return {"name": name, "plates": plates, "filament_profile": profile}


# Slicing can outlast a single HTTP request (proxies cut those off), so it runs as a polled job.
_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()


def _slice_worker(job_id: str, req: SliceRequest) -> None:
    try:
        outcome = {"status": "done", "result": run_slice(req)}
    except HTTPException as exc:
        outcome = {"status": "error", "error": exc.detail}
    except Exception as exc:  # noqa: BLE001 - report any failure to the user
        log.exception("Slicing failed")
        outcome = {"status": "error", "error": f"Slicing failed: {exc}"}
    with _jobs_lock:
        _jobs[job_id].update(outcome)


@app.post("/api/slice")
def start_slice(req: SliceRequest) -> dict:
    model_path(req.model)
    if not SLICER_URL:
        raise HTTPException(503, "Slicer not configured")
    job_id = f"{time.time_ns():x}"
    with _jobs_lock:
        for old in sorted(_jobs, key=lambda k: _jobs[k]["started"])[:-19]:
            del _jobs[old]
        _jobs[job_id] = {"status": "running", "started": time.time()}
    threading.Thread(target=_slice_worker, args=(job_id, req), daemon=True).start()
    return {"job": job_id}


@app.get("/api/slice/{job_id}")
def slice_status(job_id: str) -> dict:
    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            raise HTTPException(404, "Onbekende slice-job")
        return dict(job)


# -- Printing --------------------------------------------------------------
class PrintRequest(BaseModel):
    file: str
    plate: int = Field(1, ge=1, le=64)
    use_ams: bool = False
    ams_mapping: list[int] = Field(default_factory=list)
    bed_leveling: bool = True
    flow_cali: bool = False
    vibration_cali: bool = False
    timelapse: bool = False


@app.post("/api/print")
def start_print(req: PrintRequest) -> dict:
    path = file_path(req.file)
    plates = {p["index"] for p in read_plates(path)}
    if req.plate not in plates:
        raise HTTPException(400, f"Plate {req.plate} does not exist in this file")
    if any(slot < -1 or slot > 15 for slot in req.ams_mapping):
        raise HTTPException(400, "AMS slot must be between 0 and 15 (-1 = external spool)")
    if not printer.connected:
        raise HTTPException(503, printer.last_error or "Not connected to the printer")
    state = printer.snapshot().get("print", {}).get("gcode_state")
    if state in ("RUNNING", "PREPARE", "PAUSE"):
        raise HTTPException(409, f"Printer is busy ({state})")
    if printer.snapshot().get("print", {}).get("sdcard") is False:
        raise HTTPException(409, "There is no SD card in the printer. Without an SD card a file cannot "
                                 "be sent to the printer.")
    usage: dict[int, float] = {}
    plate = next(p for p in read_plates(path) if p["index"] == req.plate)
    for i, fil in enumerate(plate["filaments"]):
        slot = req.ams_mapping[i] if req.use_ams and i < len(req.ams_mapping) else -1
        usage[slot] = usage.get(slot, 0.0) + (fil["used_g"] or 0.0)

    entry = {"time": time.time(), "file": path.name, "plate": req.plate,
             "options": req.model_dump(exclude={"file", "plate"})}
    try:
        printer.upload(path, path.name)
        printer.start_print(path, path.name, req.plate, use_ams=req.use_ams,
                            ams_mapping=req.ams_mapping, bed_leveling=req.bed_leveling,
                            flow_cali=req.flow_cali, vibration_cali=req.vibration_cali,
                            timelapse=req.timelapse)
    except Exception as exc:  # noqa: BLE001 - report any printer failure to the user
        log.exception("Starting the print failed")
        log_job({**entry, "result": "error", "error": str(exc)})
        raise HTTPException(502, f"Starting the print failed: {exc}") from exc
    log_job({**entry, "result": "sent"})
    spools.start_job(path.name, req.plate, usage)
    return {"started": path.name, "plate": req.plate}


class SpoolRequest(BaseModel):
    remaining_g: float = Field(ge=0, le=10000)
    initial_g: float | None = Field(None, gt=0, le=10000)


@app.put("/api/spools/{slot}")
def set_spool(slot: int, req: SpoolRequest) -> dict:
    tray = next((t for t in parse_trays(printer.snapshot().get("print", {})) if t["slot"] == slot), None)
    if tray is None:
        raise HTTPException(404, "Onbekend AMS-slot")
    spools.set(slot, req.remaining_g, req.initial_g, signature(tray["type"], tray["color"]))
    return {"slot": slot, **(spools.view(slot) or {})}


class ControlRequest(BaseModel):
    action: str
    value: str | None = None


@app.post("/api/control")
def control(req: ControlRequest) -> dict:
    actions = {
        "pause": printer.pause,
        "resume": printer.resume,
        "stop": printer.stop_print,
        "light_on": lambda: printer.set_light(True),
        "light_off": lambda: printer.set_light(False),
        "speed": lambda: printer.set_speed(req.value or ""),
        "refresh": printer.push_all,
    }
    if req.action not in actions:
        raise HTTPException(400, "Onbekende actie")
    try:
        actions[req.action]()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"ok": True}


@app.get("/api/jobs")
def jobs(limit: int = 50) -> list[dict]:
    if not JOBS_LOG.exists():
        return []
    lines = JOBS_LOG.read_text().splitlines()[-limit:]
    return [json.loads(l) for l in reversed(lines) if l.strip()]
