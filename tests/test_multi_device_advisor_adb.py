import io
import json
import os
import zipfile

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import adb_service
import agent_brain
import agent_service
import agent_tools
import api_server
import bugreport_archive
import db
import llm_manager


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_battery.db"
    monkeypatch.setattr(db, "DB_PATH", str(db_file))
    db.invalidate_report_cache()
    db.init_db()
    return tmp_path


def _make_report(
    file_hash: str,
    device_info: str,
    custom_name: str = "Test Session",
    filename: str = "bugreport.zip",
):
    chart_df = pd.DataFrame([
        {"Timestamp": "2026-12-05T01:00:00", "Battery Level": 80, "Screen": "Off"},
        {"Timestamp": "2026-12-05T07:00:00", "Battery Level": 74, "Screen": "Off"},
    ])
    hist_df = pd.DataFrame([
        {"Timestamp": "2026-12-05T01:00:00", "Battery Level": 80, "Screen": "Off"},
        {"Timestamp": "2026-12-05T07:00:00", "Battery Level": 74, "Screen": "Off"},
    ])
    rid = db.save_report(
        file_hash=file_hash,
        filename=filename,
        custom_name=custom_name,
        description="",
        timestamp_str="2026-12-05 07:00",
        device_info=device_info,
        summary_text="UID u0a123: com.example.app",
        chart_df=chart_df,
        history_df=hist_df,
        initial_analysis="Initial One-Shot analysis",
    )
    return db.get_report_by_id(rid)


def _make_sample_zip_bytes() -> bytes:
    buf = io.BytesIO()
    content = (
        "Build: TEST.123\n"
        "DUMP OF SERVICE wifi:\n"
        "WifiMulticastLockManager\n"
        "  mMulticastEnabled=true\n"
        "  lock: com.example.smart (u0a408)\n"
        "DUMP OF SERVICE alarm:\n"
        "Current Alarm Manager state:\n"
        "  Wakeup alarm *walarm*:com.example.smart/.Sync\n"
        "DUMP OF SERVICE power:\n"
        "Wake Locks: size=0\n"
    )
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bugreport-test.txt", content)
    return buf.getvalue()


def test_multi_device_isolation_and_cross_device_tool_guard(isolated_env):
    rep_a = _make_report("h_a1", "Google Pixel 10 | Build: A1 | Capacity: 4800 mAh", "Pixel Night")
    rep_b = _make_report("h_b1", "Samsung S25 | Build: S1 | Capacity: 5000 mAh", "Samsung Night")

    devs = db.list_devices()
    keys = {d["device_key"] for d in devs}
    assert "Google Pixel 10" in keys
    assert "Samsung S25" in keys

    a_reports = db.get_all_reports_summary(device_key="Google Pixel 10")
    assert [r["id"] for r in a_reports] == [rep_a["id"]]

    # Cross-device tool access must be blocked
    out = agent_tools.execute_tool(
        "get_scope_telemetry",
        {"scope": "night", "report_id": rep_b["id"]},
        rep_a,
    )
    assert "Device isolation" in out


def test_bugreport_archive_save_prune_and_streaming_inspection(isolated_env):
    db.set_setting("raw_archive_retention_per_device", "2")
    zip_bytes = _make_sample_zip_bytes()

    r1 = _make_report("hash1", "Google Pixel 10 | Build: B1", "R1")
    p1 = bugreport_archive.save_archive("hash1", "r1.zip", zip_bytes, "Google Pixel 10")
    db.update_report_archive_path(r1["id"], p1)
    bugreport_archive.prune_device_archives("Google Pixel 10")

    r2 = _make_report("hash2", "Google Pixel 10 | Build: B1", "R2")
    p2 = bugreport_archive.save_archive("hash2", "r2.zip", zip_bytes, "Google Pixel 10")
    db.update_report_archive_path(r2["id"], p2)
    bugreport_archive.prune_device_archives("Google Pixel 10")

    r3 = _make_report("hash3", "Google Pixel 10 | Build: B1", "R3")
    p3 = bugreport_archive.save_archive("hash3", "r3.zip", zip_bytes, "Google Pixel 10")
    db.update_report_archive_path(r3["id"], p3)
    pruned = bugreport_archive.prune_device_archives("Google Pixel 10")

    assert pruned == 1
    assert not os.path.exists(p1)
    assert os.path.exists(p2)
    assert os.path.exists(p3)
    assert db.get_report_by_id(r1["id"]) is not None  # DB telemetry preserved

    svcs = bugreport_archive.list_services(p3)
    assert [s["service"] for s in svcs] == ["wifi", "alarm", "power"]

    wifi_res = bugreport_archive.inspect_service(p3, "wifi", filter_regex="MulticastLock|smart")
    assert wifi_res["matched_lines"] == 2
    assert any("com.example.smart" in ln for ln in wifi_res["lines"])

    grep_res = bugreport_archive.search_bugreport(p3, "walarm", service_hint="alarm")
    assert grep_res["match_count"] == 1
    assert grep_res["matches"][0]["service"] == "alarm"


