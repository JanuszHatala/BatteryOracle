import io
import os
import json
import zipfile
import pytest
from fastapi.testclient import TestClient

import db
import api_server


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_battery_oracle.db")
    monkeypatch.setenv("BATTERY_ORACLE_DB_PATH", test_db)
    monkeypatch.setattr(db, "DB_PATH", test_db)
    db.init_db()
    yield test_db


@pytest.fixture
def client():
    return TestClient(api_server.app)


def test_health_endpoint(client):
    import re
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["version"] == api_server.APP_VERSION
    assert re.match(r"^\d+\.\d+\.\d+$", data["version"])


def test_reports_lifecycle(client):
    # 1. Empty list
    res = client.get("/api/v1/reports")
    assert res.status_code == 200
    assert res.json() == []

    # 2. Upload valid bugreport
    content = """========================================================
== dumpstate: 2026-09-04 06:47:00
========================================================
Build: TQ3A.230901.001
Build fingerprint: 'Google/pixel6/cheetah:13/TQ3A.230901.001/10750761:user/release-keys'
Battery History:
    0 (10) 100 status=discharging
    +1m (10) 099
    Capacity: 5000
Estimated power use (mAh):
  Screen: 50.0
All partial wake locks:
  Wake lock 1000:*alarm*: 10s (5 times) realtime
"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bugreport-test.txt", content)

    upload_res = client.post(
        "/api/v1/reports/upload",
        files={"file": ("202609040647_bugreport.zip", buf.getvalue(), "application/zip")},
        data={"auto_diagnose": "false"}
    )
    assert upload_res.status_code == 200
    rep = upload_res.json()
    rep_id = rep["id"]
    assert rep["filename"] == "202609040647_bugreport.zip"

    # 3. Get single report
    get_res = client.get(f"/api/v1/reports/{rep_id}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == rep_id

    # 4. Update metadata and custom night bounds
    update_res = client.put(
        f"/api/v1/reports/{rep_id}",
        json={
            "custom_name": "Updated Night Session",
            "description": "Tested airplane mode",
            "custom_night_start": "2026-09-04T00:00:00",
            "custom_night_end": "2026-09-04T06:00:00"
        }
    )
    assert update_res.status_code == 200
    updated = update_res.json()
    assert updated["custom_name"] == "Updated Night Session"
    assert updated["custom_night_start"] == "2026-09-04T00:00:00"

    # 5. Export Markdown
    export_res = client.get(f"/api/v1/reports/{rep_id}/export-md")
    assert export_res.status_code == 200
    assert "Battery Oracle Diagnostic Report" in export_res.text

    # 6. Delete report
    del_res = client.delete(f"/api/v1/reports/{rep_id}")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True

    # 7. Verify 404 after delete
    get_404 = client.get(f"/api/v1/reports/{rep_id}")
    assert get_404.status_code == 404


def test_upload_invalid_file(client):
    res = client.post(
        "/api/v1/reports/upload",
        files={"file": ("empty.zip", b"not-a-valid-zip", "application/zip")}
    )
    assert res.status_code == 400
    assert "Invalid bugreport archive" in res.json()["detail"]


def test_telemetry_and_diagnose_endpoints(client, monkeypatch):
    # Upload sample bugreport
    content = """========================================================
== dumpstate: 2026-09-04 06:47:00
========================================================
Build: TQ3A.230901.001
Battery History:
    0 (10) 100 status=discharging
    +1m (10) 099
    Capacity: 5000
Estimated power use (mAh):
  Screen: 50.0
