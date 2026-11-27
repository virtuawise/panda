import io
import json
import os
import time
import zipfile

os.environ["MOCK_PRINTER"] = "1"

import pytest
from fastapi.testclient import TestClient

SLICE_INFO = """<?xml version="1.0" encoding="UTF-8"?>
<config><plate>
  <metadata key="index" value="1"/><metadata key="prediction" value="3720"/>
  <metadata key="weight" value="42.5"/>
  <filament id="1" type="PLA" color="#FFFFFF" used_g="42.5"/>
</plate></config>"""


def make_3mf(sliced=True):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("3D/3dmodel.model", "<model/>")
        if sliced:
            zf.writestr("Metadata/plate_1.gcode", "G28\n")
            zf.writestr("Metadata/plate_1.png", b"\x89PNG fake")
            zf.writestr("Metadata/slice_info.config", SLICE_INFO)
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    import app.main as m
    monkeypatch.setattr(m, "DATA_DIR", tmp_path)
    monkeypatch.setattr(m, "FILES_DIR", tmp_path / "files")
    monkeypatch.setattr(m, "MODELS_DIR", tmp_path / "models")
    (tmp_path / "models").mkdir()
    monkeypatch.setattr(m, "JOBS_LOG", tmp_path / "jobs.jsonl")
    m.printer.storage = tmp_path / "sd"
    from app.spools import SpoolStore
    m.spools = SpoolStore(tmp_path / "spools.json")
    with TestClient(m.app) as c:
        yield c, m


def test_status_mock(client):
    c, _ = client
    s = c.get("/api/status").json()
    assert s["connected"] and s["mock"] and s["state"] == "IDLE"
    assert len(s["ams"]) == 4 and s["ams"][2]["type"] == "PETG"


def test_upload_rejects_unsliced(client):
    c, _ = client
    r = c.post("/api/files", files={"file": ("model.3mf", make_3mf(False))})
    assert r.status_code == 422 and "not sliced" in r.json()["detail"]


def test_upload_rejects_bad_name(client):
    c, _ = client
    r = c.post("/api/files", files={"file": ("../evil.txt", b"x")})
    assert r.status_code == 400


def test_full_print_flow(client):
    c, m = client
    r = c.post("/api/files", files={"file": ("knop je.gcode.3mf", make_3mf())})
    assert r.status_code == 200, r.text
    name = r.json()["name"]
    assert name == "knop_je.gcode.3mf"
    files = c.get("/api/files").json()
    assert files[0]["plates"][0]["prediction_s"] == 3720
    assert c.get(f"/api/files/{name}/plates/1/thumbnail").status_code == 200

    r = c.post("/api/print", json={"file": name, "plate": 2})
    assert r.status_code == 400

    r = c.post("/api/print", json={"file": name, "plate": 1, "use_ams": True, "ams_mapping": [2]})
    assert r.status_code == 200, r.text
    sent = m.printer.sent[-1]["print"]
    assert sent["command"] == "project_file"
    assert sent["param"] == "Metadata/plate_1.gcode"
    assert sent["url"] == f"file:///sdcard/{name}"
    assert sent["ams_mapping"] == [2] and sent["use_ams"] is True
    assert (m.printer.storage / name).exists()
    assert c.get("/api/status").json()["state"] == "RUNNING"

    # busy printer refuses a second job
    assert c.post("/api/print", json={"file": name}).status_code == 409

    assert c.post("/api/control", json={"action": "pause"}).status_code == 200
    assert c.get("/api/status").json()["state"] == "PAUSE"
    assert c.post("/api/control", json={"action": "speed", "value": "sport"}).status_code == 200
    assert c.get("/api/status").json()["speed"] == "sport"
    assert c.post("/api/control", json={"action": "speed", "value": "warp"}).status_code == 400
    assert c.post("/api/control", json={"action": "light_on"}).status_code == 200
    assert c.get("/api/status").json()["light"] == "on"
    assert c.post("/api/control", json={"action": "stop"}).status_code == 200

    jobs = c.get("/api/jobs").json()
    assert jobs[0]["result"] == "sent" and jobs[0]["file"] == name
    assert c.delete(f"/api/files/{name}").status_code == 200


def test_unconfigured_real_printer():
    from app.printer import BambuPrinter
    p = BambuPrinter("192.0.2.10", "X", "", "file:///sdcard/{name}")
    p.start()
    assert not p.configured and "access code" in p.last_error


def test_camera(client):
    c, _ = client
    assert c.get("/api/status").json()["camera"] is False
    assert c.get("/api/camera/snapshot").status_code == 404
    assert c.get("/api/camera/stream").status_code == 404

    from app.main import camera_cmd
    from app.printer import BambuPrinter
    url = BambuPrinter("192.0.2.10", "X", "12 34", "").camera_url
    assert url == "rtsps://bblp:12%2034@192.0.2.10:322/streaming/live/1"
    assert camera_cmd(url, "-frames:v", "1")[-2:] == ["-frames:v", "1"]