def test_continuous_device_advisor_focus_switch_and_one_shot_reader(isolated_env, monkeypatch):
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *a, **kw: "Compacted digest summary.")
    r1 = _make_report("c1", "Google Pixel 10 | Build: B1", "Night 1")
    r2 = _make_report("c2", "Google Pixel 10 | Build: B1", "Night 2")

    db.create_report_artifact(
        report_id=r1["id"],
        scope="night",
        content_md="### 1. Executive Summary\nOne-Shot baseline finding.",
        mode="one_shot",
        title="One-Shot Night 1",
    )

    sess = db.create_agent_session(
        report_id=r1["id"],
        scope="night",
        device_key="Google Pixel 10",
    )
    # Seed 2 uncompacted tool results to trigger auto-compaction on report switch
    db.update_agent_session(
        sess["id"],
        trace=[
            {"type": "tool_result", "tool": "get_scope_telemetry", "output": "old output 1", "compacted": False},
            {"type": "tool_result", "tool": "inspect_package_details", "output": "old output 2", "compacted": False},
        ],
    )

    sw = agent_service.switch_session_focus(sess["id"], report_id=r2["id"], scope="all")
    assert sw["compacted"] is True
    assert sw["session"]["report_id"] == r2["id"]
    assert sw["session"]["scope"] == "all"
    assert sw["session"]["messages"][-1]["type"] == "focus_switch"
    assert sw["session"]["messages"][-1]["report_id"] == r2["id"]

    one_shot_out = agent_tools.execute_tool(
        "inspect_saved_diagnoses",
        {"report_id": r1["id"], "scope": "night", "mode": "one_shot"},
        r2,
    )
    assert "One-Shot baseline finding" in one_shot_out

    archived = db.archive_device_agent_sessions("Google Pixel 10")
    assert archived == 1
    assert db.get_active_device_agent_session("Google Pixel 10") is None


def test_experiments_crud_and_manage_experiment_tool(isolated_env):
    r1 = _make_report("e1", "Google Pixel 10 | Build: B1", "Night 1")
    r2 = _make_report("e2", "Google Pixel 10 | Build: B1", "Night 2")

    out_prop = agent_tools.execute_tool(
        "manage_experiment",
        {
            "operation": "propose",
            "title": "Force-stop multicast app",
            "hypothesis": "Reduces overnight drain below 1.0%/hr",
            "target_metrics": {"night_rate_per_hr": "<1.0"},
        },
        r1,
    )
    assert "Created proposed experiment E#1" in out_prop

    out_act = agent_tools.execute_tool(
        "manage_experiment",
        {"operation": "activate", "experiment_id": 1, "action_taken": "Ran am force-stop"},
        r1,
    )
    assert "Activated experiment E#1" in out_act

    out_eval = agent_tools.execute_tool(
        "manage_experiment",
        {
            "operation": "evaluate",
            "experiment_id": 1,
            "status": "passed",
            "verdict_summary": "Overnight drain dropped to 0.72%/hr",
        },
        r2,
    )
    assert "PASSED" in out_eval
    exp = db.get_experiment(1)
    assert exp["status"] == "passed"
    assert exp["verdict_report_id"] == r2["id"]


