"""Estimate the remaining filament per AMS slot.

Third-party spools have no RFID tag, so the printer reports no weight for them.
We keep an estimate per slot, deduct the slicer's per-filament usage when a print
ends, and forget it when a different spool (type/colour) shows up in a slot.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

DEFAULT_SPOOL_G = 1000.0
# A print command is given a while to show up as RUNNING before we give up on it.
START_GRACE_S = 600
ACTIVE_STATES = ("RUNNING", "PREPARE", "PAUSE")
ENDED_STATES = ("FINISH", "FAILED", "IDLE")


def signature(tray_type: str, color: str) -> str:
    return f"{tray_type}:{color}" if tray_type else ""


class SpoolStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._data: dict = {"slots": {}, "active": None}
        if path.exists():
            try:
                self._data = json.loads(path.read_text())
            except ValueError:
                pass

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data))
        tmp.replace(self.path)

    def view(self, slot: int) -> dict | None:
        with self._lock:
            rec = self._data["slots"].get(str(slot))
            if not rec or rec.get("remaining_g") is None:
                return None
            return {"initial_g": rec["initial_g"], "remaining_g": rec["remaining_g"]}

    def set(self, slot: int, remaining_g: float, initial_g: float | None, sig: str) -> None:
        with self._lock:
            old = self._data["slots"].get(str(slot), {})
            self._data["slots"][str(slot)] = {
                "initial_g": initial_g or old.get("initial_g") or DEFAULT_SPOOL_G,
                "remaining_g": round(remaining_g, 1),
                "signature": sig,
                "updated": time.time(),
            }
            self._save()

    def sync_trays(self, trays: list[dict]) -> None:
        """Forget the estimate of a slot when a different spool is loaded."""
        with self._lock:
            changed = False
            for tray in trays:
                sig = signature(tray["type"], tray["color"])
                rec = self._data["slots"].get(str(tray["slot"]))
                # An empty slot keeps its record: the same spool may be put back.
                if rec and sig and rec.get("signature") and rec["signature"] != sig:
                    rec.update(remaining_g=None, signature=sig, updated=time.time())
                    changed = True
            if changed:
                self._save()

    def start_job(self, file: str, plate: int, usage: dict[int, float]) -> None:
        with self._lock:
            self._data["active"] = {
                "file": file, "plate": plate, "usage": {str(s): g for s, g in usage.items()},
                "started": time.time(), "seen_running": False, "percent": 0,
            }
            self._save()

    def tick(self, gcode_state: str | None, percent: int | None) -> dict | None:
        """Follow the active job; deduct filament once and return a history entry when it ends."""
        with self._lock:
            job = self._data["active"]
            if not job:
                return None
            if gcode_state in ACTIVE_STATES:
                if not job["seen_running"] or (percent is not None and percent != job["percent"]):
                    job["seen_running"] = True
                    job["percent"] = percent if percent is not None else job["percent"]
                    self._save()
                return None
            if gcode_state not in ENDED_STATES:
                return None
            if not job["seen_running"]:
                # The state still shows the previous print right after the command.
                if time.time() - job["started"] > START_GRACE_S:
                    self._data["active"] = None
                    self._save()
                return None
            finished = gcode_state == "FINISH"
            fraction = 1.0 if finished else (job["percent"] or 0) / 100
            used = {}
            for slot, grams in job["usage"].items():
                amount = round(grams * fraction, 1)
                used[slot] = amount
                rec = self._data["slots"].get(slot)
                if rec and rec.get("remaining_g") is not None:
                    rec["remaining_g"] = round(max(0.0, rec["remaining_g"] - amount), 1)
            self._data["active"] = None
            self._save()
            return {"time": time.time(), "file": job["file"], "plate": job["plate"],
                    "result": "finished" if finished else "stopped",
                    "percent": 100 if finished else job["percent"], "used_g": used}
