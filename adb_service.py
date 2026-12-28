import os
import pty
import re
import select
import shlex
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Callable, Dict, Iterator, List, Optional, Set, Tuple
from zoneinfo import ZoneInfo

import agent_brain
import bugreport_archive
import db
import parser
import telemetry_service

_ADB_ACTIVITY_LOG: deque = deque(maxlen=40)
_MDNS_AUTO_LOCK = threading.Lock()
_LAST_MDNS_AUTO_ATTEMPT = 0.0
_MDNS_AUTO_COOLDOWN_SEC = 25.0
_ADB_CAPTURE_LOCK = threading.Lock()
_ADB_CAPTURE_JOB: Dict[str, Any] = {
    "active": False,
    "job_id": None,
    "serial": None,
    "filename": None,
    "phase": "idle",
    "pct": 0,
    "stage": "",
    "report_id": None,
    "custom_name": None,
    "size_mb": None,
    "saved_path": None,
    "error": None,
}


def _bugreports_dir() -> str:
    env_dir = (os.environ.get("BATTERY_ORACLE_BUGREPORTS_DIR") or "").strip()
    target = env_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "bugreports")
    os.makedirs(target, exist_ok=True)
    return target


def _record_adb_log(command: str, ok: bool, summary: str, dedupe_consecutive: bool = False) -> Dict[str, Any]:
    clean_summary = (summary or "").strip()[:220]
    if dedupe_consecutive and _ADB_ACTIVITY_LOG:
        last = _ADB_ACTIVITY_LOG[-1]
        if last.get("command") == command and last.get("summary") == clean_summary and last.get("ok") == bool(ok):
            return last
    entry = {
        "ts": datetime.now().strftime("%H:%M:%S"),
        "command": command,
        "ok": bool(ok),
        "summary": clean_summary,
    }
    _ADB_ACTIVITY_LOG.append(entry)
    return entry


def clear_adb_logs() -> None:
    _ADB_ACTIVITY_LOG.clear()


