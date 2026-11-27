"""Slicing service: wraps the Bambu Studio CLI. One slice at a time."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from profiles import Profiles

BS_DIR = Path(os.getenv("BS_DIR", "/opt/bambu-studio"))
TIMEOUT_S = int(os.getenv("SLICE_TIMEOUT_S", "900"))
MAX_UPLOAD = int(os.getenv("MAX_UPLOAD_MB", "200")) * 1024 * 1024
EXTENSIONS = (".stl", ".3mf", ".obj")

profiles = Profiles(BS_DIR / "resources/profiles/BBL")
app = FastAPI(title="bambu-slicer")
_busy = threading.Lock()


class SliceOptions(BaseModel):
    nozzle: Literal["0.2", "0.4", "0.6", "0.8"] = "0.4"
    process: str = "0.20mm Standard @BBL P2S"
    filaments: list[str] = Field(default_factory=lambda: ["Generic PLA @BBL P2S"], min_length=1, max_length=16)
    infill: int | None = Field(None, ge=0, le=100)
    walls: int | None = Field(None, ge=1, le=20)
    supports: Literal["none", "normal", "tree"] = "none"
    brim: bool = False
    bed: Literal["Textured PEI Plate", "Engineering Plate", "High Temp Plate", "Cool Plate"] = "Textured PEI Plate"
    copies: int = Field(1, ge=1, le=100)
    scale: float = Field(100, ge=10, le=1000)


def process_overrides(opts: SliceOptions) -> dict[str, str]:
    out = {"enable_support": "0" if opts.supports == "none" else "1", "curr_bed_type": opts.bed}
    if opts.supports != "none":
        out["support_type"] = f"{opts.supports}(auto)"
    if opts.infill is not None:
        out["sparse_infill_density"] = f"{opts.infill}%"
    if opts.walls is not None:
        out["wall_loops"] = str(opts.walls)
    out["brim_type"] = "auto_brim" if opts.brim else "no_brim"
    return out


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


@app.get("/profiles")
def list_profiles(nozzle: str = "0.4") -> dict:
    return {"process": profiles.process_presets(nozzle), "filaments": profiles.filament_presets(nozzle)}


@app.post("/slice")
def slice_model(file: UploadFile = File(...), options: str = Form("{}")) -> Response:
    try:
        opts = SliceOptions.model_validate_json(options)
    except ValueError as exc:
        raise HTTPException(422, f"Invalid options: {exc}") from exc
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in EXTENSIONS:
        raise HTTPException(422, "Only .stl, .3mf and .obj files can be sliced")
    try:
        machine = profiles.resolve("machine", profiles.machine_name(opts.nozzle))
        process = profiles.resolve("process", opts.process)
        filaments = [profiles.resolve("filament", name) for name in opts.filaments]
    except KeyError as exc:
        raise HTTPException(422, str(exc).strip("'\"")) from exc
    process.update(process_overrides(opts))

    with tempfile.TemporaryDirectory(prefix="slice-") as tmp:
        work = Path(tmp)
        model = work / f"model{suffix}"
        size = 0
        with model.open("wb") as out:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "File too large")
                out.write(chunk)
        (work / "machine.json").write_text(json.dumps(machine))
        (work / "process.json").write_text(json.dumps(process))
        fil_files = []
        for i, data in enumerate(filaments):
            path = work / f"filament{i}.json"
            path.write_text(json.dumps(data))
            fil_files.append(str(path))
        out_dir = work / "out"
        out_dir.mkdir()
        cmd = [str(BS_DIR / "bin/bambu-studio"), "--debug", "2", "--arrange", "1", "--orient", "1",
               "--slice", "0", "--outputdir", str(out_dir), "--export-3mf", "sliced.gcode.3mf",
               "--load-settings", f"{work / 'machine.json'};{work / 'process.json'}",
               "--load-filaments", ";".join(fil_files)]
        if opts.scale != 100:
            cmd += ["--scale", str(opts.scale / 100)]
        if opts.copies > 1:
            cmd += ["--clone-objects", str(opts.copies)]
        cmd.append(str(model))
        with _busy:
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_S, cwd=work,
                                      env={**os.environ, "LC_ALL": "C", "HOME": str(work)})
            except subprocess.TimeoutExpired:
                raise HTTPException(504, f"Slicing took longer than {TIMEOUT_S} s") from None
        result = out_dir / "sliced.gcode.3mf"
        info = {}
        if (out_dir / "result.json").exists():
            info = json.loads((out_dir / "result.json").read_text())
        if proc.returncode != 0 or not result.exists():
            reason = info.get("error_string") or (proc.stderr or proc.stdout).strip().splitlines()[-1:] or "onbekende fout"
            raise HTTPException(422, f"Slicing failed: {reason}")
        return Response(result.read_bytes(), media_type="application/octet-stream")