def test_adb_command_validation_and_hard_approval_invariant(isolated_env):
    # Read-only inspect allowlist
    tokens = adb_service.validate_shell_command("adb shell dumpsys wifi", mode="inspect")
    assert tokens == ["dumpsys", "wifi"]

    with pytest.raises(ValueError):
        adb_service.validate_shell_command("dumpsys wifi; rm -rf /", mode="inspect")

    with pytest.raises(ValueError):
        adb_service.validate_shell_command("am force-stop com.example.app", mode="inspect")

    # Execute allowlist & GMS/protected package guards
    exec_tokens = adb_service.validate_shell_command("am force-stop com.example.app", mode="execute")
    assert exec_tokens == ["am", "force-stop", "com.example.app"]

    with pytest.raises(ValueError):
        adb_service.validate_shell_command(
            "cmd appops set com.google.android.gms RUN_ANY_IN_BACKGROUND ignore",
            mode="execute",
        )

    with pytest.raises(ValueError):
        adb_service.validate_shell_command(
            "cmd appops set com.watched.health RUN_IN_BACKGROUND ignore",
            mode="execute",
            protected_packages={"com.watched.health"},
        )

    # adb_execute must ALWAYS resolve to 'ask' even under full_auto & session_auto
    pol = agent_tools.resolve_tool_policy(
        "adb_execute",
        autonomy_mode="full_auto",
        saved_policies={"adb_execute": "auto"},
        session_overrides={"adb_execute": "session_auto"},
    )
    assert pol == "ask"


def test_api_devices_experiments_and_adb_status_endpoints(isolated_env):
    _make_report("api1", "Google Pixel 10 | Build: B1", "API Night")
    client = TestClient(api_server.app)

    res_devs = client.get("/api/v1/devices")
    assert res_devs.status_code == 200
    devs = res_devs.json()
    assert len(devs) == 1
    assert devs[0]["device_key"] == "Google Pixel 10"
    assert devs[0]["report_count"] == 1

    res_exp = client.post(
        "/api/v1/devices/Google%20Pixel%2010/experiments",
        json={"title": "Test X", "hypothesis": "Improves standby", "status": "active"},
    )
    assert res_exp.status_code == 200
    exp_id = res_exp.json()["id"]

    res_list = client.get("/api/v1/devices/Google%20Pixel%2010/experiments")
    assert res_list.status_code == 200
    assert len(res_list.json()["experiments"]) == 1

    res_del = client.delete(f"/api/v1/experiments/{exp_id}")
    assert res_del.status_code == 200

    res_adb = client.get("/api/v1/adb/status")
    assert res_adb.status_code == 200
    assert "available" in res_adb.json()


def test_api_rename_artifact_title(isolated_env):
    rep = _make_report("art1", "Google Pixel 10 | Build: B1", "Artifact Night")
    art = db.create_report_artifact(
        report_id=rep["id"],
        scope="night",
        content_md="### 1. Summary\nBody",
        mode="one_shot",
        title="Original Title",
    )
    client = TestClient(api_server.app)

    res_ok = client.put(f"/api/v1/artifacts/{art['id']}", json={"title": "Renamed Night Findings"})
    assert res_ok.status_code == 200
    assert res_ok.json()["title"] == "Renamed Night Findings"

    res_empty = client.put(f"/api/v1/artifacts/{art['id']}", json={"title": "   "})
    assert res_empty.status_code == 400

    res_missing = client.put("/api/v1/artifacts/999999", json={"title": "Nope"})
    assert res_missing.status_code == 404