"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bugreport-test.txt", content)

    up = client.post(
        "/api/v1/reports/upload",
        files={"file": ("202609040647_bugreport.zip", buf.getvalue(), "application/zip")},
        data={"auto_diagnose": "false"}
    )
    rep_id = up.json()["id"]

    # 1. Test telemetry endpoint with scopes
    tel_full = client.get(f"/api/v1/reports/{rep_id}/telemetry?scope=full")
    assert tel_full.status_code == 200
    data_full = tel_full.json()
    assert data_full["scope"] == "full"
    assert "kpis" in data_full
    assert "timeline" in data_full

    tel_night = client.get(f"/api/v1/reports/{rep_id}/telemetry?scope=night")
    assert tel_night.status_code == 200

    tel_custom = client.get(f"/api/v1/reports/{rep_id}/telemetry?scope=custom&start=2026-09-04T05:00:00&end=2026-09-04T01:00:00")
    assert tel_custom.status_code == 200

    # 2. Test diagnose endpoint with mock LLM
    import llm_manager
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *args, **kwargs: "Mocked AI Diagnosis: Standby optimal.")

    diag_res = client.post(
        f"/api/v1/reports/{rep_id}/diagnose",
        json={"scope": "night"}
    )
    assert diag_res.status_code == 200
    diag_data = diag_res.json()
    assert "Mocked AI Diagnosis" in diag_data["diagnosis"]

    # Verify report in DB was updated with new diagnosis and scoped analyses
    get_rep = client.get(f"/api/v1/reports/{rep_id}").json()
    assert "Mocked AI Diagnosis" in get_rep["initial_analysis"]
    assert "night" in get_rep["analyses"]
    assert "Mocked AI Diagnosis" in get_rep["analyses"]["night"]["text"]


def test_comparative_endpoints(client, monkeypatch):
    import llm_manager
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *args, **kwargs: "Comparative Regression Diagnosis: Session 2 dropped 2% faster.")

    # Upload two reports
    def make_zip(name):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("bugreport.txt", f"Build: TQ3A-{name}\nBattery History:\n 0 (10) 100\nCapacity: 5000\n")
        return client.post(
            "/api/v1/reports/upload",
            files={"file": (name, buf.getvalue(), "application/zip")},
            data={"auto_diagnose": "false"}
        ).json()["id"]

    id1 = make_zip("rep1.zip")
    id2 = make_zip("rep2.zip")

    # 1. Analyze
    cmp_res = client.post(
        "/api/v1/comparative/analyze",
        json={"report_ids": [id1, id2], "scope": "night"}
    )
    assert cmp_res.status_code == 200
    cmp_data = cmp_res.json()
    assert "Comparative Regression Diagnosis" in cmp_data["analysis"]

    # 2. Export comparative Markdown
    exp_res = client.get(f"/api/v1/comparative/export-md?report_ids={id1},{id2}&scope=night")
    assert exp_res.status_code == 200
    assert "Multi-Report Comparative Analysis" in exp_res.text


