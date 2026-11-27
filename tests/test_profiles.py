import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "slicer"))

from profiles import Profiles  # noqa: E402


def write(root: Path, kind: str, **data):
    (root / kind).mkdir(exist_ok=True)
    (root / kind / f"{data['name']}.json").write_text(json.dumps(data))


def test_include_templates_are_merged(tmp_path):
    write(tmp_path, "machine", name="common", machine_start_gcode="")
    write(tmp_path, "machine", name="tpl start", instantiation="false", machine_start_gcode="G28 ; real P2S start")
    write(tmp_path, "machine", name="tpl end", instantiation="false", machine_end_gcode="M104 S0")
    write(tmp_path, "machine", name="Bambu Lab P2S 0.4 nozzle", inherits="common", instantiation="true",
          include=["tpl start", "tpl end"])
    flat = Profiles(tmp_path).resolve("machine", "Bambu Lab P2S 0.4 nozzle")
    assert flat["machine_start_gcode"] == "G28 ; real P2S start" and flat["machine_end_gcode"] == "M104 S0"
    assert flat["name"] == "Bambu Lab P2S 0.4 nozzle" and flat["instantiation"] == "true"
    assert "include" not in flat and "inherits" not in flat


def test_inherits_chain_is_flattened(tmp_path):
    write(tmp_path, "machine", name="Bambu Lab P2S 0.4 nozzle")
    write(tmp_path, "filament", name="base", instantiation="false", filament_density=["1.24"],
          filament_type=["PLA"], compatible_printers=[])
    write(tmp_path, "filament", name="Generic PLA @BBL P2S", inherits="base", filament_id="GFL99",
          compatible_printers=["Bambu Lab P2S 0.4 nozzle"])
    write(tmp_path, "process", name="0.20mm Standard @BBL P2S", layer_height="0.2",
          compatible_printers=["Bambu Lab P2S 0.4 nozzle"])
    p = Profiles(tmp_path)

    flat = p.resolve("filament", "Generic PLA @BBL P2S")
    assert flat["filament_density"] == ["1.24"] and "inherits" not in flat

    # Abstract base profiles are not offered, compatible ones are
    assert [f["name"] for f in p.filament_presets("0.4")] == ["Generic PLA @BBL P2S"]
    assert p.filament_presets("0.4")[0]["type"] == "PLA"
    assert p.process_presets("0.4") == [{"name": "0.20mm Standard @BBL P2S", "layer_height": 0.2}]
    assert p.process_presets("0.6") == []