def test_adb_test_connection_and_bugreport_capture_and_known_packages(isolated_env, monkeypatch, tmp_path):
    import telemetry_service
    import types
    import zipfile

    rep = _make_report("pkg1", "Google Blazer | Build: B1", "Pkg Test")
    # Seed structured telemetry & config_snapshot with Immich + Whereami
    conn = db.get_connection()
    conn.execute(
        "UPDATE reports SET device_key = ?, structured_telemetry_json = ?, config_snapshot_json = ? WHERE id = ?",
        (
            "Google Blazer",
            json.dumps({
                "apps": [
                    {"package": "app.alextran.immich", "friendly": "Immich", "total_mah": 12.0},
                    {"package": "online.hatala.whereami", "friendly": "online.hatala.whereami", "total_mah": 8.0},
                ]
            }),
            json.dumps({"doze_user_wl": ["online.hatala.whereami"]}),
            rep["id"],
        ),
    )
    conn.commit()
    conn.close()
    db.invalidate_report_cache(rep["id"])

    agent_brain.upsert_memory(
        device_key="Google Blazer",
        category="monitoring_rule",
        entity_key="pkg:online.hatala.whereami",
        summary="Keep on Doze whitelist",
        pinned=True,
    )

    client = TestClient(api_server.app)
    res_pkgs = client.get("/api/v1/devices/Google Blazer/known-packages")
    assert res_pkgs.status_code == 200
    pkgs = {p["package"]: p for p in res_pkgs.json()["packages"]}
    assert "app.alextran.immich" in pkgs
    assert pkgs["app.alextran.immich"]["is_protected"] is False
    assert pkgs["online.hatala.whereami"]["is_protected"] is True

    # Mock ADB status, test probe, and bugreport capture
    monkeypatch.setattr(
        adb_service,
        "get_adb_status",
        lambda: {
            "available": True,
            "adb_path": "/usr/bin/adb",
            "version": "1.0.41",
            "devices": [{"serial": "192.168.2.124:5555", "state": "device", "model": "Blazer", "is_wireless": True}],
            "last_endpoint": "192.168.2.124:5555",
            "error": None,
        },
    )

    def fake_run_adb(args, timeout=15):
        if "shell" in args:
            return types.SimpleNamespace(
                returncode=0,
                stdout="model=Pixel 10\nandroid=16\nCurrent Battery Service state:\n  AC powered: false\n  USB powered: false\n  level: 88\n",
                stderr="",
            )
        if "bugreport" in args:
            target_base = args[-1]
            with zipfile.ZipFile(f"{target_base}.zip", "w") as zf:
                zf.writestr("bugreport-blazer-2026-12-06.txt", "dummy")
            return types.SimpleNamespace(returncode=0, stdout="Bugreport saved", stderr="")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(adb_service, "_run_adb_raw", fake_run_adb)

    res_test = client.post("/api/v1/adb/test", json={"device_key": "Google Blazer"})
    assert res_test.status_code == 200
    assert res_test.json()["success"] is True
    assert res_test.json()["battery_level"] == 88
    assert "Pixel 10" in res_test.json()["message"]

    monkeypatch.setattr(
        telemetry_service,
        "process_bugreport_upload",
        lambda filename, file_bytes, timezone="UTC", auto_diagnose=False, progress_callback=None: {
            "file_hash": "adbhash123",
            "filename": filename,
            "custom_name": "Captured ADB",
            "description": "",
            "timestamp_str": "2026-12-06 12:30",
            "device_info": "Google Blazer | Build: B2",
            "summary_text": "Estimated power use (mAh):",
            "chart_df": pd.DataFrame([{"Component": "CPU Processor", "mAh": 10.0}]),
            "history_df": pd.DataFrame([{"Time": pd.Timestamp("2026-12-06 12:00:00"), "Level": 90, "Screen": "off"}]),
            "config_snapshot": {},
            "structured_telemetry": {},
            "timeline_events": [],
            "initial_analysis": "Pending",
            "reasoning_trace": "Captured",
        },
    )
    monkeypatch.setenv("BATTERY_ORACLE_BUGREPORTS_DIR", str(tmp_path / "bugreports"))
    res_cap = client.post("/api/v1/adb/capture-bugreport", json={"device_key": "Google Blazer", "auto_diagnose": False})
    assert res_cap.status_code == 200
    assert res_cap.json()["success"] is True
    assert res_cap.json()["report_id"] > 0
    assert res_cap.json().get("saved_path", "").startswith(str(tmp_path / "bugreports"))
    assert os.path.isfile(res_cap.json()["saved_path"])


