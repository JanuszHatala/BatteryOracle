import os
import re
import shlex
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Set, Tuple

import db
import parser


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


def _adb_env() -> Dict[str, str]:
    env = dict(os.environ)
    adb_home = env.get("ANDROID_USER_HOME") or os.path.join(
        os.path.dirname(os.path.abspath(db.DB_PATH)), "adb"
    )
    os.makedirs(adb_home, exist_ok=True)
    env["ANDROID_USER_HOME"] = adb_home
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


def get_adb_status() -> Dict[str, Any]:
    adb_bin = _find_adb_binary()
    if not adb_bin:
        return {
            "available": False,
            "adb_path": None,
            "version": None,
            "devices": [],
            "error": "ADB binary not found on host/container.",
        }

    version_str = None
    try:
        ver_res = _run_adb_raw(["version"], timeout=5)
        if ver_res.returncode == 0 and ver_res.stdout:
            version_str = ver_res.stdout.splitlines()[0].strip()
    except Exception as e:
        return {
            "available": False,
            "adb_path": adb_bin,
            "version": None,
            "devices": [],
            "error": str(e),
        }

    devices: List[Dict[str, Any]] = []
    try:
        dev_res = _run_adb_raw(["devices", "-l"], timeout=8)
        if dev_res.returncode == 0:
            for line in (dev_res.stdout or "").splitlines():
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
                devices.append({
                    "serial": serial,
                    "state": state,
                    "model": kv.get("model", "").replace("_", " "),
                    "device": kv.get("device", ""),
                    "product": kv.get("product", ""),
                    "transport_id": kv.get("transport_id", ""),
                    "is_wireless": ":" in serial,
                })
    except Exception as e:
        return {
            "available": True,
            "adb_path": adb_bin,
            "version": version_str,
            "devices": [],
            "error": str(e),
        }

    return {
        "available": True,
        "adb_path": adb_bin,
        "version": version_str,
        "devices": devices,
        "last_endpoint": db.get_setting("adb_last_endpoint", "") or "",
        "error": None,
    }


def pair_device(host_port: str, pairing_code: str) -> Dict[str, Any]:
    endpoint = validate_host_port(host_port)
    code = validate_pairing_code(pairing_code)
    res = _run_adb_raw(["pair", endpoint, code], timeout=20)
    out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
    ok = res.returncode == 0 and "successfully paired" in out.lower()
    return {
        "success": ok,
        "endpoint": endpoint,
        "output": out or ("Paired." if ok else "Pairing failed."),
    }


def connect_device(host_port: str, device_key: Optional[str] = None) -> Dict[str, Any]:
    endpoint = validate_host_port(host_port)
    res = _run_adb_raw(["connect", endpoint], timeout=15)
    out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
    low = out.lower()
    ok = res.returncode == 0 and ("connected to" in low or "already connected" in low)
    if ok:
        db.set_setting("adb_last_endpoint", endpoint)
        if device_key:
            db.upsert_device(device_key, adb_endpoint=endpoint, adb_serial=endpoint)
    return {
        "success": ok,
        "endpoint": endpoint,
        "output": out or ("Connected." if ok else "Connection failed."),
        "status": get_adb_status(),
    }


def disconnect_device(host_port: Optional[str] = None) -> Dict[str, Any]:
    if host_port:
        endpoint = validate_host_port(host_port)
        res = _run_adb_raw(["disconnect", endpoint], timeout=10)
    else:
        res = _run_adb_raw(["disconnect"], timeout=10)
    out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
    return {
        "success": res.returncode == 0,
        "output": out or "Disconnected.",
        "status": get_adb_status(),
    }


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
    return {
        "success": res.returncode == 0,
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

    res = _run_adb_raw(["-s", target_serial, "shell"] + tokens, timeout=20)
    out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
    return {
        "success": res.returncode == 0,
        "serial": target_serial,
        "command": " ".join(tokens),
        "output": out or ("Command executed successfully." if res.returncode == 0 else "Command failed."),
    }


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
    return db.get_device_profile(pid)