def test_chat_thread_and_messages(client, monkeypatch):
    import llm_manager
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *args, **kwargs: "Oracle Answer: High discharge caused by wifi scan wakelock.")

    # 1. Create report
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bugreport.txt", "Build: TQ3A-Chat\nBattery History:\n 0 (10) 100\nCapacity: 5000\n")
    rep_id = client.post(
        "/api/v1/reports/upload",
        files={"file": ("chat_rep.zip", buf.getvalue(), "application/zip")},
        data={"auto_diagnose": "false"}
    ).json()["id"]

    # 2. Create thread
    th_res = client.post(
        f"/api/v1/reports/{rep_id}/threads",
        json={"title": "New Investigation"}
    )
    assert th_res.status_code == 200
    th_id = th_res.json()["id"]
    assert th_res.json()["title"] == "New Investigation"

    # List threads for report
    list_th = client.get(f"/api/v1/reports/{rep_id}/threads")
    assert list_th.status_code == 200
    assert len(list_th.json()) >= 1

    # 3. Rename thread
    ren_res = client.put(f"/api/v1/threads/{th_id}", json={"title": "Custom Investigation"})
    assert ren_res.status_code == 200
    assert ren_res.json()["title"] == "Custom Investigation"

    # 4. Send user message and get assistant response
    msg_res = client.post(
        f"/api/v1/threads/{th_id}/messages",
        json={"content": "Why did my battery drain overnight?", "filter_context": "Scope: Night Standby"}
    )
    assert msg_res.status_code == 200
    assert msg_res.json()["role"] == "assistant"
    assert "Oracle Answer" in msg_res.json()["content"]

    # 5. List messages in thread
    msgs_list = client.get(f"/api/v1/threads/{th_id}/messages")
    assert msgs_list.status_code == 200
    msgs = msgs_list.json()
    assert len(msgs) == 2  # user + assistant
    assert msgs[0]["role"] == "user"
    assert msgs[1]["role"] == "assistant"
    user_msg_id = msgs[0]["id"]
    asst_msg_id = msgs[1]["id"]

    # 6. Toggle collapse
    col_res = client.put(f"/api/v1/messages/{asst_msg_id}/collapse")
    assert col_res.status_code == 200
    assert col_res.json()["is_collapsed"] is True

    # 7. Fork thread from user message
    fork_res = client.post(
        f"/api/v1/threads/{th_id}/fork",
        json={"from_message_id": user_msg_id, "new_title": "Forked Branch"}
    )
    assert fork_res.status_code == 200
    fork_th_id = fork_res.json()["id"]
    assert fork_res.json()["title"] == "Forked Branch"

    # Verify forked thread has the message up to fork point
    fork_msgs = client.get(f"/api/v1/threads/{fork_th_id}/messages").json()
    assert len(fork_msgs) == 1

    # 8. Export markdown transcript
    exp_md = client.get(f"/api/v1/threads/{th_id}/export-md")
    assert exp_md.status_code == 200
    assert "Why did my battery drain overnight?" in exp_md.text

    # 9. Delete single message
    del_msg = client.delete(f"/api/v1/messages/{asst_msg_id}")
    assert del_msg.status_code == 200
    assert del_msg.json()["deleted"] is True

    # 10. Clear thread
    clr_res = client.post(f"/api/v1/threads/{th_id}/clear")
    assert clr_res.status_code == 200
    assert client.get(f"/api/v1/threads/{th_id}/messages").json() == []

    # 11. Delete thread
    del_th = client.delete(f"/api/v1/threads/{th_id}")
    assert del_th.status_code == 200
    assert del_th.json()["deleted"] is True


def test_settings_and_models(client, monkeypatch):
    # 1. Get settings
    res = client.get("/api/v1/settings")
    assert res.status_code == 200
    data = res.json()
    assert "device_timezone" in data
    assert "active_llm_model" in data

    # 2. Update settings
    up_res = client.post(
        "/api/v1/settings",
        json={
            "device_timezone": "Europe/Warsaw",
            "night_start_hour": 22,
            "night_end_hour": 6,
            "chat_enter_mode": "send",
            "auto_diagnose_on_import": True,
            "active_llm_provider": "Google Gemini",
            "active_llm_model": "gemini-3.8-flash"
        }
    )
    assert up_res.status_code == 200
    up_data = up_res.json()
    assert up_data["device_timezone"] == "Europe/Warsaw"
    assert up_data["night_start_hour"] == 22
    assert up_data["chat_enter_mode"] == "send"
    assert up_data["auto_diagnose_on_import"] is True

    # 3. Get models
    m_res = client.get("/api/v1/models?provider=Google Gemini")
    assert m_res.status_code == 200
    m_data = m_res.json()
    assert "gemini-3.8-flash" in m_data["models"]

    # 4. Test connection
    import llm_manager
    monkeypatch.setattr(llm_manager, "test_connection", lambda model, **kwargs: (True, "Connection successful!"))
    tc_res = client.post("/api/v1/settings/test-connection", json={"model": "gemini-3.8-flash"})
    assert tc_res.status_code == 200
    assert tc_res.json()["success"] is True


def test_llm_key_resolution_and_fallback(client, monkeypatch):
    import llm_manager
    import db

    # Clear env keys
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    # 1. When explicit key provided
    assert llm_manager.resolve_api_key("Google Gemini", explicit_key="explicit-key-123") == "explicit-key-123"

    # 2. When DB has llm_api_key and no explicit key provided
    db.set_setting("llm_api_key", "db-stored-gemini-key")
    db.set_setting("llm_provider", "Google Gemini")
    assert llm_manager.resolve_api_key("Google Gemini") == "db-stored-gemini-key"

    # 3. test_connection resolves stored key when api_key is None
    captured_kwargs = {}
    def mock_completion(**kwargs):
        captured_kwargs.update(kwargs)
        class MockUsage:
            total_tokens = 5
        class MockResponse:
            usage = MockUsage()
        return MockResponse()

    monkeypatch.setattr(llm_manager, "completion", mock_completion)
    ok, msg = llm_manager.test_connection(model="gemini/gemini-3.8-flash", provider="Google Gemini")
    assert ok is True
    assert captured_kwargs.get("api_key") == "db-stored-gemini-key"