def test_adb_status_ping_downgrades_unreachable_device_to_offline(isolated_env, monkeypatch):
    import types

    monkeypatch.setattr(adb_service, "_find_adb_binary", lambda: "/usr/bin/adb")

    def fake_raw(args, timeout=15):
        if args == ["version"]:
            return types.SimpleNamespace(returncode=0, stdout="Android Debug Bridge version 1.0.41\n", stderr="")
        if args == ["devices", "-l"]:
            return types.SimpleNamespace(
                returncode=0,
                stdout="List of devices attached\n192.168.2.124:39381    device product:blazer model:Pixel_10_Pro device:blazer transport_id:2\n",
                stderr="",
            )
        if "get-state" in args:
            return types.SimpleNamespace(returncode=1, stdout="", stderr="error: device offline")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(adb_service, "_run_adb_raw", fake_raw)
    st_no_ping = adb_service.get_adb_status(ping=False)
    assert st_no_ping["devices"][0]["state"] == "device"

    st_ping = adb_service.get_adb_status(ping=True)
    assert st_ping["devices"][0]["state"] == "offline"

    adb_service.clear_adb_logs()
    adb_service._record_adb_log("adb connect 192.168.2.124:5555", True, "connected")
    st_logs = adb_service.get_adb_status(ping=False)
    assert len(st_logs["logs"]) == 1
    assert st_logs["logs"][0]["command"] == "adb connect 192.168.2.124:5555"
    adb_service.clear_adb_logs()
    assert adb_service.get_adb_status(ping=False)["logs"] == []
    st_logged = adb_service.get_adb_status(ping=False, log_status=True)
    assert len(st_logged["logs"]) == 1
    assert st_logged["logs"][0]["ok"] is True
    assert st_logged["logs"][0]["summary"].startswith("Connected (")
    st_logged_2 = adb_service.get_adb_status(ping=False, log_status=True)
    assert len(st_logged_2["logs"]) == 2
    assert "capture_job" in st_logged_2
    assert "phase" in st_logged_2["capture_job"]
    adb_service.clear_adb_logs()


def test_adb_bugreport_pty_progress_streaming(monkeypatch, tmp_path):
    import sys

    fake_adb = tmp_path / "fake_adb.py"
    fake_adb.write_text(
        "import sys, time\n"
        "sys.stdout.write('[  5%] starting\\r')\n"
        "sys.stdout.flush()\n"
        "time.sleep(0.05)\n"
        "sys.stdout.write('[ 42%] dumping\\r')\n"
        "sys.stdout.flush()\n"
        "time.sleep(0.05)\n"
        "sys.stdout.write('[100%] done\\n')\n"
        "sys.stdout.flush()\n"
    )
    wrapper = tmp_path / "adb"
    wrapper.write_text(f"#!/bin/sh\nexec {sys.executable} {fake_adb} \"$@\"\n")
    wrapper.chmod(0o755)
    monkeypatch.setattr(adb_service, "_find_adb_binary", lambda: str(wrapper))

    seen = []
    rc, _tail = adb_service._run_adb_bugreport_with_progress(
        "192.168.2.124:40283",
        str(tmp_path / "out"),
        on_progress=lambda pct, _line: seen.append(pct),
        timeout=15,
    )
    assert rc == 0
    assert seen == [5, 42, 100]

    # Also verify `bugreportz -p` PROGRESS:cur/max parsing
    fake_bz = tmp_path / "fake_bz.py"
    fake_bz.write_text(
        "import sys\n"
        "sys.stdout.write('PROGRESS:250/1000\\nPROGRESS:750/1000\\nOK:/bugreports/b.zip\\n')\n"
        "sys.stdout.flush()\n"
    )
    wrapper.write_text(f"#!/bin/sh\nexec {sys.executable} {fake_bz} \"$@\"\n")
    seen_bz = []
    rc_bz, out_bz = adb_service._run_adb_bugreport_with_progress(
        "192.168.2.124:40283",
        str(tmp_path / "out2"),
        on_progress=lambda pct, _line: seen_bz.append(pct),
        timeout=15,
        adb_args=["-s", "192.168.2.124:40283", "shell", "bugreportz", "-p"],
    )
    assert rc_bz == 0
    assert seen_bz == [25, 75]
    assert "OK:/bugreports/b.zip" in out_bz


