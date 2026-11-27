"""Read plate information from a sliced Bambu .3mf (.gcode.3mf)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

PLATE_RE = re.compile(r"^Metadata/plate_(\d+)\.gcode$")


class NotSlicedError(ValueError):
    pass


def read_plates(path: Path) -> list[dict]:
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise NotSlicedError("Not a valid .3mf file") from exc
    with zf:
        names = set(zf.namelist())
        numbers = sorted(int(m.group(1)) for n in names if (m := PLATE_RE.match(n)))
        if not numbers:
            raise NotSlicedError(
                "This file is not sliced. In Bambu Studio use "
                "'Export plate sliced file' (.gcode.3mf)."
            )
        info = _slice_info(zf) if "Metadata/slice_info.config" in names else {}
        plates = []
        for n in numbers:
            meta = info.get(n, {})
            plates.append({
                "index": n,
                "thumbnail": f"Metadata/plate_{n}.png" in names,
                "prediction_s": meta.get("prediction"),
                "weight_g": meta.get("weight"),
                "filaments": meta.get("filaments", []),
            })
        return plates


def read_thumbnail(path: Path, plate: int) -> bytes | None:
    with zipfile.ZipFile(path) as zf:
        try:
            return zf.read(f"Metadata/plate_{plate}.png")
        except KeyError:
            return None


def _slice_info(zf: zipfile.ZipFile) -> dict[int, dict]:
    try:
        root = ET.fromstring(zf.read("Metadata/slice_info.config"))
    except ET.ParseError:
        return {}
    out: dict[int, dict] = {}
    for plate in root.iter("plate"):
        meta = {m.get("key"): m.get("value") for m in plate.findall("metadata")}
        try:
            index = int(meta.get("index", ""))
        except ValueError:
            continue
        out[index] = {
            "prediction": _num(meta.get("prediction")),
            "weight": _num(meta.get("weight")),
            "filaments": [
                {
                    "id": int(f.get("id", "0")),
                    "type": f.get("type", ""),
                    "color": f.get("color", ""),
                    "used_g": _num(f.get("used_g")),
                }
                for f in plate.findall("filament")
            ],
        }
    return out


def _num(value: str | None) -> float | None:
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None
