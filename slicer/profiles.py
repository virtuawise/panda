"""Bambu Studio system profiles: resolve `inherits` and `include` into flat settings files.

The CLI does not merge profiles by itself, so a profile like "0.20mm Standard @BBL P2S"
would miss most of its values (e.g. filament density 0). Machine profiles also pull in
their start/end/filament-change G-code from separate "template" presets via `include`.
"""

from __future__ import annotations

import ast
import json
from functools import lru_cache
from pathlib import Path

KINDS = ("machine", "process", "filament")
# Own keys of a preset that must not leak from parents or included templates
META_KEYS = ("inherits", "include")


def _names(value) -> list[str]:
    if isinstance(value, str):
        try:
            value = ast.literal_eval(value)
        except (ValueError, SyntaxError):
            return [value]
    return [str(v) for v in value or []]


class Profiles:
    def __init__(self, root: Path):
        self.raw: dict[str, dict[str, dict]] = {kind: {} for kind in KINDS}
        for kind in KINDS:
            for path in sorted((root / kind).glob("*.json")):
                try:
                    data = json.loads(path.read_text())
                except ValueError:
                    continue
                if isinstance(data, dict) and data.get("name"):
                    self.raw[kind][data["name"]] = data

    def _flatten(self, kind: str, name: str, trail: tuple[str, ...] = ()) -> dict:
        if name in trail:
            raise ValueError(f"Circular inherits/include in {kind} profile {name!r}")
        data = self.raw[kind].get(name)
        if data is None:
            raise KeyError(f"{kind} profile not found: {name}")
        trail += (name,)
        flat: dict = {}
        if data.get("inherits"):
            flat.update(self._flatten(kind, data["inherits"], trail))
        for included in _names(data.get("include")):
            flat.update(self._flatten(kind, included, trail))
        flat.update({k: v for k, v in data.items() if k not in META_KEYS})
        return flat

    @lru_cache(maxsize=None)
    def _resolve(self, kind: str, name: str) -> str:
        return json.dumps(self._flatten(kind, name))

    def resolve(self, kind: str, name: str) -> dict:
        return json.loads(self._resolve(kind, name))

    def machine_name(self, nozzle: str) -> str:
        return f"Bambu Lab P2S {nozzle} nozzle"

    def _compatible(self, kind: str, machine: str) -> list[tuple[str, dict]]:
        out = []
        for name, data in self.raw[kind].items():
            if data.get("instantiation") == "false":
                continue
            flat = self.resolve(kind, name)
            if machine in (flat.get("compatible_printers") or []):
                out.append((name, flat))
        return out

    def process_presets(self, nozzle: str) -> list[dict]:
        rows = [{"name": n, "layer_height": float(f.get("layer_height", 0) or 0)}
                for n, f in self._compatible("process", self.machine_name(nozzle))]
        return sorted(rows, key=lambda r: (r["layer_height"], r["name"]))

    def filament_presets(self, nozzle: str) -> list[dict]:
        rows = []
        for name, flat in self._compatible("filament", self.machine_name(nozzle)):
            kind = flat.get("filament_type") or [""]
            vendor = flat.get("filament_vendor") or [""]
            rows.append({"name": name, "id": flat.get("filament_id", ""),
                         "type": kind[0] if isinstance(kind, list) else kind,
                         "vendor": vendor[0] if isinstance(vendor, list) else vendor})
        return sorted(rows, key=lambda r: (r["type"], r["vendor"], r["name"]))