def test_adb_startup_auto_reconnect_respects_manual_disconnect(isolated_env, monkeypatch):
    import types

    calls = []
    monkeypatch.setattr(adb_service, "_find_adb_binary", lambda: "/usr/bin/adb")

    def fake_raw(args, timeout=15):
        calls.append(args)
        if args == ["version"]:
            return types.SimpleNamespace(returncode=0, stdout="Android Debug Bridge version 1.0.41\n", stderr="")
        if args[:1] == ["connect"]:
            return types.SimpleNamespace(returncode=0, stdout=f"connected to {args[1]}\n", stderr="")
        if args[:1] == ["disconnect"]:
            return types.SimpleNamespace(returncode=0, stdout="disconnected everything\n", stderr="")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(adb_service, "_run_adb_raw", fake_raw)
    adb_service.clear_adb_logs()

    res_conn = adb_service.connect_device("192.168.2.124:40283")
    assert res_conn["success"] is True
    assert db.get_setting("adb_last_endpoint") == "192.168.2.124:40283"
    assert db.get_setting("adb_should_reconnect") == "1"

    calls.clear()
    res_auto = adb_service.auto_reconnect_last_device()
    assert res_auto is not None and res_auto["success"] is True
    assert ["connect", "192.168.2.124:40283"] in calls
    assert any("startup auto-reconnect" in e["command"] for e in adb_service.get_adb_status()["logs"])

    # Manual disconnect disables auto-reconnect on next startup while preserving last endpoint
    adb_service.disconnect_device("192.168.2.124:40283")
    assert db.get_setting("adb_should_reconnect") == "0"
    assert db.get_setting("adb_last_endpoint") == "192.168.2.124:40283"

    calls.clear()
    assert adb_service.auto_reconnect_last_device() is None
    assert calls == []
    adb_service.clear_adb_logs()


def test_adb_hybrid_host_bridge_and_local_fallback_and_config_api(isolated_env, monkeypatch):
    import types

    monkeypatch.setattr(adb_service, "_find_adb_binary", lambda: "/usr/bin/adb")
    monkeypatch.setattr(adb_service, "_probe_tcp_socket", lambda host, port, timeout=0.45: (True, 8, None))

    host_devices_stdout = (
        "List of devices attached\n"
        "adb-63160DLCH000RZ-qkHt8n._adb-tls-connect._tcp device product:blazer model:Pixel_10_Pro device:blazer transport_id:6868\n"
    )
    local_devices_stdout = (
        "List of devices attached\n"
        "192.168.2.100:41295    device product:blazer model:Pixel_10_Pro device:blazer transport_id:2\n"
    )

    def fake_raw(args, timeout=15):
        env_sock = adb_service._adb_env().get("ADB_SERVER_SOCKET")
        if args == ["version"]:
            return types.SimpleNamespace(returncode=0, stdout="Android Debug Bridge version 1.0.41\n", stderr="")
        if args == ["devices", "-l"]:
            out = host_devices_stdout if env_sock else local_devices_stdout
            return types.SimpleNamespace(returncode=0, stdout=out, stderr="")
        if "get-state" in args:
            return types.SimpleNamespace(returncode=0, stdout="device\n", stderr="")
        if "shell" in args:
            return types.SimpleNamespace(returncode=0, stdout="model=Pixel 10 Pro\nandroid=17\nlevel: 85\n", stderr="")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(adb_service, "_run_adb_raw", fake_raw)
    client = TestClient(api_server.app)

    # 1. Auto (Hybrid) prefers Host Bridge when it has an mDNS device
    st_auto = adb_service.get_adb_status(ping=True)
    assert st_auto["connection_mode"] == "auto"
    assert st_auto["active_backend"] == "host_bridge"
    assert st_auto["host_bridge"]["reachable"] is True
    assert st_auto["devices"][0]["transport"] == "mdns"
    assert st_auto["devices"][0]["backend"] == "host_bridge"

    # test_device_connection exposes backend and transport
    res_test = adb_service.test_device_connection()
    assert res_test["success"] is True
    assert res_test["backend"] == "host_bridge"
    assert res_test["transport"] == "mdns"

    # auto_reconnect skips local connect when Host Bridge mDNS is active
    db.set_setting("adb_last_endpoint", "192.168.2.100:41295")
    db.set_setting("adb_should_reconnect", "1")
    res_auto = adb_service.auto_reconnect_last_device()
    assert res_auto is not None and res_auto["attempted"] is False and res_auto["success"] is True

    # 2. Switch to explicit local IP mode via API
    res_cfg = client.post("/api/v1/adb/config", json={"connection_mode": "local"})
    assert res_cfg.status_code == 200
    st_local = res_cfg.json()
    assert st_local["connection_mode"] == "local"
    assert st_local["active_backend"] == "container_local"
    assert st_local["devices"][0]["serial"] == "192.168.2.100:41295"
    assert st_local["devices"][0]["transport"] == "ip"

    # 3. Auto (Hybrid) falls back to container_local when Host Bridge has 0 devices
    host_devices_stdout = "List of devices attached\n"
    res_cfg_auto = client.post("/api/v1/adb/config", json={"connection_mode": "auto"})
    assert res_cfg_auto.status_code == 200
    st_fb = res_cfg_auto.json()
    assert st_fb["active_backend"] == "container_local"
    assert st_fb["devices"][0]["serial"] == "192.168.2.100:41295"
    adb_service.clear_adb_logs()