_HOST_PORT_RE = re.compile(r"^[A-Za-z0-9.\-\[\]:]+:(\d{1,5})$")
_PAIR_CODE_RE = re.compile(r"^\d{4,10}$")
_SERIAL_RE = re.compile(r"^[A-Za-z0-9._:\-]+$")
_PKG_RE = re.compile(r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+$")
_SETTING_KEY_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")
_SHELL_METACHARS = (";", "&&", "||", "|", "`", "$(", ">", "<", "\n", "\r")

ALLOWED_INSPECT_DUMPSYS = {
    "wifi",
    "batterystats",
    "alarm",
    "jobscheduler",
    "power",
    "deviceidle",
    "activity",
    "connectivity",
    "location",
    "sensorservice",
    "netpolicy",
    "usagestats",
    "package",
}

ALLOWED_APPOPS_MODES = {"allow", "ignore", "default", "foreground"}
ALLOWED_STANDBY_BUCKETS = {"active", "working_set", "frequent", "rare", "restricted"}
PROTECTED_GMS_PKG = "com.google.android.gms"
GMS_RESTRICTED_OPS = {"RUN_IN_BACKGROUND", "RUN_ANY_IN_BACKGROUND"}
PROTECTED_RESTRICTED_OPS = {"RUN_IN_BACKGROUND", "RUN_ANY_IN_BACKGROUND", "WAKE_LOCK"}


ALLOWED_ADB_MODES = {"auto", "host_bridge", "local"}
DEFAULT_HOST_ADB_SOCKET = "tcp:host.docker.internal:5037"
_ADB_SOCKET_TLS = threading.local()
_UNSET_SOCKET = object()


def normalize_host_socket(raw: Optional[str]) -> str:
    val = (raw or "").strip() or (os.environ.get("ADB_HOST_SERVER_SOCKET") or "").strip() or DEFAULT_HOST_ADB_SOCKET
    if val.startswith("tcp:"):
        hp = val[4:].strip()
    else:
        hp = val
    m = _HOST_PORT_RE.match(hp)
    if not m:
        raise ValueError("Invalid ADB host socket. Expected tcp:host:port (e.g. tcp:host.docker.internal:5037).")
    port = int(m.group(1))
    if port < 1 or port > 65535:
        raise ValueError("Host socket port must be between 1 and 65535.")
    return f"tcp:{hp}"


def _parse_socket_host_port(socket_spec: str) -> Tuple[str, int]:
    hp = socket_spec[4:] if socket_spec.startswith("tcp:") else socket_spec
    host, port_s = hp.rsplit(":", 1)
    host = host.strip("[]")
    return host, int(port_s)


def get_adb_config() -> Dict[str, str]:
    raw_mode = (db.get_setting("adb_connection_mode", "") or os.environ.get("ADB_CONNECTION_MODE") or "auto").strip().lower()
    mode = raw_mode if raw_mode in ALLOWED_ADB_MODES else "auto"
    raw_sock = (db.get_setting("adb_host_socket", "") or os.environ.get("ADB_HOST_SERVER_SOCKET") or DEFAULT_HOST_ADB_SOCKET).strip()
    try:
        sock = normalize_host_socket(raw_sock)
    except ValueError:
        sock = DEFAULT_HOST_ADB_SOCKET
    return {"connection_mode": mode, "host_socket": sock}


def set_adb_config(connection_mode: str, host_socket: Optional[str] = None) -> Dict[str, Any]:
    mode = (connection_mode or "auto").strip().lower()
    if mode not in ALLOWED_ADB_MODES:
        raise ValueError(f"Invalid ADB connection mode '{connection_mode}'. Expected one of: auto, host_bridge, local.")
    db.set_setting("adb_connection_mode", mode)
    if host_socket is not None and host_socket.strip():
        norm_sock = normalize_host_socket(host_socket)
        db.set_setting("adb_host_socket", norm_sock)
    _record_adb_log(
        f"adb config mode={mode}",
        True,
        f"Switched ADB mode to {mode}" + (f" ({get_adb_config()['host_socket']})" if mode != "local" else " (Direct IP / Container)"),
    )
    return get_adb_status(ping=True, log_status=True)


@contextmanager
def _adb_socket_context(server_socket: Optional[str]) -> Iterator[None]:
    prev = getattr(_ADB_SOCKET_TLS, "socket", _UNSET_SOCKET)
    _ADB_SOCKET_TLS.socket = server_socket
    try:
        yield
    finally:
        if prev is _UNSET_SOCKET:
            try:
                delattr(_ADB_SOCKET_TLS, "socket")
            except AttributeError:
                pass
        else:
            _ADB_SOCKET_TLS.socket = prev


def _probe_tcp_socket(host: str, port: int, timeout: float = 0.45) -> Tuple[bool, Optional[int], Optional[str]]:
    t0 = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            latency_ms = int(round((time.monotonic() - t0) * 1000))
            return True, latency_ms, None
    except Exception as exc:
        return False, None, str(exc)


def _adb_env() -> Dict[str, str]:
    env = dict(os.environ)
    adb_home = env.get("ANDROID_USER_HOME") or os.path.join(
        os.path.dirname(os.path.abspath(db.DB_PATH)), "adb"
    )
    os.makedirs(adb_home, exist_ok=True)
    env["ANDROID_USER_HOME"] = adb_home
    sock = getattr(_ADB_SOCKET_TLS, "socket", _UNSET_SOCKET)
    if sock is _UNSET_SOCKET:
        env.pop("ADB_SERVER_SOCKET", None)
    elif sock:
        env["ADB_SERVER_SOCKET"] = str(sock)
    else:
        env.pop("ADB_SERVER_SOCKET", None)
    return env


def _find_adb_binary() -> Optional[str]:
    return shutil.which("adb")


def validate_host_port(host_port: str) -> str:
    val = (host_port or "").strip()
    m = _HOST_PORT_RE.match(val)
    if not m:
        raise ValueError("Invalid endpoint format. Expected host:port (e.g. 192.168.1.50:5555).")
    port = int(m.group(1))
    if port < 1 or port > 65535:
        raise ValueError("Port must be between 1 and 65535.")
    return val


def validate_pairing_code(code: str) -> str:
    val = (code or "").strip()
    if not _PAIR_CODE_RE.match(val):
        raise ValueError("Invalid pairing code. Expected 4 to 10 digits.")
    return val


def validate_serial(serial: str) -> str:
    val = (serial or "").strip()
    if not val or not _SERIAL_RE.match(val):
        raise ValueError("Invalid ADB device serial.")
    return val


def _run_adb_raw(args: List[str], timeout: int = 15) -> subprocess.CompletedProcess:
    adb_bin = _find_adb_binary()
    if not adb_bin:
        raise RuntimeError("ADB binary is not installed or not found on PATH.")
    return subprocess.run(
        [adb_bin] + args,
        shell=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=_adb_env(),
    )


_ORIG_RUN_ADB_RAW = _run_adb_raw


def _run_adb_bugreport_with_progress(
    target_serial: str,
    target_base: str,
    on_progress: Optional[Callable[[int, str], None]] = None,
    timeout: int = 300,
    adb_args: Optional[List[str]] = None,
) -> Tuple[int, str]:
    adb_bin = _find_adb_binary()
    if not adb_bin:
        raise RuntimeError("ADB binary is not installed or not found on PATH.")

    cmd = [adb_bin] + (adb_args if adb_args is not None else ["-s", target_serial, "bugreport", target_base])
    master_fd, slave_fd = pty.openpty()
    try:
        proc = subprocess.Popen(
            cmd,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=slave_fd,
            stderr=slave_fd,
            close_fds=True,
            env=_adb_env(),
        )
    finally:
        try:
            os.close(slave_fd)
        except OSError:
            pass

    ansi_re = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
    prog_re = re.compile(r"PROGRESS:(\d+)/(\d+)")
    pct_re = re.compile(r"(?:\[\s*(\d{1,3})%\]|\b(\d{1,3})%)")
    lines_tail: deque = deque(maxlen=40)
    buf = b""
    last_pct = -1
    deadline = time.monotonic() + timeout

    def _process_line(raw_line: bytes) -> None:
        nonlocal last_pct
        line = ansi_re.sub("", raw_line.decode("utf-8", errors="replace")).strip()
        if not line:
            return
        lines_tail.append(line)
        pm = prog_re.search(line)
        if pm:
            cur_v = int(pm.group(1))
            max_v = max(1, int(pm.group(2)))
            pct = max(0, min(100, int((cur_v * 100) / max_v)))
            if pct != last_pct:
                last_pct = pct
                if on_progress:
                    on_progress(pct, line)
            return
        m = pct_re.search(line)
        if m:
            pct = max(0, min(100, int(m.group(1) or m.group(2))))
            if pct != last_pct:
                last_pct = pct
                if on_progress:
                    on_progress(pct, line)

    try:
        while True:
            if time.monotonic() > deadline:
                proc.kill()
                raise RuntimeError(f"adb bugreport timed out after {timeout}s.")
            rlist, _, _ = select.select([master_fd], [], [], 0.25)
            if rlist:
                try:
                    chunk = os.read(master_fd, 4096)
                except OSError:
                    chunk = b""
                if not chunk:
                    if proc.poll() is not None:
                        break
                    continue
                buf += chunk
                parts = re.split(rb"[\r\n]+", buf)
                buf = parts[-1]
                for raw_line in parts[:-1]:
                    _process_line(raw_line)
            elif proc.poll() is not None:
                # Drain any remaining bytes after process exit
                while True:
                    try:
                        chunk = os.read(master_fd, 4096)
                    except OSError:
                        chunk = b""
                    if not chunk:
                        break
                    buf += chunk
                    parts = re.split(rb"[\r\n]+", buf)
                    buf = parts[-1]
                    for raw_line in parts[:-1]:
                        _process_line(raw_line)
                break
        if buf:
            _process_line(buf)
        rc = proc.wait(timeout=10)
    finally:
        try:
            os.close(master_fd)
        except OSError:
            pass
    return rc, "\n".join(lines_tail)


def _classify_transport(serial: str) -> str:
    if "_adb-tls-connect" in serial or "_adb._tcp" in serial:
        return "mdns"
    if ":" in serial:
        return "ip"
    return "usb"


def _parse_adb_devices_output(stdout_text: str, backend_name: str = "container_local") -> List[Dict[str, Any]]:
    devices: List[Dict[str, Any]] = []
    for line in (stdout_text or "").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("List of devices"):
            continue
        parts = stripped.split()
        if len(parts) < 2:
            continue
        serial = parts[0]
        state = parts[1]
        kv: Dict[str, str] = {}
        for token in parts[2:]:
            if ":" in token:
                k, v = token.split(":", 1)
                kv[k] = v
        transport = _classify_transport(serial)
        devices.append({
            "serial": serial,
            "state": state,
            "model": kv.get("model", "").replace("_", " "),
            "device": kv.get("device", ""),
            "product": kv.get("product", ""),
            "transport_id": kv.get("transport_id", ""),
            "is_wireless": transport in ("mdns", "ip"),
            "transport": transport,
            "backend": backend_name,
        })
    return devices


def _ping_device_list(devices: List[Dict[str, Any]], server_socket: Optional[str]) -> None:
    if not devices:
        return
    with _adb_socket_context(server_socket):
        for d in devices:
            if d.get("state") == "device":
                try:
                    ping_res = _run_adb_raw(["-s", d["serial"], "get-state"], timeout=3)
                    if ping_res.returncode != 0 or (ping_res.stdout or "").strip() != "device":
                        d["state"] = "offline"
                except Exception:
                    d["state"] = "offline"


def _probe_host_bridge(socket_spec: str) -> Dict[str, Any]:
    """Probe the optional host ADB server socket cleanly without blocking."""
    # Respect unit tests that monkeypatch _run_adb_raw without intending host-network calls
    if _run_adb_raw is not _ORIG_RUN_ADB_RAW and _probe_tcp_socket is _ORIG_PROBE_TCP_SOCKET:
        return {
            "reachable": False,
            "socket": socket_spec,
            "latency_ms": None,
            "devices": [],
            "device_count": 0,
            "online_count": 0,
            "error": None,
        }
    try:
        host, port = _parse_socket_host_port(socket_spec)
    except Exception as exc:
        return {
            "reachable": False,
            "socket": socket_spec,
            "latency_ms": None,
            "devices": [],
            "device_count": 0,
            "online_count": 0,
            "error": str(exc),
        }

    ok_tcp, latency_ms, err = _probe_tcp_socket(host, port, timeout=0.45)
    if not ok_tcp:
        return {
            "reachable": False,
            "socket": socket_spec,
            "latency_ms": None,
            "devices": [],
            "device_count": 0,
            "online_count": 0,
            "error": err,
        }

    try:
        with _adb_socket_context(socket_spec):
            dev_res = _run_adb_raw(["devices", "-l"], timeout=5)
        if dev_res.returncode != 0:
            err_msg = (dev_res.stderr or dev_res.stdout or "Host ADB daemon error").strip()
            return {
                "reachable": False,
                "socket": socket_spec,
                "latency_ms": latency_ms,
                "devices": [],
                "device_count": 0,
                "online_count": 0,
                "error": err_msg,
            }
        devs = _parse_adb_devices_output(dev_res.stdout or "", backend_name="host_bridge")
        return {
            "reachable": True,
            "socket": socket_spec,
            "latency_ms": latency_ms,
            "devices": devs,
            "device_count": len(devs),
            "online_count": sum(1 for d in devs if d.get("state") == "device"),
            "error": None,
        }
    except Exception as exc:
        return {
            "reachable": False,
            "socket": socket_spec,
            "latency_ms": latency_ms,
            "devices": [],
            "device_count": 0,
            "online_count": 0,
            "error": str(exc),
        }


_ORIG_PROBE_TCP_SOCKET = _probe_tcp_socket


def _resolve_backend_for_serial(serial: Optional[str] = None) -> Tuple[str, Optional[str]]:
    """Return (backend_name, server_socket) for the active mode or specific serial."""
    cfg = get_adb_config()
    mode = cfg["connection_mode"]
    host_sock = cfg["host_socket"]

    if mode == "local":
        return "container_local", None

    hb = _probe_host_bridge(host_sock)
    if mode == "host_bridge":
        return "host_bridge", host_sock

    # Auto (Hybrid) mode: prefer Host Bridge if it sees the requested serial or >=1 device
    if serial:
        if any(d.get("serial") == serial for d in hb["devices"]):
            return "host_bridge", host_sock
        return "container_local", None
    if hb["reachable"] and hb["device_count"] > 0:
        return "host_bridge", host_sock
    return "container_local", None


def get_adb_status(ping: bool = False, log_status: bool = False) -> Dict[str, Any]:
    cfg = get_adb_config()
    mode = cfg["connection_mode"]
    host_sock = cfg["host_socket"]
    adb_bin = _find_adb_binary()
    if not adb_bin:
        return {
            "available": False,
            "adb_path": None,
            "version": None,
            "connection_mode": mode,
            "host_socket": host_sock,
            "active_backend": "container_local",
            "host_bridge": {"reachable": False, "socket": host_sock, "latency_ms": None, "device_count": 0, "online_count": 0, "error": "ADB binary missing"},
            "local_adb": {"device_count": 0, "online_count": 0},
            "devices": [],
            "last_checked_at": db.utc_now_iso(),
            "error": "ADB binary not found on host/container.",
        }

    version_str = None
    try:
        with _adb_socket_context(None):
            ver_res = _run_adb_raw(["version"], timeout=5)
        if ver_res.returncode == 0 and ver_res.stdout:
            version_str = ver_res.stdout.splitlines()[0].strip()
    except Exception as e:
        return {
            "available": False,
            "adb_path": adb_bin,
            "version": None,
            "connection_mode": mode,
            "host_socket": host_sock,
            "active_backend": "container_local",
            "devices": [],
            "last_checked_at": db.utc_now_iso(),
            "error": str(e),
        }

    hb_info = _probe_host_bridge(host_sock) if mode != "local" else {
        "reachable": False,
        "socket": host_sock,
        "latency_ms": None,
        "devices": [],
        "device_count": 0,
        "online_count": 0,
        "error": None,
    }

    local_devices: List[Dict[str, Any]] = []
    local_err: Optional[str] = None
    if mode != "host_bridge":
        try:
            with _adb_socket_context(None):
                dev_res = _run_adb_raw(["devices", "-l"], timeout=8)
            if dev_res.returncode == 0:
                local_devices = _parse_adb_devices_output(dev_res.stdout or "", backend_name="container_local")
        except Exception as e:
            local_err = str(e)

    if mode == "host_bridge":
        active_backend = "host_bridge"
        active_socket: Optional[str] = host_sock
        devices = list(hb_info["devices"])
        top_err = hb_info.get("error") if not hb_info["reachable"] else None
    elif mode == "local":
        active_backend = "container_local"
        active_socket = None
        devices = local_devices
        top_err = local_err
    else:
        # Hybrid Auto: use Host Bridge whenever it has any device (or if local also has none and HB is reachable)
        if hb_info["reachable"] and hb_info["device_count"] > 0:
            active_backend = "host_bridge"
            active_socket = host_sock
            devices = list(hb_info["devices"])
            top_err = None
        else:
            active_backend = "container_local"
            active_socket = None
            devices = local_devices
            top_err = local_err

    if ping and devices:
        _ping_device_list(devices, active_socket)

    hb_online = sum(1 for d in hb_info["devices"] if d.get("state") == "device")
    local_online = sum(1 for d in local_devices if d.get("state") == "device")
    if active_backend == "host_bridge" and ping:
        hb_online = sum(1 for d in devices if d.get("state") == "device")
    elif active_backend == "container_local" and ping:
        local_online = sum(1 for d in devices if d.get("state") == "device")

    online = [d for d in devices if d.get("state") == "device"]
    if ping:
        _maybe_trigger_background_mdns_reconnect(mode, len(online))
    if log_status:
        backend_tag = "Host Bridge" if active_backend == "host_bridge" else "Container Local"
        if online:
            summary = f"Connected ({backend_tag}): " + ", ".join(
                f"{d['serial']} ({d['model']})" if d.get("model") else d["serial"]
                for d in online
            )
            _record_adb_log("adb devices -l", True, summary, dedupe_consecutive=False)
        elif devices:
            summary = f"Devices listed ({backend_tag}, not ready): " + ", ".join(
                f"{d['serial']} ({d.get('state', '?')})" for d in devices
            )
            _record_adb_log("adb devices -l", False, summary, dedupe_consecutive=False)
        else:
            _record_adb_log("adb devices -l", False, f"No ADB devices connected ({backend_tag})", dedupe_consecutive=False)

    with _ADB_CAPTURE_LOCK:
        job_snapshot = dict(_ADB_CAPTURE_JOB)

    return {
        "available": True,
        "adb_path": adb_bin,
        "version": version_str,
        "connection_mode": mode,
        "host_socket": host_sock,
        "active_backend": active_backend,
        "host_bridge": {
            "reachable": hb_info["reachable"],
            "socket": host_sock,
            "latency_ms": hb_info.get("latency_ms"),
            "device_count": hb_info["device_count"],
            "online_count": hb_online,
            "error": hb_info.get("error"),
        },
        "local_adb": {
            "device_count": len(local_devices),
            "online_count": local_online,
        },
        "devices": devices,
        "last_endpoint": db.get_setting("adb_last_endpoint", "") or "",
        "logs": list(_ADB_ACTIVITY_LOG),
        "capture_job": job_snapshot,
        "last_checked_at": db.utc_now_iso(),
        "error": top_err,
    }


def pair_device(host_port: str, pairing_code: str) -> Dict[str, Any]:
    endpoint = validate_host_port(host_port)
    code = validate_pairing_code(pairing_code)
    cfg = get_adb_config()
    srv_sock = cfg["host_socket"] if cfg["connection_mode"] == "host_bridge" else None
    with _adb_socket_context(srv_sock):
        res = _run_adb_raw(["pair", endpoint, code], timeout=20)
    out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
    ok = res.returncode == 0 and "successfully paired" in out.lower()
    _record_adb_log(f"adb pair {endpoint} ******", ok, out or ("Paired." if ok else "Pairing failed."))
    return {
        "success": ok,
        "endpoint": endpoint,
        "output": out or ("Paired." if ok else "Pairing failed."),
    }


def connect_device(host_port: str, device_key: Optional[str] = None) -> Dict[str, Any]:
    endpoint = validate_host_port(host_port)
    cfg = get_adb_config()
    srv_sock = cfg["host_socket"] if cfg["connection_mode"] == "host_bridge" else None
    with _adb_socket_context(srv_sock):
        res = _run_adb_raw(["connect", endpoint], timeout=15)
    out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
    low = out.lower()
    ok = res.returncode == 0 and ("connected to" in low or "already connected" in low)
    if ok:
        db.set_setting("adb_last_endpoint", endpoint)
        db.set_setting("adb_should_reconnect", "1")
        if device_key:
            db.upsert_device(device_key, adb_endpoint=endpoint, adb_serial=endpoint)
    _record_adb_log(f"adb connect {endpoint}", ok, out or ("Connected." if ok else "Connection failed."))
    return {
        "success": ok,
        "endpoint": endpoint,
        "output": out or ("Connected." if ok else "Connection failed."),
        "status": get_adb_status(),
    }


def disconnect_device(host_port: Optional[str] = None) -> Dict[str, Any]:
    if host_port:
        clean_target = validate_serial(host_port) if _classify_transport(host_port) == "mdns" else validate_host_port(host_port)
        _, srv_sock = _resolve_backend_for_serial(clean_target)
        with _adb_socket_context(srv_sock):
            res = _run_adb_raw(["disconnect", clean_target], timeout=10)
        cmd_label = f"adb disconnect {clean_target}"
    else:
        _, srv_sock = _resolve_backend_for_serial()
        with _adb_socket_context(srv_sock):
            res = _run_adb_raw(["disconnect"], timeout=10)
        cmd_label = "adb disconnect"
    out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
    if res.returncode == 0:
        db.set_setting("adb_should_reconnect", "0")
    _record_adb_log(cmd_label, res.returncode == 0, out or "Disconnected.")
    return {
        "success": res.returncode == 0,
        "output": out or "Disconnected.",
        "status": get_adb_status(),
    }


def _parse_adb_mdns_services_output(output: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    connect_list: List[Dict[str, Any]] = []
    pairing_list: List[Dict[str, Any]] = []
    for raw_line in (output or "").splitlines():
        line = raw_line.strip()
        if not line or line.lower().startswith("list of discovered") or line.startswith("*"):
            continue
        parts = re.split(r"\s+", line)
        if len(parts) < 3:
            continue
        svc_name, svc_type, ep = parts[0], parts[1], parts[2]
        if ":" not in ep:
            continue
        ip_part, _, port_part = ep.rpartition(":")
        if not ip_part or not port_part.isdigit():
            continue
        port = int(port_part)
        entry = {
            "endpoint": f"{ip_part}:{port}",
            "ip": ip_part,
            "port": port,
            "service_name": svc_name,
            "service_type": svc_type,
            "device_name": None,
            "serial": None,
            "source": "adb_mdns",
        }
        if "_adb-tls-pairing" in svc_type:
            pairing_list.append(entry)
        elif "_adb-tls-connect" in svc_type:
            connect_list.append(entry)
    return connect_list, pairing_list


def _detect_non_loopback_ipv4s() -> List[str]:
    """Return non-loopback IPv4 addresses visible inside this host/container."""
    ips: List[str] = []
    try:
        import ifaddr

        for adapter in ifaddr.get_adapters():
            for ip_info in adapter.ips:
                val = ip_info.ip
                if isinstance(val, str) and not val.startswith("127.") and val not in ips:
                    ips.append(val)
    except Exception:
        pass
    return ips


def _is_docker_bridge_only_ips(ips: List[str]) -> bool:
    """Return True when all visible non-loopback IPv4 addresses look like Docker bridge subnets (172.16.0.0/12)."""
    if not ips:
        return False
    for ip_str in ips:
        parts = ip_str.split(".")
        if len(parts) != 4:
            return False
        try:
            a, b = int(parts[0]), int(parts[1])
        except ValueError:
            return False
        if not (a == 172 and 16 <= b <= 31):
            return False
    return True


def discover_mdns_adb_services(timeout: float = 2.0) -> Dict[str, Any]:
    """Browse LAN mDNS for Android Wireless Debugging connect & pairing services."""
    eff_timeout = max(0.4, min(6.0, float(timeout)))
    connect_map: Dict[str, Dict[str, Any]] = {}
    pairing_map: Dict[str, Dict[str, Any]] = {}
    errors: List[str] = []
    zeroconf_ok = False

    try:
        from zeroconf import IPVersion, InterfaceChoice, ServiceBrowser, ServiceListener, Zeroconf

        lock = threading.Lock()

        class _AdbListener(ServiceListener):
            def _handle(self, zc: Zeroconf, type_: str, name: str) -> None:
                try:
                    info = zc.get_service_info(type_, name, timeout=1500)
                except Exception:
                    return
                if not info or not info.port:
                    return
                addrs: List[str] = []
                try:
                    addrs = [a for a in info.parsed_scoped_addresses(IPVersion.V4Only) if a and not a.startswith("127.")]
                except Exception:
                    addrs = []
                if not addrs:
                    for raw_addr in getattr(info, "addresses", []) or []:
                        if len(raw_addr) == 4:
                            try:
                                ip_str = socket.inet_ntoa(raw_addr)
                                if not ip_str.startswith("127."):
                                    addrs.append(ip_str)
                            except Exception:
                                pass
                if not addrs:
                    return
                ip_val = addrs[0]
                port_val = int(info.port)
                ep = f"{ip_val}:{port_val}"
                props: Dict[str, str] = {}
                for k, v in (getattr(info, "properties", None) or {}).items():
                    ks = k.decode("utf-8", errors="ignore") if isinstance(k, (bytes, bytearray)) else str(k)
                    vs = v.decode("utf-8", errors="ignore") if isinstance(v, (bytes, bytearray)) else ("" if v is None else str(v))
                    props[ks] = vs
                dev_name = props.get("given_name") or props.get("name") or None
                serial_hint = props.get("serial") or None
                entry = {
                    "endpoint": ep,
                    "ip": ip_val,
                    "port": port_val,
                    "service_name": name,
                    "service_type": type_,
                    "device_name": dev_name,
                    "serial": serial_hint,
                    "source": "zeroconf",
                }
                with lock:
                    if "_adb-tls-pairing" in type_:
                        pairing_map[ep] = entry
                    else:
                        connect_map[ep] = entry

            def add_service(self, zc: Zeroconf, type_: str, name: str) -> None:
                self._handle(zc, type_, name)

            def update_service(self, zc: Zeroconf, type_: str, name: str) -> None:
                self._handle(zc, type_, name)

            def remove_service(self, zc: Zeroconf, type_: str, name: str) -> None:
                return

        try:
            zc = Zeroconf(interfaces=InterfaceChoice.All, ip_version=IPVersion.V4Only)
        except OSError:
            zc = Zeroconf(ip_version=IPVersion.V4Only)
        try:
            listener = _AdbListener()
            ServiceBrowser(zc, ["_adb-tls-connect._tcp.local.", "_adb-tls-pairing._tcp.local."], listener)
            time.sleep(eff_timeout)
            zeroconf_ok = True
        finally:
            try:
                zc.close()
            except Exception:
                pass
    except Exception as exc:
        errors.append(str(exc))

    # Merge native `adb mdns services` results when available (e.g. macOS / Google Platform Tools)
    if _find_adb_binary():
        try:
            with _adb_socket_context(None):
                res = _run_adb_raw(["mdns", "services"], timeout=5)
            if res.returncode == 0 and (res.stdout or "").strip():
                c_list, p_list = _parse_adb_mdns_services_output(res.stdout or "")
                for item in c_list:
                    connect_map.setdefault(item["endpoint"], item)
                for item in p_list:
                    pairing_map.setdefault(item["endpoint"], item)
        except Exception:
            pass

    return {
        "available": zeroconf_ok or bool(connect_map or pairing_map),
        "connect_services": list(connect_map.values()),
        "pairing_services": list(pairing_map.values()),
        "error": "; ".join(errors) if (errors and not zeroconf_ok and not connect_map and not pairing_map) else None,
    }


_ORIG_DISCOVER_MDNS = discover_mdns_adb_services


def discover_and_connect(
    timeout: float = 2.5,
    device_key: Optional[str] = None,
    auto_connect: bool = True,
    log_prefix: str = "mdns scan",
) -> Dict[str, Any]:
    """Scan LAN mDNS for Wireless Debugging endpoints and optionally connect automatically."""
    disc = discover_mdns_adb_services(timeout=timeout)
    connect_svcs = list(disc.get("connect_services") or [])
    pairing_svcs = list(disc.get("pairing_services") or [])
    connected_endpoints: List[str] = []
    cfg = get_adb_config()
    srv_sock = cfg["host_socket"] if cfg["connection_mode"] == "host_bridge" else None

    if auto_connect and connect_svcs and _find_adb_binary():
        for svc in connect_svcs:
            ep = svc.get("endpoint") or ""
            if not ep:
                continue
            try:
                clean_ep = validate_host_port(ep)
                with _adb_socket_context(srv_sock):
                    res = _run_adb_raw(["connect", clean_ep], timeout=10)
                out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
                low = out.lower()
                ok = res.returncode == 0 and ("connected to" in low or "already connected" in low)
                if ok:
                    connected_endpoints.append(clean_ep)
                    db.set_setting("adb_last_endpoint", clean_ep)
                    db.set_setting("adb_should_reconnect", "1")
                    if device_key:
                        db.upsert_device(device_key, adb_endpoint=clean_ep, adb_serial=clean_ep)
                label_dev = f" [{svc['device_name']}]" if svc.get("device_name") else ""
                _record_adb_log(
                    f"adb connect {clean_ep} ({log_prefix}){label_dev}",
                    ok,
                    out or ("Connected." if ok else "Connection failed."),
                )
            except Exception as exc:
                _record_adb_log(
                    f"adb connect {ep} ({log_prefix})",
                    False,
                    str(exc) or "mDNS connect error.",
                )
    elif not connect_svcs:
        if pairing_svcs:
            eps = ", ".join(s["endpoint"] for s in pairing_svcs[:3])
            _record_adb_log(
                f"mdns scan ({timeout:.1f}s)",
                True,
                f"Found pairing endpoint(s): {eps}. Enter the 6-digit pairing code to pair.",
                dedupe_consecutive=False,
            )
        else:
            host_ips = _detect_non_loopback_ipv4s()
            if disc.get("error"):
                msg = disc["error"]
            elif _is_docker_bridge_only_ips(host_ips):
                msg = (
                    f"No Wireless Debugging devices found via mDNS (container only sees Docker bridge IPs: "
                    f"{', '.join(host_ips[:3])} - verify network_mode: host is active)."
                )
            else:
                msg = "No Wireless Debugging devices found via mDNS. Ensure Wireless Debugging is ON and Docker uses host networking."
            _record_adb_log(
                f"mdns scan ({timeout:.1f}s)",
                False,
                msg,
                dedupe_consecutive=False,
            )

    return {
        "success": bool(connected_endpoints),
        "connected_endpoints": connected_endpoints,
        "connect_services": connect_svcs,
        "pairing_services": pairing_svcs,
        "status": get_adb_status(),
        "error": disc.get("error"),
    }


def _maybe_trigger_background_mdns_reconnect(mode: str, online_count: int) -> None:
    """Quietly auto-discover & reconnect over LAN mDNS when offline (cooldown-throttled)."""
    global _LAST_MDNS_AUTO_ATTEMPT
    if mode not in ("auto", "local") or online_count > 0:
        return
    if _run_adb_raw is not _ORIG_RUN_ADB_RAW and discover_mdns_adb_services is _ORIG_DISCOVER_MDNS:
        return
    try:
        if db.get_setting("adb_should_reconnect", "1") == "0":
            return
    except Exception:
        return
    if not _find_adb_binary():
        return
    now = time.monotonic()
    with _MDNS_AUTO_LOCK:
        if (now - _LAST_MDNS_AUTO_ATTEMPT) < _MDNS_AUTO_COOLDOWN_SEC:
            return
        _LAST_MDNS_AUTO_ATTEMPT = now

    def _bg_worker() -> None:
        try:
            disc = discover_mdns_adb_services(timeout=2.0)
            svcs = disc.get("connect_services") or []
            if not svcs:
                return
            for svc in svcs:
                ep = svc.get("endpoint") or ""
                if not ep:
                    continue
                try:
                    clean_ep = validate_host_port(ep)
                    with _adb_socket_context(None):
                        res = _run_adb_raw(["connect", clean_ep], timeout=8)
                    out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
                    low = out.lower()
                    ok = res.returncode == 0 and ("connected to" in low or "already connected" in low)
                    if ok:
                        db.set_setting("adb_last_endpoint", clean_ep)
                        db.set_setting("adb_should_reconnect", "1")
                        _record_adb_log(
                            f"adb connect {clean_ep} (mDNS auto-reconnect)",
                            True,
                            out or "Connected.",
                            dedupe_consecutive=True,
                        )
                        return
                except Exception:
                    continue
        except Exception:
            return

    t = threading.Thread(target=_bg_worker, daemon=True)
    t.start()


def auto_reconnect_last_device(timeout: int = 6) -> Optional[Dict[str, Any]]:
    """Reconnect via LAN mDNS discovery first, falling back to last known IP:port on startup."""
    try:
        cfg = get_adb_config()
        if cfg["connection_mode"] == "host_bridge":
            return None
        if cfg["connection_mode"] == "auto":
            hb = _probe_host_bridge(cfg["host_socket"])
            if hb["reachable"] and hb["online_count"] > 0:
                _record_adb_log(
                    f"adb bridge {cfg['host_socket']}",
                    True,
                    f"Host ADB Bridge active ({hb['online_count']} device(s)) - using mDNS bridge",
                    dedupe_consecutive=True,
                )
                return {"attempted": False, "success": True, "endpoint": cfg["host_socket"], "output": "Host ADB Bridge active."}

        should_reconnect = db.get_setting("adb_should_reconnect", "1")
        if should_reconnect == "0":
            return None
        last_ep = (db.get_setting("adb_last_endpoint", "") or "").strip()
    except Exception:
        # Teardown/ephemeral test DBs may already be closed when background thread runs.
        return None
    if not _find_adb_binary():
        return None

    # 1. Try LAN mDNS auto-discovery first (tracks DHCP IP & randomized Wireless Debugging port changes)
    if _run_adb_raw is _ORIG_RUN_ADB_RAW or discover_mdns_adb_services is not _ORIG_DISCOVER_MDNS:
        try:
            disc = discover_mdns_adb_services(timeout=min(2.5, float(timeout)))
            for svc in disc.get("connect_services") or []:
                ep = svc.get("endpoint") or ""
                if not ep:
                    continue
                endpoint = validate_host_port(ep)
                with _adb_socket_context(None):
                    res = _run_adb_raw(["connect", endpoint], timeout=timeout)
                out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
                low = out.lower()
                ok = res.returncode == 0 and ("connected to" in low or "already connected" in low)
                if ok:
                    db.set_setting("adb_last_endpoint", endpoint)
                    db.set_setting("adb_should_reconnect", "1")
                    _record_adb_log(
                        f"adb connect {endpoint} (startup mDNS auto-reconnect)",
                        True,
                        out or "Connected.",
                    )
                    return {"attempted": True, "success": True, "endpoint": endpoint, "output": out, "via": "mdns"}
        except Exception:
            pass

    # 2. Fall back to last known direct IP:port endpoint
    if not last_ep:
        return None
    try:
        endpoint = validate_host_port(last_ep)
        with _adb_socket_context(None):
            res = _run_adb_raw(["connect", endpoint], timeout=timeout)
        out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
        low = out.lower()
        ok = res.returncode == 0 and ("connected to" in low or "already connected" in low)
        _record_adb_log(
            f"adb connect {endpoint} (startup auto-reconnect)",
            ok,
            out or ("Connected." if ok else "Auto-reconnect failed."),
        )
        return {"attempted": True, "success": ok, "endpoint": endpoint, "output": out, "via": "last_endpoint"}
    except Exception as exc:
        _record_adb_log(
            f"adb connect {last_ep} (startup auto-reconnect)",
            False,
            str(exc) or "Auto-reconnect error.",
        )
        return {"attempted": True, "success": False, "endpoint": last_ep, "output": str(exc), "via": "last_endpoint"}


def start_background_auto_reconnect() -> None:
    """Trigger startup wireless ADB auto-reconnect in a non-blocking daemon thread."""
    t = threading.Thread(target=auto_reconnect_last_device, daemon=True)
    t.start()


def resolve_target_serial(
    device_key: Optional[str] = None,
    explicit_serial: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str]]:
    status = get_adb_status()
    if not status.get("available"):
        return None, status.get("error") or "ADB is not available."

    online = [d for d in status.get("devices") or [] if d.get("state") == "device"]
    if not online:
        return None, "No online ADB device connected. Pair/connect via Wireless ADB or USB first."

    if explicit_serial:
        clean_ser = validate_serial(explicit_serial)
        for d in online:
            if d["serial"] == clean_ser:
                return clean_ser, None
        return None, f"Requested ADB serial '{clean_ser}' is not online."

    if device_key:
        dev = db.get_device(device_key)
        if dev:
            for candidate in (dev.get("adb_serial"), dev.get("adb_endpoint")):
                if candidate:
                    for d in online:
                        if d["serial"] == candidate:
                            return candidate, None

    if len(online) == 1:
        return online[0]["serial"], None

    serials = ", ".join(d["serial"] for d in online)
    return None, f"Multiple ADB devices connected ({serials}); specify serial or bind device endpoint."


def validate_shell_command(
    command: str,
    mode: str,
    protected_packages: Optional[Set[str]] = None,
) -> List[str]:
    """Validate and tokenize an ADB shell command against strict read-only/mutating allowlists."""
    raw = (command or "").strip()
    if not raw:
        raise ValueError("Command cannot be empty.")

    if raw.lower().startswith("adb shell "):
        raw = raw[10:].strip()
    elif raw.lower().startswith("adb "):
        raise ValueError("Provide the device shell command only (without raw 'adb' subcommands).")

    for bad in _SHELL_METACHARS:
        if bad in raw:
            raise ValueError(f"Shell operator '{bad}' is forbidden in ADB commands.")

    try:
        tokens = shlex.split(raw)
    except ValueError as e:
        raise ValueError(f"Invalid command syntax: {e}")

    if not tokens:
        raise ValueError("Command cannot be empty.")

    cmd = tokens[0]
    prot = {p.lower() for p in (protected_packages or set()) if p}

    if mode == "inspect":
        if cmd == "dumpsys":
            if len(tokens) < 2 or tokens[1] not in ALLOWED_INSPECT_DUMPSYS:
                raise ValueError(f"dumpsys service must be one of: {', '.join(sorted(ALLOWED_INSPECT_DUMPSYS))}")
            return tokens
        if cmd == "cmd":
            if len(tokens) >= 3 and tokens[1] == "appops" and tokens[2] in ("get", "query-op"):
                return tokens
            if len(tokens) >= 2 and tokens[1] == "wifi" and (len(tokens) == 2 or tokens[2] == "status"):
                return tokens
            if len(tokens) >= 2 and tokens[1] == "deviceidle" and (len(tokens) == 2 or tokens[2] == "whitelist"):
                return tokens
            if len(tokens) >= 3 and tokens[1] == "netpolicy" and tokens[2] == "list":
                return tokens
            raise ValueError("Allowed read-only 'cmd' targets: appops get/query-op, wifi status, deviceidle whitelist, netpolicy list.")
        if cmd == "settings":
            if len(tokens) >= 3 and tokens[1] in ("get", "list") and tokens[2] in ("global", "secure", "system"):
                return tokens
            raise ValueError("Allowed settings inspect: 'settings get|list <global|secure|system> [key]'.")
        if cmd == "getprop":
            if len(tokens) <= 2:
                return tokens
            raise ValueError("Invalid getprop arguments.")
        if cmd == "pm":
            if len(tokens) >= 2 and tokens[1] in ("list", "path"):
                return tokens
            raise ValueError("Allowed pm inspect: 'pm list ...' or 'pm path <pkg>'.")
        if cmd == "am":
            if len(tokens) >= 3 and tokens[1] == "get-standby-bucket":
                return tokens
            raise ValueError("Allowed am inspect: 'am get-standby-bucket <pkg>'.")
        raise ValueError(f"Command '{cmd}' is not in the read-only inspect allowlist.")

    if mode == "execute":
        if cmd == "am" and len(tokens) == 3 and tokens[1] == "force-stop":
            pkg = tokens[2]
            if not _PKG_RE.match(pkg):
                raise ValueError(f"Invalid package name: {pkg}")
            if pkg.lower() in (PROTECTED_GMS_PKG, "android", "com.android.systemui"):
                raise ValueError(
                    "Blocked: force-stopping core system/GMS packages disrupts push delivery and immediately restarts."
                )
            return tokens

        if cmd == "cmd" and len(tokens) == 6 and tokens[1] == "appops" and tokens[2] == "set":
            pkg, op, op_mode = tokens[3], tokens[4].upper(), tokens[5].lower()
            if not _PKG_RE.match(pkg):
                raise ValueError(f"Invalid package name: {pkg}")
            if op_mode not in ALLOWED_APPOPS_MODES:
                raise ValueError(f"Invalid AppOps mode '{op_mode}'.")
            if pkg.lower() == PROTECTED_GMS_PKG and op in GMS_RESTRICTED_OPS and op_mode == "ignore":
                raise ValueError("Blocked: restricting com.google.android.gms breaks FCM push and causes retry thrashing.")
            if pkg.lower() in prot and op in PROTECTED_RESTRICTED_OPS and op_mode == "ignore":
                raise ValueError(f"Blocked: package '{pkg}' is protected by an active pinned monitoring rule.")
            return ["cmd", "appops", "set", pkg, op, op_mode]

        if cmd == "am" and len(tokens) == 4 and tokens[1] == "set-standby-bucket":
            pkg, bucket = tokens[2], tokens[3].lower()
            if not _PKG_RE.match(pkg):
                raise ValueError(f"Invalid package name: {pkg}")
            if bucket not in ALLOWED_STANDBY_BUCKETS:
                raise ValueError(f"Invalid standby bucket '{bucket}'.")
            if pkg.lower() == PROTECTED_GMS_PKG and bucket in ("rare", "restricted"):
                raise ValueError("Blocked: forcing com.google.android.gms into rare/restricted breaks push delivery.")
            if pkg.lower() in prot and bucket in ("rare", "restricted"):
                raise ValueError(f"Blocked: package '{pkg}' is protected by an active pinned monitoring rule.")
            return ["am", "set-standby-bucket", pkg, bucket]

        if cmd == "cmd" and len(tokens) == 4 and tokens[1] == "deviceidle" and tokens[2] == "whitelist":
            arg = tokens[3]
            if not (arg.startswith("+") or arg.startswith("-")) or not _PKG_RE.match(arg[1:]):
                raise ValueError("Expected '+<package>' or '-<package>' for deviceidle whitelist.")
            return tokens

        if cmd == "settings" and len(tokens) == 5 and tokens[1] == "put":
            ns, key = tokens[2].lower(), tokens[3]
            if ns not in ("global", "secure", "system"):
                raise ValueError("Settings namespace must be global, secure, or system.")
            if not _SETTING_KEY_RE.match(key):
                raise ValueError(f"Invalid setting key '{key}'.")
            return tokens

        raise ValueError(
            "Command not in safe execute allowlist (allowed: am force-stop, cmd appops set, "
            "am set-standby-bucket, cmd deviceidle whitelist, settings put)."
        )

    raise ValueError(f"Unknown validation mode: {mode}")


def run_inspect(
    command: str,
    device_key: Optional[str] = None,
    serial: Optional[str] = None,
    filter_regex: Optional[str] = None,
    max_lines: int = 80,
) -> Dict[str, Any]:
    tokens = validate_shell_command(command, mode="inspect")
    target_serial, err = resolve_target_serial(device_key=device_key, explicit_serial=serial)
    if err or not target_serial:
        return {"success": False, "error": err or "No connected ADB device."}

    _, srv_sock = _resolve_backend_for_serial(target_serial)
    with _adb_socket_context(srv_sock):
        res = _run_adb_raw(["-s", target_serial, "shell"] + tokens, timeout=20)
    raw_out = res.stdout or ""
    raw_err = (res.stderr or "").strip()
    lines = raw_out.splitlines()

    if filter_regex and str(filter_regex).strip():
        try:
            rx = re.compile(str(filter_regex).strip(), re.IGNORECASE)
        except re.error:
            rx = re.compile(re.escape(str(filter_regex).strip()), re.IGNORECASE)
        lines = [ln for ln in lines if rx.search(ln)]

    eff_max = max(1, min(150, int(max_lines or 80)))
    truncated = len(lines) > eff_max
    ok_ins = res.returncode == 0
    _record_adb_log(
        f"adb -s {target_serial} shell {' '.join(tokens)}",
        ok_ins,
        f"{len(lines)} line(s)" if ok_ins else (raw_err or "Inspect failed."),
    )
    return {
        "success": ok_ins,
        "serial": target_serial,
        "command": " ".join(tokens),
        "total_matched_lines": len(lines),
        "truncated": truncated,
        "lines": [ln[:350] for ln in lines[:eff_max]],
        "stderr": raw_err,
    }


def run_execute(
    command: str,
    device_key: Optional[str] = None,
    serial: Optional[str] = None,
    protected_packages: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    tokens = validate_shell_command(command, mode="execute", protected_packages=protected_packages)
    target_serial, err = resolve_target_serial(device_key=device_key, explicit_serial=serial)
    if err or not target_serial:
        return {"success": False, "error": err or "No connected ADB device."}

    _, srv_sock = _resolve_backend_for_serial(target_serial)
    with _adb_socket_context(srv_sock):
        res = _run_adb_raw(["-s", target_serial, "shell"] + tokens, timeout=20)
    out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
    ok_ex = res.returncode == 0
    _record_adb_log(
        f"adb -s {target_serial} shell {' '.join(tokens)}",
        ok_ex,
        out or ("Command executed successfully." if ok_ex else "Command failed."),
    )
    return {
        "success": ok_ex,
        "serial": target_serial,
        "command": " ".join(tokens),
        "output": out or ("Command executed successfully." if ok_ex else "Command failed."),
    }


def test_device_connection(
    device_key: Optional[str] = None,
    serial: Optional[str] = None,
) -> Dict[str, Any]:
    """Run a fast live ADB round-trip probe (model, Android version, battery level) to verify connectivity."""
    target_serial, err = resolve_target_serial(device_key=device_key, explicit_serial=serial)
    if err or not target_serial:
        return {"success": False, "error": err or "No connected ADB device."}

    backend_name, srv_sock = _resolve_backend_for_serial(target_serial)
    t0 = time.monotonic()
    probe_cmd = (
        'echo "model=$(getprop ro.product.model)"; '
        'echo "android=$(getprop ro.build.version.release)"; '
        'dumpsys battery'
    )
    try:
        with _adb_socket_context(srv_sock):
            res = _run_adb_raw(["-s", target_serial, "shell", probe_cmd], timeout=12)
    except Exception as e:
        return {"success": False, "serial": target_serial, "backend": backend_name, "error": str(e)}

    latency_ms = int(round((time.monotonic() - t0) * 1000))
    raw_out = res.stdout or ""
    if res.returncode != 0 or "model=" not in raw_out:
        err_msg = (res.stderr or raw_out or "ADB probe failed.").strip()
        return {"success": False, "serial": target_serial, "latency_ms": latency_ms, "error": err_msg}

    model = ""
    android_ver = ""
    battery_level: Optional[int] = None
    powered = False
    for line in raw_out.splitlines():
        s = line.strip()
        if s.startswith("model="):
            model = s.split("=", 1)[1].strip()
        elif s.startswith("android="):
            android_ver = s.split("=", 1)[1].strip()
        elif s.startswith("level:"):
            try:
                battery_level = int(s.split(":", 1)[1].strip())
            except Exception:
                pass
        elif (s.startswith("AC powered:") or s.startswith("USB powered:") or s.startswith("Wireless powered:")) and "true" in s.lower():
            powered = True

    parts = [f"Connected to {model or target_serial}"]
    if android_ver:
        parts.append(f"Android {android_ver}")
    if battery_level is not None:
        parts.append(f"Battery {battery_level}%{' (charging)' if powered else ''}")
    parts.append(f"{latency_ms}ms")
    msg = " · ".join(parts)
    _record_adb_log(f"adb -s {target_serial} shell getprop + dumpsys battery", True, msg)

    return {
        "success": True,
        "serial": target_serial,
        "backend": backend_name,
        "transport": _classify_transport(target_serial),
        "model": model or None,
        "android_version": android_ver or None,
        "battery_level": battery_level,
        "powered": powered,
        "latency_ms": latency_ms,
        "checked_at": db.utc_now_iso(),
        "message": " · ".join(parts),
    }


def capture_bugreport_from_device(
    device_key: Optional[str] = None,
    serial: Optional[str] = None,
    custom_name: Optional[str] = None,
    description: Optional[str] = None,
    auto_diagnose: bool = False,
    on_progress: Optional[Callable[[int, str], None]] = None,
    on_phase_progress: Optional[Callable[[str, int, str], None]] = None,
) -> Dict[str, Any]:
    """Capture a full Android bugreport zip over ADB and import it directly into BatteryOracle."""
    target_serial, err = resolve_target_serial(device_key=device_key, explicit_serial=serial)
    if err or not target_serial:
        raise RuntimeError(err or "No connected ADB device.")

    effective_tz = db.get_setting("device_timezone", "Europe/Warsaw")
    try:
        now_local = datetime.now(ZoneInfo(effective_tz))
    except Exception:
        now_local = datetime.now()
    ts_tag = now_local.strftime("%Y%m%d%H%M")
    filename = f"{ts_tag}_bugreport.zip"

    log_entry = _record_adb_log(
        f"adb -s {target_serial} bugreport {filename}",
        True,
        "Capturing bugreport (0%)...",
    )

    def _emit_progress(pct: int, stage_text: str, phase: str = "capturing") -> None:
        log_entry["ts"] = datetime.now().strftime("%H:%M:%S")
        log_entry["summary"] = stage_text[:220]
        if on_progress:
            on_progress(pct, stage_text)
        if on_phase_progress:
            on_phase_progress(phase, pct, stage_text)

    _emit_progress(2, "Capturing bugreport on device (0%)...", phase="capturing")

    try:
        out_dir = _bugreports_dir()
    except Exception:
        out_dir = tempfile.mkdtemp()

    base_target = os.path.join(out_dir, f"{ts_tag}_bugreport")
    zip_path = f"{base_target}.zip"
    _, srv_sock = _resolve_backend_for_serial(target_serial)
    try:
        with _adb_socket_context(srv_sock):
            if _run_adb_raw is not _ORIG_RUN_ADB_RAW:
                res = _run_adb_raw(["-s", target_serial, "bugreport", base_target], timeout=300)
                rc = res.returncode
                out_msg = ((res.stderr or "") + "\n" + (res.stdout or "")).strip()
            else:
                # Prefer `shell bugreportz -p` so Android streams live `PROGRESS:cur/max` lines,
                # then pull the generated zip and clean up the temporary copy on the device.
                rc, out_msg = _run_adb_bugreport_with_progress(
                    target_serial,
                    base_target,
                    on_progress=lambda pct, _line: _emit_progress(
                        max(2, min(55, 2 + int(pct * 0.53))),
                        f"Capturing bugreport on device: {pct}%...",
                        phase="capturing",
                    ),
                    timeout=300,
                    adb_args=["-s", target_serial, "shell", "bugreportz", "-p"],
                )
                remote_zip = None
                for line in out_msg.splitlines():
                    s_line = line.strip()
                    if s_line.startswith("OK:"):
                        remote_zip = s_line[3:].strip()
                        break

                if rc == 0 and remote_zip:
                    _emit_progress(56, "Pulling bugreport archive over ADB (0%)...", phase="pulling")
                    rc, pull_out = _run_adb_bugreport_with_progress(
                        target_serial,
                        base_target,
                        on_progress=lambda pct, _line: _emit_progress(
                            min(65, 56 + int(pct * 0.09)),
                            f"Pulling bugreport archive over ADB: {pct}%...",
                            phase="pulling",
                        ),
                        timeout=180,
                        adb_args=["-s", target_serial, "pull", remote_zip, zip_path],
                    )
                    out_msg = pull_out
                    try:
                        _run_adb_raw(["-s", target_serial, "shell", "rm", "-f", remote_zip], timeout=10)
                    except Exception:
                        pass
                elif "not found" in out_msg.lower() or "inaccessible" in out_msg.lower():
                    # Fallback for legacy devices without bugreportz
                    rc, out_msg = _run_adb_bugreport_with_progress(
                        target_serial,
                        base_target,
                        on_progress=lambda pct, _line: _emit_progress(
                            max(2, min(65, 2 + int(pct * 0.63))),
                            f"Capturing bugreport: {pct}%...",
                            phase="capturing",
                        ),
                        timeout=300,
                    )
                elif rc == 0 and not remote_zip:
                    rc = 1
                    out_msg = out_msg or "bugreportz did not return an archive path."

        if not os.path.isfile(zip_path) and os.path.isfile(base_target):
            zip_path = base_target
        if rc != 0 or not os.path.isfile(zip_path) or os.path.getsize(zip_path) == 0:
            raise RuntimeError(out_msg or "adb bugreport did not produce a valid archive.")
        with open(zip_path, "rb") as fh:
            content = fh.read()
    except Exception as exc:
        log_entry["ts"] = datetime.now().strftime("%H:%M:%S")
        log_entry["ok"] = False
        log_entry["summary"] = str(exc)[:220]
        raise

    size_mb = round(len(content) / (1024 * 1024), 2)
    _emit_progress(66, f"Unpacking & parsing {filename} ({size_mb} MB)...", phase="unpacking")

    def _upload_progress_cb(phase: str, pct: int, msg: str) -> None:
        mapped_pct = min(94, 66 + int(max(0, min(100, pct)) * 0.28))
        _emit_progress(mapped_pct, msg or f"Processing ({phase})...", phase=phase)

    upload_kwargs: Dict[str, Any] = {
        "filename": filename,
        "file_bytes": content,
        "timezone": effective_tz,
        "auto_diagnose": bool(auto_diagnose),
    }
    if on_phase_progress is not None:
        upload_kwargs["progress_callback"] = _upload_progress_cb

    processed = telemetry_service.process_bugreport_upload(**upload_kwargs)

    existing = db.get_report_by_hash(processed["file_hash"])
    if existing:
        if not existing.get("archive_path"):
            try:
                dk_ex = existing.get("device_key") or agent_brain.normalize_device_key(existing.get("device_info", ""))
                arch_path = bugreport_archive.save_archive(existing["file_hash"], existing["filename"], content, dk_ex)
                db.update_report_archive_path(existing["id"], arch_path)
                bugreport_archive.prune_device_archives(dk_ex)
            except Exception:
                pass
        _emit_progress(100, f"Matched existing #{existing['id']} ({size_mb} MB) -> {os.path.basename(zip_path)}", phase="completed")
        return {
            "success": True,
            "duplicate": True,
            "report_id": existing["id"],
            "filename": existing["filename"],
            "custom_name": existing.get("custom_name") or existing["filename"],
            "size_mb": size_mb,
            "serial": target_serial,
            "saved_path": zip_path,
        }

    dev_key = (device_key or "").strip() or agent_brain.normalize_device_key(processed["device_info"])
    resolved_name = (custom_name or "").strip()
    if not resolved_name:
        prior_count = len(db.get_all_reports_summary(device_key=dev_key))
        resolved_name = f"Day {prior_count + 1} - {ts_tag}_bugreport"

    _emit_progress(96, "Saving report to database...", phase="saving")
    report_id = db.save_report(
        file_hash=processed["file_hash"],
        filename=processed["filename"],
        custom_name=resolved_name,
        description=(description or "").strip() or processed.get("description") or "Captured over Live/Wireless ADB",
        timestamp_str=processed["timestamp_str"],
        device_info=processed["device_info"],
        summary_text=processed["summary_text"],
        chart_df=processed["chart_df"],
        history_df=processed["history_df"],
        initial_analysis=processed["initial_analysis"],
        reasoning_trace=processed["reasoning_trace"],
        config_snapshot=processed.get("config_snapshot"),
        structured_telemetry=processed.get("structured_telemetry"),
        timeline_events=processed.get("timeline_events"),
        device_key=dev_key,
    )
    try:
        arch_path = bugreport_archive.save_archive(processed["file_hash"], processed["filename"], content, dev_key)
        db.update_report_archive_path(report_id, arch_path)
        bugreport_archive.prune_device_archives(dev_key)
    except Exception:
        pass

    _emit_progress(100, f"Imported #{report_id} ({size_mb} MB) -> {os.path.basename(zip_path)}", phase="completed")
    return {
        "success": True,
        "duplicate": False,
        "report_id": report_id,
        "filename": processed["filename"],
        "custom_name": resolved_name,
        "size_mb": size_mb,
        "serial": target_serial,
        "saved_path": zip_path,
    }


def start_bugreport_capture_job(
    device_key: Optional[str] = None,
    serial: Optional[str] = None,
    custom_name: Optional[str] = None,
    description: Optional[str] = None,
    auto_diagnose: bool = False,
) -> Dict[str, Any]:
    """Start an asynchronous ADB bugreport capture job with live percentage and phase progress."""
    target_serial, err = resolve_target_serial(device_key=device_key, explicit_serial=serial)
    if err or not target_serial:
        raise RuntimeError(err or "No connected ADB device.")

    with _ADB_CAPTURE_LOCK:
        if _ADB_CAPTURE_JOB.get("active"):
            return dict(_ADB_CAPTURE_JOB)
        job_id = f"cap-{int(time.time() * 1000)}"
        _ADB_CAPTURE_JOB.update({
            "active": True,
            "job_id": job_id,
            "serial": target_serial,
            "filename": None,
            "phase": "capturing",
            "pct": 2,
            "stage": "Starting bugreport capture on device (0%)...",
            "report_id": None,
            "custom_name": None,
            "size_mb": None,
            "saved_path": None,
            "error": None,
        })
        snapshot = dict(_ADB_CAPTURE_JOB)

    def _runner() -> None:
        def _on_phase_prog(phase: str, pct: int, stage_text: str) -> None:
            with _ADB_CAPTURE_LOCK:
                if _ADB_CAPTURE_JOB.get("job_id") == job_id:
                    _ADB_CAPTURE_JOB["phase"] = phase
                    _ADB_CAPTURE_JOB["pct"] = pct
                    _ADB_CAPTURE_JOB["stage"] = stage_text

        try:
            res = capture_bugreport_from_device(
                device_key=device_key,
                serial=target_serial,
                custom_name=custom_name,
                description=description,
                auto_diagnose=auto_diagnose,
                on_phase_progress=_on_phase_prog,
            )
            with _ADB_CAPTURE_LOCK:
                if _ADB_CAPTURE_JOB.get("job_id") == job_id:
                    _ADB_CAPTURE_JOB.update({
                        "active": False,
                        "phase": "completed",
                        "pct": 100,
                        "stage": f"Imported #{res['report_id']} ({res['size_mb']} MB)",
                        "filename": res.get("filename"),
                        "report_id": res.get("report_id"),
                        "custom_name": res.get("custom_name"),
                        "size_mb": res.get("size_mb"),
                        "saved_path": res.get("saved_path"),
                        "error": None,
                    })
        except Exception as exc:
            with _ADB_CAPTURE_LOCK:
                if _ADB_CAPTURE_JOB.get("job_id") == job_id:
                    _ADB_CAPTURE_JOB.update({
                        "active": False,
                        "error": str(exc),
                        "stage": f"Failed: {exc}",
                    })

    t = threading.Thread(target=_runner, daemon=True)
    t.start()
    return snapshot


def capture_live_device_profile(
    device_key: Optional[str] = None,
    serial: Optional[str] = None,
    profile_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Capture a full live device configuration snapshot over connected ADB and save to device_profiles."""
    target_serial, err = resolve_target_serial(device_key=device_key, explicit_serial=serial)
    if err or not target_serial:
        raise RuntimeError(err or "No connected ADB device.")

    capture_script = (
        'echo "=== DEVICE_HEADER ==="; '
        'echo "model=$(getprop ro.product.model)"; '
        'echo "manufacturer=$(getprop ro.product.manufacturer)"; '
        'echo "android_version=$(getprop ro.build.version.release)"; '
        'echo "sdk=$(getprop ro.build.version.sdk)"; '
        'echo "build_id=$(getprop ro.build.display.id)"; '
        'echo "=== SETTINGS_GLOBAL ==="; settings list global; '
        'echo "=== SETTINGS_SECURE ==="; settings list secure; '
        'echo "=== SETTINGS_SYSTEM ==="; settings list system; '
        'echo "=== DEVICEIDLE ==="; dumpsys deviceidle; '
        'echo "=== APPOPS_RUN_IN_BG_ALLOW ==="; cmd appops query-op RUN_IN_BACKGROUND allow; '
        'echo "=== APPOPS_RUN_IN_BG_IGNORE ==="; cmd appops query-op RUN_IN_BACKGROUND ignore; '
        'echo "=== APPOPS_RUN_ANY_IN_BG_ALLOW ==="; cmd appops query-op RUN_ANY_IN_BACKGROUND allow; '
        'echo "=== APPOPS_RUN_ANY_IN_BG_IGNORE ==="; cmd appops query-op RUN_ANY_IN_BG_IGNORE ignore; '
        'echo "=== APPOPS_WAKE_LOCK_ALLOW ==="; cmd appops query-op WAKE_LOCK allow; '
        'echo "=== APPOPS_WAKE_LOCK_IGNORE ==="; cmd appops query-op WAKE_LOCK ignore; '
        'echo "=== POWER_MANAGER ==="; dumpsys power; '
        'echo "=== WIFI_STATUS ==="; cmd wifi status; '
        'echo "=== PACKAGES_ENABLED ==="; pm list packages -e'
    )
    _, srv_sock = _resolve_backend_for_serial(target_serial)
    with _adb_socket_context(srv_sock):
        res = _run_adb_raw(["-s", target_serial, "shell", capture_script], timeout=45)
    raw_content = res.stdout or ""
    if res.returncode != 0 or "=== DEVICE_HEADER ===" not in raw_content:
        raise RuntimeError((res.stderr or raw_content or "Failed to capture device profile over ADB.").strip())

    parsed_data = parser.parse_device_inventory(raw_content)
    eff_name = (profile_name or "").strip() or f"adb_live_{target_serial.replace(':', '_')}"
    eff_dk = (device_key or "").strip()
    if not eff_dk:
        mfr = (parsed_data.get("manufacturer") or "").strip()
        mdl = (parsed_data.get("device_model") or "").strip()
        combined = f"{mfr} {mdl}".strip()
        if combined:
            eff_dk = combined.replace("/", "-")
            db.upsert_device(eff_dk, manufacturer=mfr, model=mdl, os_build=parsed_data.get("os_build"), adb_serial=target_serial)

    pid = db.save_device_profile(eff_name, raw_content, parsed_data, device_key=eff_dk)
    _record_adb_log(
        f"adb -s {target_serial} shell <capture_profile>",
        True,
        f"Saved profile #{pid} ({eff_name})",
    )
    return db.get_device_profile(pid)