def test_slice_flow(client, monkeypatch):
    c, m = client
    assert c.post("/api/models", files={"file": ("../x.txt", b"x")}).status_code == 400
    assert c.post("/api/models", files={"file": ("my part.STL", b"solid x")}).json()["name"] == "my_part.STL"
    assert c.get("/api/models").json()[0]["name"] == "my_part.STL"
    assert c.get("/api/models/my_part.STL/raw").content == b"solid x"
    assert c.post("/api/slice", json={"model": "my_part.STL"}).status_code == 503  # no slicer configured

    calls = []

    class Resp:
        status_code = 200
        content = make_3mf()

        def json(self):
            return {"filaments": [
                {"name": "Bambu PETG HF @BBL P2S", "id": "GFG96", "type": "PETG", "vendor": "Bambu Lab"},
                {"name": "Generic PETG @BBL P2S", "id": "GFG99", "type": "PETG", "vendor": "Generic"},
                {"name": "Generic PLA @BBL P2S", "id": "GFL99", "type": "PLA", "vendor": "Generic"}]}

    def fake(method, path, **kw):
        calls.append((method, path, kw))
        return Resp()

    monkeypatch.setattr(m, "call_slicer", fake)
    monkeypatch.setattr(m, "SLICER_URL", "http://slicer")
    job = c.post("/api/slice", json={"model": "my_part.STL", "slot": 2, "infill": 20, "copies": 2}).json()["job"]
    for _ in range(100):
        state = c.get(f"/api/slice/{job}").json()
        if state["status"] != "running":
            break
        time.sleep(0.05)
    assert state["status"] == "done", state
    r = state["result"]
    assert r["name"] == "my_part.gcode.3mf" and r["filament_profile"] == "Generic PETG @BBL P2S"
    options = json.loads(calls[-1][2]["data"]["options"])
    assert options["filaments"] == ["Generic PETG @BBL P2S"] and options["infill"] == 20 and options["copies"] == 2
    assert [f["name"] for f in c.get("/api/files").json()] == ["my_part.gcode.3mf"]
    assert c.get("/api/slice/nope").status_code == 404
    assert c.delete("/api/models/my_part.STL").status_code == 200


def test_no_sdcard_blocks_print(client):
    c, m = client
    name = c.post("/api/files", files={"file": ("a.gcode.3mf", make_3mf())}).json()["name"]
    m.printer.state["print"]["sdcard"] = False
    sent_before = len(m.printer.sent)
    r = c.post("/api/print", json={"file": name})
    assert r.status_code == 409 and "SD card" in r.json()["detail"]
    assert c.get("/api/status").json()["sdcard"] is False
    assert len(m.printer.sent) == sent_before


def test_deep_merge():
    from app.printer import deep_merge
    d = {"print": {"a": 1, "b": {"c": 2}}}
    deep_merge(d, {"print": {"b": {"d": 3}, "e": 4}})
    assert d == {"print": {"a": 1, "b": {"c": 2, "d": 3}, "e": 4}}


def test_filament_tracking(client):
    c, m = client
    s = c.get("/api/status").json()
    assert s["ams"][2]["spool"] is None
    assert s["ams"][1]["active"] and s["ams"][1]["humidity"] == 46

    assert c.put("/api/spools/1", json={"remaining_g": 500, "initial_g": 1000}).json()["remaining_g"] == 500
    assert c.put("/api/spools/9", json={"remaining_g": 5}).status_code == 404
    assert c.put("/api/spools/1", json={"remaining_g": -1}).status_code == 422

    name = c.post("/api/files", files={"file": ("a.gcode.3mf", make_3mf())}).json()["name"]
    assert c.post("/api/print", json={"file": name, "use_ams": True, "ams_mapping": [1]}).status_code == 200

    # The printer still reports the previous state right after the command: nothing is deducted
    m.spools.tick("FINISH", 100)
    assert m.spools.view(1)["remaining_g"] == 500

    m.spools.tick("RUNNING", 50)
    entry = m.spools.tick("FINISH", 100)
    assert entry["result"] == "finished" and entry["used_g"] == {"1": 42.5}
    assert m.spools.view(1)["remaining_g"] == 457.5
    assert m.spools.tick("FINISH", 100) is None


def test_stopped_print_deducts_proportionally(client):
    c, m = client
    c.put("/api/spools/0", json={"remaining_g": 100, "initial_g": 1000})
    name = c.post("/api/files", files={"file": ("a.gcode.3mf", make_3mf())}).json()["name"]
    c.post("/api/print", json={"file": name, "use_ams": True, "ams_mapping": [0]})
    m.spools.tick("RUNNING", 40)
    entry = m.spools.tick("FAILED", 40)
    assert entry["result"] == "stopped" and entry["used_g"] == {"0": 17.0}
    assert m.spools.view(0)["remaining_g"] == 83.0


def test_new_spool_resets_estimate(client):
    c, m = client
    c.put("/api/spools/2", json={"remaining_g": 300})
    trays = m.parse_trays(m.printer.snapshot()["print"])
    m.spools.sync_trays(trays)
    assert m.spools.view(2)["remaining_g"] == 300
    trays[2]["color"] = "00FF00"
    m.spools.sync_trays(trays)
    assert m.spools.view(2) is None