def test_device_profiles(client):
    # Upload profile
    content = "Package [com.google.android.gms] (1000): version=123\n"
    up_res = client.post(
        "/api/v1/device-profiles/upload",
        files={"file": ("profile.txt", content.encode("utf-8"), "text/plain")},
        data={"profile_name": "Pixel 6 Android 14 Baseline"}
    )
    assert up_res.status_code == 200
    prof = up_res.json()
    prof_id = prof["id"]
    assert prof["profile_name"] == "Pixel 6 Android 14 Baseline"

    # List profiles
    list_res = client.get("/api/v1/device-profiles")
    assert list_res.status_code == 200
    assert len(list_res.json()) >= 1

    # Get single profile
    get_res = client.get(f"/api/v1/device-profiles/{prof_id}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == prof_id

    # Delete profile
    del_res = client.delete(f"/api/v1/device-profiles/{prof_id}")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True


def test_wifi_routers(client):
    # 1. Create router with power & roaming configuration and custom properties
    c_res = client.post(
        "/api/v1/wifi-routers",
        json={
            "router_name": "Deco Mesh (TP-Link M4R)",
            "brand": "TP-Link",
            "model": "M4R",
            "specs_json": {
                "wifi_standard": "Wi-Fi 5 (802.11ac)",
                "bands": "2.4/5 GHz",
                "fast_roaming": "disabled",
                "band_steering": "split_ssids",
                "dtim_period": "3",
                "uapsd_support": "enabled",
                "twt_support": "unsupported",
                "custom_properties": [
                    {"key": "Operation Mode", "value": "Access Point (AP Mode)"},
                    {"key": "Beamforming", "value": "Disabled"}
                ]
            },
            "location_tag": "Home",
            "is_active": 1,
            "notes": "Fast roaming disabled in Deco app"
        }
    )
    assert c_res.status_code == 200
    r = c_res.json()
    r_id = r["id"]
    assert r["router_name"] == "Deco Mesh (TP-Link M4R)"
    assert r["specs_json"]["fast_roaming"] == "disabled"
    assert len(r["specs_json"]["custom_properties"]) == 2

    # 2. Verify router context formatting for LLM contains guardrails
    import parser
    active_routers = [{"router_name": r["router_name"], "brand": r["brand"], "model": r["model"], "specs": r["specs_json"], "notes": r["notes"]}]
    llm_context = parser.format_router_context_for_llm(active_routers)
    assert "Fast Roaming (802.11r/k/v): DISABLED / OFF" in llm_context
    assert "DO NOT recommend turning this off" in llm_context
    assert "SPLIT SSIDs" in llm_context
    assert "Configured DTIM Period: 3" in llm_context
    assert "Custom Config [Operation Mode]: Access Point (AP Mode)" in llm_context
    assert "Custom Config [Beamforming]: Disabled" in llm_context

    # 3. List routers
    l_res = client.get("/api/v1/wifi-routers")
    assert l_res.status_code == 200
    assert any(x["id"] == r_id for x in l_res.json())

    # 4. Update router active status
    u_res = client.put(f"/api/v1/wifi-routers/{r_id}", json={"is_active": 0})
    assert u_res.status_code == 200
    assert u_res.json()["is_active"] == 0

    # 5. Delete router
    d_res = client.delete(f"/api/v1/wifi-routers/{r_id}")
    assert d_res.status_code == 200
    assert d_res.json()["deleted"] is True


def test_prompts_and_custom_models(client):
    # 1. Get prompts
    p_res = client.get("/api/v1/prompts")
    assert p_res.status_code == 200
    p_data = p_res.json()
    assert "prompts" in p_data
    assert "single_diagnosis" in p_data["prompts"]

    # 2. Update prompt
    up_p = client.put(
        "/api/v1/prompts",
        json={"single_diagnosis": "Custom Diagnosis System Prompt"}
    )
    assert up_p.status_code == 200
    assert up_p.json()["prompts"]["single_diagnosis"] == "Custom Diagnosis System Prompt"

    # 3. Reset prompts
    rst_p = client.post("/api/v1/prompts/reset")
    assert rst_p.status_code == 200
    assert rst_p.json()["prompts"]["single_diagnosis"] != "Custom Diagnosis System Prompt"

    # 4. Add & delete custom model
    add_m = client.post(
        "/api/v1/models/custom",
        json={"provider": "Google Gemini", "model_name": "gemini/gemini-custom-test"}
    )
    assert add_m.status_code == 200
    assert "gemini/gemini-custom-test" in add_m.json()["custom_models"]

    del_m = client.delete("/api/v1/models/custom?provider=Google Gemini&model_name=gemini/gemini-custom-test")
    assert del_m.status_code == 200
    assert "gemini/gemini-custom-test" not in del_m.json()["custom_models"]


def test_master_synthesis_and_accounting(client, monkeypatch):
    import llm_manager
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *args, **kwargs: "Master Synthesis Action Plan")

    # 1. Get master synthesis
    ms_res = client.get("/api/v1/master-synthesis")
    assert ms_res.status_code == 200
    assert "scorecard" in ms_res.json()

    # 2. Master consultation chat thread (report_id = -999999)
    th_res = client.post("/api/v1/reports/-999999/threads", json={"title": "Master Consultation"})
    assert th_res.status_code == 200
    th_id = th_res.json()["id"]

    msg_res = client.post(
        f"/api/v1/threads/{th_id}/messages",
        json={"content": "Summarize all my reports"}
    )
    assert msg_res.status_code == 200
    assert "Master Synthesis Action Plan" in msg_res.json()["content"]

    # 3. Accounting endpoint
    acc_res = client.get("/api/v1/accounting")
    assert acc_res.status_code == 200
    acc_data = acc_res.json()
    assert "totals" in acc_data
    assert "by_report" in acc_data
    assert "by_thread" in acc_data
    assert "over_time" in acc_data


