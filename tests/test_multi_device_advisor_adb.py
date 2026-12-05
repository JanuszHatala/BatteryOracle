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