def test_validate_adb_command_blocks_gms_force_stop():
    with pytest.raises(ValueError, match="Blocked: force-stopping core system/GMS"):
        adb_service.validate_shell_command("am force-stop com.google.android.gms", mode="execute")


def test_mdns_discover_and_connect_and_auto_reconnect(isolated_env, monkeypatch):
    import types
    from fastapi.testclient import TestClient
    import api_server

    calls = []
    monkeypatch.setattr(adb_service, "_find_adb_binary", lambda: "/usr/bin/adb")

    def fake_raw(args, timeout=15):
        calls.append(args)
        if args == ["version"]:
            return types.SimpleNamespace(returncode=0, stdout="Android Debug Bridge version 1.0.41\n", stderr="")
        if args == ["devices", "-l"]:
            return types.SimpleNamespace(returncode=0, stdout="List of devices attached\n", stderr="")
        if args[:1] == ["connect"]:
            return types.SimpleNamespace(returncode=0, stdout=f"connected to {args[1]}\n", stderr="")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(adb_service, "_run_adb_raw", fake_raw)
    monkeypatch.setattr(
        adb_service,
        "discover_mdns_adb_services",
        lambda timeout=2.0: {
            "available": True,
            "connect_services": [
                {
                    "endpoint": "192.168.2.118:45969",
                    "ip": "192.168.2.118",
                    "port": 45969,
                    "service_name": "adb-demo._adb-tls-connect._tcp.local.",
                    "service_type": "_adb-tls-connect._tcp.local.",
                    "device_name": "Pixel 10 Pro",
                    "serial": "DEMO123",
                    "source": "zeroconf",
                }
            ],
            "pairing_services": [],
            "error": None,
        },
    )
    adb_service.clear_adb_logs()

    # 1. discover_and_connect persists endpoint & marks reconnect enabled
    res = adb_service.discover_and_connect(timeout=1.5, device_key="Google Blazer", auto_connect=True)
    assert res["success"] is True
    assert res["connected_endpoints"] == ["192.168.2.118:45969"]
    assert db.get_setting("adb_last_endpoint") == "192.168.2.118:45969"
    assert db.get_setting("adb_should_reconnect") == "1"
    assert ["connect", "192.168.2.118:45969"] in calls

    # 2. auto_reconnect_last_device prefers mDNS over stale adb_last_endpoint and updates saved endpoint
    db.set_setting("adb_last_endpoint", "192.168.2.100:41295")
    db.set_setting("adb_should_reconnect", "1")
    calls.clear()
    res_auto = adb_service.auto_reconnect_last_device()
    assert res_auto is not None and res_auto["success"] is True
    assert res_auto["via"] == "mdns"
    assert res_auto["endpoint"] == "192.168.2.118:45969"
    assert db.get_setting("adb_last_endpoint") == "192.168.2.118:45969"
    assert ["connect", "192.168.2.118:45969"] in calls

    # 3. Falls back to saved adb_last_endpoint when mDNS finds nothing
    db.set_setting("adb_last_endpoint", "192.168.2.100:41295")
    monkeypatch.setattr(
        adb_service,
        "discover_mdns_adb_services",
        lambda timeout=2.0: {"available": True, "connect_services": [], "pairing_services": [], "error": None},
    )
    calls.clear()
    res_fb = adb_service.auto_reconnect_last_device()
    assert res_fb is not None and res_fb["success"] is True
    assert res_fb["via"] == "last_endpoint"
    assert res_fb["endpoint"] == "192.168.2.100:41295"

    # 4. API endpoint POST /api/v1/adb/discover works cleanly
    client = TestClient(api_server.app)
    api_res = client.post("/api/v1/adb/discover", json={"timeout": 1.0, "auto_connect": False})
    assert api_res.status_code == 200
    body = api_res.json()
    assert body["success"] is False
    assert body["connect_services"] == []

    # 5. Parse helper handles native `adb mdns services` output
    sample = (
        "List of discovered mdns services\n"
        "adb-63160DLCH000RZ-qkHt8n\t_adb-tls-connect._tcp\t192.168.2.118:45969\n"
        "adb-63160DLCH000RZ-pair\t_adb-tls-pairing._tcp\t192.168.2.118:37111\n"
    )
    c_list, p_list = adb_service._parse_adb_mdns_services_output(sample)
    assert len(c_list) == 1 and c_list[0]["endpoint"] == "192.168.2.118:45969"
    assert len(p_list) == 1 and p_list[0]["endpoint"] == "192.168.2.118:37111"
    adb_service.clear_adb_logs()