def test_upload_report_stream(client):
    content = """
== dumpstate: 2026-09-04 06:47:00
Build: Google/redfin/redfin:14/UP1A.231005.007/10754064:user/release-keys
Device: Google Pixel 5
Battery History:
    0 (10) 100 status=discharging
    +1m (10) 099
    Capacity: 4080
Estimated power use (mAh):
  Screen: 30.0
All partial wake locks:
  Wake lock 1000:*alarm*: 5s (2 times) realtime
"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bugreport-stream-test.txt", content)

    res = client.post(
        "/api/v1/reports/upload-stream",
        files={"file": ("202609040700_bugreport.zip", buf.getvalue(), "application/zip")},
        data={"auto_diagnose": "false"}
    )
    assert res.status_code == 200
    assert "text/event-stream" in res.headers.get("content-type", "")

    lines = res.text.strip().split("\n\n")
    events = []
    for line in lines:
        if line.startswith("data:"):
            events.append(json.loads(line[5:].strip()))

    phases = [e.get("phase") for e in events]
    assert "unpacking" in phases
    assert "telemetry" in phases
    assert "history" in phases
    assert "saving" in phases
    assert "completed" in phases

    done_events = [e for e in events if e.get("type") == "done"]
    assert len(done_events) == 1
    assert done_events[0]["report"]["filename"] == "202609040700_bugreport.zip"
    assert done_events[0]["report"]["id"] > 0


def test_export_report_markdown_uses_scoped_analysis(client):
    """Verify that export markdown endpoint exports scope-specific diagnosis text and screen-off table."""
    content = """========================================================
== dumpstate: 2026-09-04 06:47:00
========================================================
Build: TQ3A.230901.001
Build fingerprint: 'Google/pixel6/cheetah:13/TQ3A.230901.001/10750761:user/release-keys'
Battery History:
    0 (10) 100 status=discharging
    +1m (10) 099
    Capacity: 5000
