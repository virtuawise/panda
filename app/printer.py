"""Talking to a Bambu Lab printer over its local protocol.

MQTT (TLS, port 8883) for status and commands, implicit FTPS (port 990) for
uploading sliced .3mf files. Requires LAN-only + Developer mode on the printer
for commands to be accepted.
"""

from __future__ import annotations

import copy
import ftplib
import hashlib
import json
import logging
import os
import shutil
import socket
import ssl
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import paho.mqtt.client as mqtt

log = logging.getLogger("printer")

SPEED_LEVELS = {"silent": "1", "standard": "2", "sport": "3", "ludicrous": "4"}


def deep_merge(dst: dict, src: dict) -> dict:
    """Merge partial status reports (P-series printers send deltas)."""
    for key, value in src.items():
        if isinstance(value, dict) and isinstance(dst.get(key), dict):
            deep_merge(dst[key], value)
        else:
            dst[key] = value
    return dst


def _insecure_context() -> ssl.SSLContext:
    # The printer uses a certificate signed by Bambu's own CA, not a public one.
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


class ImplicitFTPS(ftplib.FTP_TLS):
    """FTPS with implicit TLS and TLS session reuse on the data channel."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._sock: socket.socket | None = None

    @property
    def sock(self):  # type: ignore[override]
        return self._sock

    @sock.setter
    def sock(self, value):
        if value is not None and not isinstance(value, ssl.SSLSocket):
            value = self.context.wrap_socket(value)
        self._sock = value

    def ntransfercmd(self, cmd, rest=None):
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(
                conn, server_hostname=self.host, session=self.sock.session
            )
        return conn, size

    def storbinary_tls(self, cmd: str, fp, blocksize: int = 65536) -> str:
        # The printer only accepts the upload when the data channel is closed with a proper
        # TLS close_notify (unwrap); closing it abruptly gives "426 Failure reading network stream".
        self.voidcmd("TYPE I")
        conn = self.transfercmd(cmd)
        try:
            while buf := fp.read(blocksize):
                conn.sendall(buf)
            try:
                conn = conn.unwrap()
            except (OSError, ssl.SSLError):
                pass  # the peer may already have closed its side
        finally:
            conn.close()
        return self.voidresp()


class BambuPrinter:
    mock = False

    def __init__(self, host: str, serial: str, access_code: str, url_template: str):
        self.host = host
        self.serial = serial
        self.access_code = access_code
        self.url_template = url_template
        self.state: dict[str, Any] = {}
        self.connected = False
        self.last_update = 0.0
        self.last_error: str | None = None
        self._lock = threading.Lock()
        self._seq = 0
        self._client: mqtt.Client | None = None

    @property
    def configured(self) -> bool:
        return bool(self.host and self.serial and self.access_code)

    @property
    def camera_url(self) -> str | None:
        if not self.configured:
            return None
        # The P2S serves its camera as RTSPS on port 322 (needs "LAN mode liveview" on the printer).
        return f"rtsps://bblp:{quote(self.access_code, safe='')}@{self.host}:322/streaming/live/1"

    # -- MQTT -------------------------------------------------------------
    def start(self) -> None:
        if not self.configured:
            self.last_error = "Printer not configured (host, serial number or access code missing)"
            log.warning(self.last_error)
            return
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"bambu-print-{os.getpid()}")
        client.username_pw_set("bblp", self.access_code)
        client.tls_set_context(_insecure_context())
        client.tls_insecure_set(True)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.reconnect_delay_set(min_delay=2, max_delay=60)
        client.connect_async(self.host, 8883, keepalive=60)
        client.loop_start()
        self._client = client

    def stop(self) -> None:
        if self._client:
            self._client.loop_stop()
            self._client.disconnect()

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code.is_failure:
            self.connected = False
            self.last_error = f"MQTT connection refused: {reason_code}"
            log.error(self.last_error)
            return
        self.connected = True
        self.last_error = None
        client.subscribe(f"device/{self.serial}/report")
        self.push_all()
        log.info("Connected to printer %s", self.host)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        self.connected = False
        if reason_code.is_failure:
            self.last_error = f"MQTT connection lost: {reason_code}"
            log.warning(self.last_error)

    def _on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload)
        except ValueError:
            return
        with self._lock:
            deep_merge(self.state, data)
            self.last_update = time.time()

    def _next_seq(self) -> str:
        self._seq += 1
        return str(self._seq)

    def _publish(self, payload: dict) -> None:
        if not self._client or not self.connected:
            raise RuntimeError("Not connected to the printer")
        for section in payload.values():
            section.setdefault("sequence_id", self._next_seq())
        info = self._client.publish(f"device/{self.serial}/request", json.dumps(payload))
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(f"Publishing failed (rc={info.rc})")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self.state)

    # -- Commands ---------------------------------------------------------
    def push_all(self) -> None:
        self._publish({"pushing": {"command": "pushall", "version": 1, "push_target": 1}})

    def pause(self) -> None:
        self._publish({"print": {"command": "pause"}})

    def resume(self) -> None:
        self._publish({"print": {"command": "resume"}})

    def stop_print(self) -> None:
        self._publish({"print": {"command": "stop"}})

    def set_speed(self, level: str) -> None:
        if level not in SPEED_LEVELS:
            raise ValueError(f"Unknown speed: {level}")
        self._publish({"print": {"command": "print_speed", "param": SPEED_LEVELS[level]}})

    def set_light(self, on: bool) -> None:
        self._publish({"system": {
            "command": "ledctrl", "led_node": "chamber_light",
            "led_mode": "on" if on else "off",
            "led_on_time": 500, "led_off_time": 500, "loop_times": 0, "interval_time": 0,
        }})

    # -- Files ------------------------------------------------------------
    def upload(self, local: Path, remote_name: str) -> None:
        ftps = ImplicitFTPS(context=_insecure_context(), timeout=60)
        ftps.connect(self.host, 990)
        try:
            ftps.login("bblp", self.access_code)
            ftps.prot_p()
            with local.open("rb") as fp:
                ftps.storbinary_tls(f"STOR {remote_name}", fp)
        finally:
            try:
                ftps.quit()
            except Exception:  # noqa: BLE001 - best effort close
                ftps.close()

    def start_print(self, local: Path, remote_name: str, plate: int, *, use_ams: bool,
                    ams_mapping: list[int], bed_leveling: bool, flow_cali: bool,
                    vibration_cali: bool, timelapse: bool) -> None:
        md5 = hashlib.md5(local.read_bytes()).hexdigest()  # noqa: S324 - printer expects md5
        self._publish({"print": {
            "command": "project_file",
            "param": f"Metadata/plate_{plate}.gcode",
            "url": self.url_template.format(name=remote_name),
            "md5": md5,
            "subtask_name": remote_name.removesuffix(".3mf").removesuffix(".gcode"),
            "project_id": "0", "profile_id": "0", "task_id": "0", "subtask_id": "0",
            "bed_type": "auto",
            "bed_leveling": bed_leveling,
            "flow_cali": flow_cali,
            "vibration_cali": vibration_cali,
            "layer_inspect": False,
            "timelapse": timelapse,
            "use_ams": use_ams,
            "ams_mapping": ams_mapping if use_ams else [],
        }})


class MockPrinter(BambuPrinter):
    """Pretends to be a printer, for development and tests."""

    mock = True
    camera_url = None

    def __init__(self, storage: Path):
        super().__init__("mock", "MOCK0000", "mock", "file:///sdcard/{name}")
        self.storage = storage
        self.sent: list[dict] = []
        self._job: dict | None = None

    def start(self) -> None:
        self.storage.mkdir(parents=True, exist_ok=True)
        self.connected = True
        self.state = {"print": {
            "gcode_state": "IDLE", "mc_percent": 0, "mc_remaining_time": 0, "sdcard": True,
            "layer_num": 0, "total_layer_num": 0, "spd_lvl": 2,
            "nozzle_temper": 24.0, "nozzle_target_temper": 0,
            "bed_temper": 23.0, "bed_target_temper": 0,
            "lights_report": [{"node": "chamber_light", "mode": "off"}],
            "ams": {"tray_now": "1", "ams": [{"id": "0", "humidity_raw": "46", "temp": "24.0", "tray": [
                {"id": "0", "tray_type": "PLA", "tray_color": "FFFFFFFF"},
                {"id": "1", "tray_type": "PLA", "tray_color": "000000FF"},
                {"id": "2", "tray_type": "PETG", "tray_color": "D02020FF"},
                {"id": "3"},
            ]}]},
        }}
        self.last_update = time.time()

    def stop(self) -> None:
        pass

    def _publish(self, payload: dict) -> None:
        self.sent.append(payload)
        p = self.state["print"]
        cmd = payload.get("print", {}).get("command")
        if cmd == "project_file":
            self._job = {"start": time.time(), "duration": 120.0}
            p.update(gcode_state="RUNNING", subtask_name=payload["print"]["subtask_name"],
                     total_layer_num=100, nozzle_target_temper=220, bed_target_temper=60)
        elif cmd == "pause":
            p["gcode_state"] = "PAUSE"
        elif cmd == "resume":
            p["gcode_state"] = "RUNNING"
        elif cmd == "stop":
            p["gcode_state"] = "FAILED"
            self._job = None
        elif cmd == "print_speed":
            p["spd_lvl"] = int(payload["print"]["param"])
        if "system" in payload:
            p["lights_report"] = [{"node": "chamber_light", "mode": payload["system"]["led_mode"]}]

    def snapshot(self) -> dict[str, Any]:
        p = self.state["print"]
        if self._job and p["gcode_state"] == "RUNNING":
            frac = min(1.0, (time.time() - self._job["start"]) / self._job["duration"])
            p.update(mc_percent=int(frac * 100), layer_num=int(frac * 100),
                     mc_remaining_time=int((1 - frac) * self._job["duration"] / 60),
                     nozzle_temper=220.0, bed_temper=60.0)
            if frac >= 1.0:
                p.update(gcode_state="FINISH", nozzle_target_temper=0, bed_target_temper=0)
                self._job = None
        self.last_update = time.time()
        return copy.deepcopy(self.state)

    def upload(self, local: Path, remote_name: str) -> None:
        shutil.copyfile(local, self.storage / remote_name)