def test_discover_mdns_uses_all_interfaces_and_bridge_diagnostic(isolated_env, monkeypatch):
    import sys
    import types
    import zeroconf as real_zc

    captured = {}

    class StubZeroconf:
        def __init__(self, **kwargs):
            captured["kwargs"] = kwargs

        def close(self):
            captured["closed"] = True

    class StubBrowser:
        def __init__(self, zc, types_list, listener):
            captured["types"] = list(types_list)

    stub_mod = types.SimpleNamespace(
        IPVersion=real_zc.IPVersion,
        InterfaceChoice=real_zc.InterfaceChoice,
        ServiceBrowser=StubBrowser,
        ServiceListener=real_zc.ServiceListener,
        Zeroconf=StubZeroconf,
    )
    monkeypatch.setitem(sys.modules, "zeroconf", stub_mod)
    monkeypatch.setattr(adb_service, "_find_adb_binary", lambda: None)

    res = adb_service.discover_mdns_adb_services(timeout=0.4)
    assert res["available"] is True
    assert captured["kwargs"]["interfaces"] == real_zc.InterfaceChoice.All
    assert captured["kwargs"]["ip_version"] == real_zc.IPVersion.V4Only
    assert captured["closed"] is True

    # Verify Docker-bridge-only diagnostic message fires when only 172.16-31.x IPs are visible
    assert adb_service._is_docker_bridge_only_ips(["172.17.0.2"]) is True
    assert adb_service._is_docker_bridge_only_ips(["192.168.2.20"]) is False
    monkeypatch.setattr(adb_service, "_detect_non_loopback_ipv4s", lambda: ["172.18.0.5"])
    adb_service.clear_adb_logs()
    adb_service.discover_and_connect(timeout=0.4, auto_connect=False)
    logs = list(adb_service._ADB_ACTIVITY_LOG)
    assert any("Docker bridge IPs: 172.18.0.5" in entry["summary"] for entry in logs)
    adb_service.clear_adb_logs()