Estimated power use (mAh):
  Screen: 50.0
All partial wake locks:
  Wake lock 1000:*alarm*: 10s (5 times) realtime
"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bugreport-test.txt", content)

    upload_res = client.post(
        "/api/v1/reports/upload",
        files={"file": ("202609040647_bugreport.zip", buf.getvalue(), "application/zip")},
        data={"auto_diagnose": "false"}
    )
    assert upload_res.status_code == 200
    rep_id = upload_res.json()["id"]

    db.update_report_analysis(
        report_id=rep_id,
        analysis_text="### Night Scope Specific AI Diagnosis\n- Isolated overnight drain assessment.",
        reasoning_trace="Analyzed night window.",
        updated_at="2026-11-18 12:00:00",
        scope="night"
    )

    res = client.get(f"/api/v1/reports/{rep_id}/export-md?scope=night")
    assert res.status_code == 200
    assert "text/markdown" in res.headers.get("content-type", "")
    content_md = res.text

    assert "Night Scope Specific AI Diagnosis" in content_md
    assert "Isolated overnight drain assessment." in content_md


def test_agent_tools_brain_and_multi_role_settings_endpoints(client):
    # 1. Tools endpoint
    res_t = client.get("/api/v1/agent/tools")
    assert res_t.status_code == 200
    t_data = res_t.json()
    assert t_data["autonomy_mode"] == "balanced"
    assert any(t["id"] == "web_search" for t in t_data["tools"])

    # 2. Multi-role settings update
    res_s = client.post("/api/v1/settings", json={
        "agent_llm_provider": "OpenRouter",
        "agent_llm_model": "anthropic/claude-3.5-sonnet",
        "compactor_llm_provider": "Google Gemini",
        "compactor_llm_model": "gemini-3.5-flash-lite",
        "agent_autonomy_mode": "full_auto",
        "agent_tool_policies": {"web_search": "auto"},
        "agent_context_soft_budget": 20000,
    })
    assert res_s.status_code == 200
    s_data = res_s.json()
    assert s_data["agent_llm_provider"] == "OpenRouter"
    assert s_data["agent_autonomy_mode"] == "full_auto"
    assert s_data["agent_context_soft_budget"] == 20000

    # 3. Brain CRUD + Compact
    res_c = client.post("/api/v1/agent/brain", json={
        "device_key": "Google Blazer",
        "category": "user_preference",
        "entity_key": "pkg:online.hatala.whereami",
        "summary": "Keep Whereami whitelisted",
        "pinned": True,
    })
    assert res_c.status_code == 200
    mem_id = res_c.json()["id"]

    res_g = client.get("/api/v1/agent/brain?device_key=Google+Blazer")
    assert res_g.status_code == 200
    assert res_g.json()["total_count"] == 1
    assert len(res_g.json()["cards"]) == 1

    res_u = client.put(f"/api/v1/agent/brain/{mem_id}", json={"summary": "Keep Whereami whitelisted (pinned)"})
    assert res_u.status_code == 200
    assert "pinned" in res_u.json()["summary"]

    res_cmp = client.post("/api/v1/agent/brain/compact", json={"device_key": "Google Blazer", "force": True})
    assert res_cmp.status_code == 200
    assert res_cmp.json()["after_count"] == 1

    res_del = client.delete(f"/api/v1/agent/brain/{mem_id}")
    assert res_del.status_code == 200
    assert res_del.json()["deleted"] is True

    # 4. Backfill endpoint on empty DB
    res_bf = client.post("/api/v1/reports/backfill", json={"search_dir": ".", "limit": 1, "backup": False})
    assert res_bf.status_code == 200
    assert res_bf.json()["scanned"] == 0


def test_artifacts_export_delete_and_followup_endpoints(client, monkeypatch):
    import llm_manager

    # Upload a minimal report
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bugreport.txt", "Build: TQ3A-Artifacts\nBattery History:\n 0 (10) 100\nCapacity: 5000\n")
    rep_id = client.post(
        "/api/v1/reports/upload",
        files={"file": ("art_rep.zip", buf.getvalue(), "application/zip")},
        data={"auto_diagnose": "false"},
    ).json()["id"]

    # Generate One-Shot diagnosis -> creates v1 artifact
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *args, **kwargs: "# One-Shot Diagnosis\nMinimal drain.")
    diag = client.post(f"/api/v1/reports/{rep_id}/diagnose", json={"scope": "night"})
    assert diag.status_code == 200
    assert diag.json()["artifact"]["version"] == 1
    art_id = diag.json()["artifact"]["id"]

    # List & get artifact
    arts_res = client.get(f"/api/v1/reports/{rep_id}/artifacts")
    assert arts_res.status_code == 200
    assert len(arts_res.json()["artifacts"]) == 1

    get_art = client.get(f"/api/v1/artifacts/{art_id}")
    assert get_art.status_code == 200
    assert get_art.json()["version"] == 1

    # Export formats: md, html, json
    exp_md = client.get(f"/api/v1/artifacts/{art_id}/export?format=md")
    assert exp_md.status_code == 200
    assert "One-Shot Diagnosis" in exp_md.text

    exp_html = client.get(f"/api/v1/artifacts/{art_id}/export?format=html")
    assert exp_html.status_code == 200
    assert "<h1>One-Shot Diagnosis</h1>" in exp_html.text

    exp_json = client.get(f"/api/v1/artifacts/{art_id}/export?format=json")
    assert exp_json.status_code == 200
    assert exp_json.json()["id"] == art_id

    # Start interactive session -> synthesize v2, then send follow-up reply_user
    responses = iter([
        json.dumps({"action": "synthesize_report", "thought": "Done", "report_markdown": "# Interactive v2\nUpdated.", "memory_updates": []}),
        json.dumps({"action": "reply_user", "thought": "Reply", "message_markdown": "Follow-up answered.", "memory_updates": []}),
    ])
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *args, **kwargs: next(responses))

    sse1 = client.post(f"/api/v1/reports/{rep_id}/agent/start", json={"scope": "night"})
    assert sse1.status_code == 200
    assert '"version": 2' in sse1.text

    sessions = client.get(f"/api/v1/reports/{rep_id}/agent/sessions").json()
    sid = sessions[0]["id"]

    sse2 = client.post(f"/api/v1/agent/sessions/{sid}/message", json={"message": "Explain v2", "request_new_report": False})
    assert sse2.status_code == 200
    assert '"type": "assistant_message"' in sse2.text
    assert "Follow-up answered." in sse2.text

    # Delete v1 artifact
    del_res = client.delete(f"/api/v1/artifacts/{art_id}")
    assert del_res.status_code == 200
    assert del_res.json()["status"] == "deleted"
    remaining = client.get(f"/api/v1/reports/{rep_id}/artifacts").json()["artifacts"]
    assert len(remaining) == 1
    assert remaining[0]["version"] == 2


def test_session_models_update_and_retry_endpoints(client, monkeypatch):
    import llm_manager

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bugreport.txt", "Build: TQ3A-Retry\nBattery History:\n 0 (10) 100\nCapacity: 5000\n")
    rep_id = client.post(
        "/api/v1/reports/upload",
        files={"file": ("retry_rep.zip", buf.getvalue(), "application/zip")},
        data={"auto_diagnose": "false"},
    ).json()["id"]

    step_calls = {"n": 0}

    def fake_llm(*args, **kwargs):
        step_calls["n"] += 1
        if step_calls["n"] == 1:
            raise RuntimeError("429 RESOURCE_EXHAUSTED: rate limit")
        return json.dumps({
            "action": "synthesize_report",
            "thought": "Done after retry",
            "report_markdown": "# Retried Report\nRecovered.",
            "memory_updates": [],
        })

    monkeypatch.setattr(llm_manager, "call_llm_tracked", fake_llm)

    sse1 = client.post(f"/api/v1/reports/{rep_id}/agent/start", json={"scope": "night"})
    assert sse1.status_code == 200
    assert '"type": "error"' in sse1.text

    sessions = client.get(f"/api/v1/reports/{rep_id}/agent/sessions").json()
    sid = sessions[0]["id"]
    assert sessions[0]["status"] == "error"

    upd = client.put(
        f"/api/v1/agent/sessions/{sid}/models",
        json={
            "agent_provider": "OpenRouter",
            "agent_model": "openrouter/openai/gpt-4o",
            "compactor_provider": "Google Gemini",
            "compactor_model": "gemini-3.5-flash-lite",
        },
    )
    assert upd.status_code == 200
    assert upd.json()["resolved_agent"]["model"] == "openrouter/openai/gpt-4o"

    sse2 = client.post(f"/api/v1/agent/sessions/{sid}/retry", json={})
    assert sse2.status_code == 200
    assert '"type": "completed"' in sse2.text
    assert '"model": "openrouter/openai/gpt-4o"' in sse2.text

    # Add follow-up reply then truncate from index 1 (removing user + assistant messages)
    sse3 = client.post(
        f"/api/v1/agent/sessions/{sid}/message",
        json={"message": "Follow-up to remove", "request_new_report": False},
    )
    assert sse3.status_code == 200
    del_msg = client.delete(f"/api/v1/agent/sessions/{sid}/messages?from_index=1")
    assert del_msg.status_code == 200
    assert del_msg.json()["removed_count"] == 2
    assert del_msg.json()["remaining_count"] == 1

    bad_del = client.delete(f"/api/v1/agent/sessions/{sid}/messages?from_index=99")
    assert bad_del.status_code == 400

    # Add a user message, then edit it via PUT and verify re-run
    sse4 = client.post(
        f"/api/v1/agent/sessions/{sid}/message",
        json={"message": "Original follow-up", "request_new_report": False},
    )
    assert sse4.status_code == 200

    edit_res = client.put(
        f"/api/v1/agent/sessions/{sid}/messages/1",
        json={"content": "Edited follow-up", "request_new_report": False},
    )
    assert edit_res.status_code == 200
    assert '"type": "completed"' in edit_res.text
    assert '"Edited follow-up"' in edit_res.text

    # Editing an assistant message (index 0 or 2) should return 400
    bad_edit = client.put(
        f"/api/v1/agent/sessions/{sid}/messages/2",
        json={"content": "Cannot edit assistant", "request_new_report": False},
    )
    assert bad_edit.status_code == 400

    # Approve tool with allow_session
    app_bad = client.post(f"/api/v1/agent/sessions/{sid}/approve-tool", json={"decision": "invalid_choice"})
    assert app_bad.status_code == 400
    app_sess = client.post(f"/api/v1/agent/sessions/{sid}/approve-tool", json={"decision": "allow_session"})
    assert app_sess.status_code == 200


def test_app_theme_setting_persists(client):
    res = client.get("/api/v1/settings")
    assert res.status_code == 200
    assert res.json()["app_theme"] == "dark"

    upd = client.post("/api/v1/settings", json={"app_theme": "light"})
    assert upd.status_code == 200
    assert upd.json()["app_theme"] == "light"

    res2 = client.get("/api/v1/settings")
    assert res2.status_code == 200
    assert res2.json()["app_theme"] == "light"


def test_auto_start_agent_setting_persists(client):
    res = client.get("/api/v1/settings")
    assert res.status_code == 200
    assert res.json()["auto_start_agent"] is False

    upd = client.post("/api/v1/settings", json={"auto_start_agent": True})
    assert upd.status_code == 200
    assert upd.json()["auto_start_agent"] is True


def test_utc_timestamp_helpers():
    import re
    import db
    iso_ts = db.utc_now_iso()
    str_ts = db.utc_now_str()
    assert iso_ts.endswith("Z")
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$", iso_ts)
    assert re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$", str_ts)


def test_gzip_compresses_large_json_responses(client):
    res = client.get("/api/v1/prompts", headers={"Accept-Encoding": "gzip"})
    assert res.status_code == 200
    assert res.headers.get("content-encoding") == "gzip"
    assert "prompts" in res.json()




