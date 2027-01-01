import json
import pandas as pd
import pytest

import db
import llm_manager
import agent_brain
import agent_tools
import agent_service


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_agent_svc.db")
    monkeypatch.setenv("BATTERY_ORACLE_DB_PATH", test_db)
    monkeypatch.setattr(db, "DB_PATH", test_db)
    db.init_db()
    yield test_db


def _seed_report():
    hist = pd.DataFrame({
        "Time": pd.to_datetime(["2026-11-28 22:00:00", "2026-11-29 07:30:00"]),
        "Level": [48, 37],
        "Screen": ["off", "off"],
        "Charging": ["no", "no"],
    })
    chart = pd.DataFrame({"Component": ["Wi-Fi", "Google Play Services"], "mAh": [994.0, 96.9]})
    cfg = {
        "source": "bugreport",
        "settings": {"global": {"mobile_data_always_on": "1", "wifi_scan_always_enabled": "0"}, "secure": {}, "system": {}},
        "doze": {"deep_enabled": True, "light_enabled": True, "whitelist_user_apps": ["online.hatala.whereami"]},
        "appops": {
            "run_in_background_ignore": ["com.google.android.gms", "com.google.android.googlequicksearchbox"],
            "run_any_in_background_ignore": ["com.google.android.gms", "com.google.android.googlequicksearchbox"],
            "wake_lock_ignore": [],
            "run_in_background_allow": [],
            "packages": {
                "com.google.android.gms": {"RUN_IN_BACKGROUND": "ignore", "RUN_ANY_IN_BACKGROUND": "ignore"},
            },
        },
        "standby_buckets": {"com.google.android.gms": {"code": 5, "label": "EXEMPTED"}},
        "netpolicy": {"restrict_background": False},
    }
    st = {
        "capacity_mah": 4822.0,
        "computed_drain_mah": 3115.0,
        "actual_drain_mah": 3115.0,
        "global_hardware": {"wifi": 1015.0, "mobile_radio": 337.0},
        "screen_off_hardware": {"wifi": 994.0, "mobile_radio": 304.0},
        "apps": [
            {
                "uid": "u0a167",
                "package": "com.google.android.gms",
                "friendly": "Google Play Services",
                "total_mah": 96.9,
                "fg_mah": 0.1,
                "bg_mah": 1.5,
                "fgs_mah": 95.2,
                "cached_mah": 0.0,
                "screen_off_mah": 88.0,
                "screen_off_breakdown": {"mobile_radio": 72.0, "wakelock": 15.1},
            }
        ],
        "partial_wakelocks": [{"uid": "u0a167", "package": "com.google.android.gms", "friendly": "Google Play Services", "tag": "GCM_WORK", "duration_str": "4m", "count": 59}],
        "wakeup_reasons": [],
    }
    return db.save_report(
        file_hash="hash_agent_test",
        filename="202611291115_bugreport.zip",
        custom_name="Day 72",
        description="",
        timestamp_str="2026 11 29 11 15 35",
        device_info="Google Blazer | Build: CP3A | Capacity: 4822 mAh",
        summary_text="Estimated Power Use:\n  wifi: 1015.0\n",
        chart_df=chart,
        history_df=hist,
        initial_analysis="Pending",
        config_snapshot=cfg,
        structured_telemetry=st,
        timeline_events=[],
    )


def _parse_sse(chunks):
    events = []
    for c in chunks:
        if c.startswith("data: "):
            events.append(json.loads(c[6:].strip()))
    return events


def test_role_config_multi_provider_routing():
    db.set_setting("llm_provider", "Google Gemini")
    db.set_setting("llm_model", "gemini/gemini-3.8-flash")
    db.set_setting("gemini_api_key", "gem-key")
    db.set_setting("openrouter_api_key", "or-key")
    db.set_setting("agent_llm_provider", "OpenRouter")
    db.set_setting("agent_llm_model", "anthropic/claude-3.5-sonnet")
    db.set_setting("compactor_llm_provider", "Google Gemini")
    db.set_setting("compactor_llm_model", "gemini-3.5-flash-lite")

    p_cfg = llm_manager.get_role_config("primary")
    a_cfg = llm_manager.get_role_config("agent")
    c_cfg = llm_manager.get_role_config("compactor")

    assert p_cfg["provider"] == "Google Gemini" and p_cfg["api_key"] == "gem-key"
    assert a_cfg["provider"] == "OpenRouter" and a_cfg["model"] == "openrouter/anthropic/claude-3.5-sonnet" and a_cfg["api_key"] == "or-key"
    assert c_cfg["provider"] == "Google Gemini" and c_cfg["model"] == "gemini/gemini-3.5-flash-lite"


def test_interactive_investigation_multi_round_and_brain_update(monkeypatch):
    rid = _seed_report()
    responses = iter([
        json.dumps({
            "action": "tool_call",
            "tool": "inspect_package_details",
            "args": {"package_or_uid": "com.google.android.gms"},
            "thought": "Check GMS AppOps",
        }),
        json.dumps({
            "action": "ask_user",
            "thought": "Verify if user disabled mobile_data_always_on",
            "findings_so_far": "GMS AppOps is already ignore, but mobile_data_always_on is 1.",
            "questions": [{
                "id": "q1",
                "topic": "ADB Settings",
                "question": "Did you previously run adb shell settings put global mobile_data_always_on 0?",
                "why_asking": "Bugreport shows it is currently 1.",
                "options": ["Yes, I ran it earlier", "No"],
                "allow_free_text": True,
            }],
        }),
        json.dumps({
            "action": "synthesize_report",
            "thought": "All facts confirmed",
            "report_markdown": "### 1. Executive Summary\nAndroid reverted mobile_data_always_on back to 1.",
            "memory_updates": [{
                "category": "os_revert_indicator",
                "entity_key": "setting:global:mobile_data_always_on",
                "summary": "Android reverted mobile_data_always_on back to 1 after ADB disable",
                "confidence": 0.95,
                "evidence": {"expected_value": "0", "observed": "1"},
            }],
        }),
    ])

    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *args, **kwargs: next(responses))

    ev1 = _parse_sse(list(agent_service.start_investigation_stream(rid, scope="night")))
    types1 = [e["type"] for e in ev1]
    assert "session_created" in types1
    assert "tool_start" in types1
    assert "tool_result" in types1
    assert "questions" in types1
    sid = next(e["session_id"] for e in ev1 if e["type"] == "session_created")

    ev2 = _parse_sse(list(agent_service.submit_answers_stream(sid, [{"question_id": "q1", "answer": "Yes, I ran it earlier"}])))
    assert any(e["type"] == "completed" for e in ev2)

    rep = db.get_report_by_id(rid)
    assert rep["analyses"]["night"]["mode"] == "interactive"
    assert rep["analyses"]["night"]["session_id"] == sid
    mems = db.list_agent_memory(device_key="Google Blazer", status="active")
    assert any(m["entity_key"] == "setting:global:mobile_data_always_on" and m["category"] == "os_revert_indicator" for m in mems)


def test_tool_autonomy_ask_and_always_allow_and_compact(monkeypatch):
    rid = _seed_report()
    db.set_setting("agent_autonomy_mode", "balanced")
    responses = iter([
        json.dumps({
            "action": "tool_call",
            "tool": "web_search",
            "args": {"query": "Pixel 10 Pro mobile_data_always_on reset"},
            "thought": "Search web for Pixel reset behavior",
        }),
        json.dumps({
            "action": "synthesize_report",
            "thought": "Done",
            "report_markdown": "### Summary\nVerified via web search.",
            "memory_updates": [],
        }),
    ])
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *args, **kwargs: next(responses))
    monkeypatch.setattr(agent_tools.web_search, "search_battery_knowledge", lambda q, **kw: {"query": q, "results": [], "summary": "Known Pixel carrier provisioning reset."})

    ev1 = _parse_sse(list(agent_service.start_investigation_stream(rid, scope="night")))
    assert any(e["type"] == "tool_approval_required" and e["tool"] == "web_search" for e in ev1)
    sid = next(e["session_id"] for e in ev1 if e["type"] == "session_created")

    ev2 = _parse_sse(list(agent_service.approve_tool_stream(sid, "always_allow")))
    assert any(e["type"] == "tool_result" and e["tool"] == "web_search" for e in ev2)
    assert any(e["type"] == "completed" for e in ev2)
    assert agent_tools.get_saved_tool_policies()["web_search"] == "auto"

    # Test /compact and /summarize on the session
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *args, **kwargs: "Compact digest: GMS FGS + mobile_data_always_on=1.")
    sess_before_cmp = db.get_agent_session(sid)
    assert sess_before_cmp["context_stats"]["buckets"]["tool_outputs"] > 0
    comp = agent_service.compact_session_context(sid)
    assert comp["compacted"] is True
    assert comp["context_stats"]["buckets"]["tool_outputs"] == 0
    assert comp["context_stats"]["buckets"]["working_digest"] > 0
    assert comp["compacted_counts"]["tools"] >= 1
    assert comp["after_total_tokens"] < comp["before_total_tokens"]

    summ = agent_service.summarize_session_findings(sid)
    assert "Compact digest" in summ["summary_markdown"]
    assert summ["message"]["type"] == "summary"
    sess_after_sum = db.get_agent_session(sid)
    assert sess_after_sum["messages"][-1]["type"] == "summary"


def test_extract_json_action_with_nested_markdown_fences():
    payload = {
        "action": "synthesize_report",
        "thought": "Ready",
        "report_markdown": "### Summary\nRun this:\n```bash\nadb shell dumpsys deviceidle\n```\nDone.",
        "memory_updates": [
            {"category": "user_preference", "entity_key": "pkg:online.hatala.whereami", "summary": "Keep whitelisted", "pinned": True}
        ],
    }
    wrapped = "```json\n" + json.dumps(payload, indent=2) + "\n```"
    parsed = agent_service._extract_json_action(wrapped)
    assert parsed is not None
    assert parsed["action"] == "synthesize_report"
    assert "```bash\nadb shell dumpsys deviceidle\n```" in parsed["report_markdown"]
    assert len(parsed["memory_updates"]) == 1


def test_artifact_versioning_followup_and_delete(monkeypatch):
    rid = _seed_report()
    # Seed a legacy One-Shot analysis in analyses_json -> auto-seeds as v1
    db.update_report_analysis(rid, "# Legacy One-Shot\nInitial finding.", "One-shot", scope="night", meta={"mode": "one_shot"})
    arts_init = db.list_report_artifacts(rid, scope="night")
    assert len(arts_init) == 1
    assert arts_init[0]["version"] == 1
    assert arts_init[0]["mode"] == "one_shot"

    # Interactive synthesis -> creates v2 and persists open_hypotheses along the way
    responses = iter([
        json.dumps({
            "action": "ask_user",
            "thought": "Need one pivotal answer",
            "open_hypotheses": ["Android reverted mobile_data_always_on"],
            "findings_so_far": "GMS FGS drain observed.",
            "questions": [{"id": "q1", "topic": "ADB", "question": "Did you disable mobile_data_always_on?", "options": ["Yes", "No"]}],
        }),
        json.dumps({
            "action": "synthesize_report",
            "thought": "Writing v2",
            "report_markdown": "# Interactive Report v2\nConfirmed revert.",
            "memory_updates": [],
        }),
    ])
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *args, **kwargs: next(responses))

    ev1 = _parse_sse(list(agent_service.start_investigation_stream(rid, scope="night")))
    sid = next(e["session_id"] for e in ev1 if e["type"] == "session_created")
    sess_mid = db.get_agent_session(sid)
    assert sess_mid["hypotheses"] == ["Android reverted mobile_data_always_on"]
    assert "OPEN HYPOTHESES" in agent_service._build_conversation_context(sess_mid)

    ev2 = _parse_sse(list(agent_service.submit_answers_stream(sid, [{"question_id": "q1", "answer": "Yes"}])))
    comp_ev = next(e for e in ev2 if e["type"] == "completed")
    assert comp_ev["artifact"]["version"] == 2

    sess_after_v2 = db.get_agent_session(sid)
    assert len(sess_after_v2["qa_history"]) == 1
    assert len(sess_after_v2["qa_history"][0].get("steps") or []) >= 1
    assert len(sess_after_v2["messages"][-1].get("steps") or []) >= 1
    assert all(t.get("turn_attached") for t in sess_after_v2["trace"] if t.get("type") in ("reasoning_step", "tool_result"))

    # Follow-up reply_user -> keeps version at v2, appends message with only follow-up steps
    monkeypatch.setattr(
        llm_manager,
        "call_llm_tracked",
        lambda *args, **kwargs: json.dumps({
            "action": "reply_user",
            "thought": "Answering question about v2",
            "message_markdown": "In v2, the GMS FGS drain was 15.0 mAh.",
            "memory_updates": [],
        }),
    )
    ev3 = _parse_sse(list(agent_service.send_followup_message_stream(sid, "How much did GMS drain?", request_new_report=False)))
    assert any(e["type"] == "assistant_message" for e in ev3)
    assert len(db.list_report_artifacts(rid, scope="night")) == 2

    # Follow-up request_new_report=True -> creates v3
    monkeypatch.setattr(
        llm_manager,
        "call_llm_tracked",
        lambda *args, **kwargs: json.dumps({
            "action": "synthesize_report",
            "thought": "Generating v3",
            "report_markdown": "# Revised Report v3\nUpdated with extra note.",
            "memory_updates": [],
        }),
    )
    ev4 = _parse_sse(list(agent_service.send_followup_message_stream(sid, "Please revise the report", request_new_report=True)))
    comp_ev3 = next(e for e in ev4 if e["type"] == "completed")
    assert comp_ev3["artifact"]["version"] == 3
    v3_id = comp_ev3["artifact"]["id"]

    # Delete v3 -> analyses_json[night] syncs back to v2
    assert db.delete_report_artifact(v3_id) is True
    rep_after = db.get_report_by_id(rid)
    assert rep_after["analyses"]["night"]["version"] == 2
    assert "Interactive Report v2" in rep_after["analyses"]["night"]["text"]


def test_inspect_saved_diagnoses_and_digest_index():
    import telemetry_service
    rid = _seed_report()
    db.create_report_artifact(rid, "night", "# Night v1\nOne-shot summary.", mode="one_shot")
    db.create_report_artifact(rid, "night", "# Night v2\nInteractive summary.", mode="interactive")
    rep = db.get_report_by_id(rid)

    digest, _ = telemetry_service.build_executive_digest_for_agent(rep, scope="night")
    assert "Saved AI Reports for #" in digest
    assert "night v2 (interactive)" in digest

    out = agent_tools.execute_tool("inspect_saved_diagnoses", {"scope": "night", "version": 1}, rep, scope="night")
    assert "Night v1" in out
    assert "One-shot summary." in out


def test_session_model_override_retry_and_compactor_attribution(monkeypatch):
    rid = _seed_report()
    call_log = []

    def fake_call_llm_tracked(messages, report_id=None, thread_id=None, action_type="chat", role="primary", model_override=None, provider_override=None):
        call_log.append((action_type, role, provider_override, model_override))
        if action_type == "agent_context_compact":
            return "Compact digest from overridden compactor."
        if len([c for c in call_log if c[0] == "agent_step"]) == 1:
            return json.dumps({
                "action": "tool_call",
                "tool": "inspect_package_details",
                "args": {"package_or_uid": "com.google.android.gms"},
                "thought": "Check GMS first",
            })
        if len([c for c in call_log if c[0] == "agent_step"]) == 2:
            raise RuntimeError("429 RESOURCE_EXHAUSTED: FreeTier quota exceeded. Please retry in 12s.")
        return json.dumps({
            "action": "synthesize_report",
            "thought": "Synthesizing with fallback model",
            "report_markdown": "# Recovered Report\nGMS verified.",
            "memory_updates": [],
        })

    monkeypatch.setattr(llm_manager, "call_llm_tracked", fake_call_llm_tracked)

    # Start investigation -> runs 1 tool, then fails on step 2
    ev1 = _parse_sse(list(agent_service.start_investigation_stream(rid, scope="night")))
    sid = next(e["session_id"] for e in ev1 if e["type"] == "session_created")
    err_ev = next(e for e in ev1 if e["type"] == "error")
    assert "Rate Limit" in err_ev["detail"]["category"]

    sess_err = db.get_agent_session(sid)
    assert sess_err["status"] == "error"
    assert "Rate Limit" in sess_err["last_error"]["category"]
    assert any(t.get("type") == "tool_result" and t.get("tool") == "inspect_package_details" for t in sess_err["trace"])

    # Retry with overridden agent & compactor models -> preserves tool output and completes
    ev2 = _parse_sse(list(agent_service.retry_session_stream(
        sid,
        agent_provider="OpenRouter",
        agent_model="openrouter/anthropic/claude-3.5-sonnet",
        compactor_provider="Google Gemini",
        compactor_model="gemini-3.5-flash-lite",
    )))
    comp_ev = next(e for e in ev2 if e["type"] == "completed")
    assert comp_ev["model"] == "openrouter/anthropic/claude-3.5-sonnet"
    assert comp_ev["provider"] == "OpenRouter"

    sess_done = db.get_agent_session(sid)
    assert sess_done["status"] == "completed"
    assert sess_done["last_error"] == {}
    assert sess_done["messages"][-1]["model"] == "openrouter/anthropic/claude-3.5-sonnet"
    assert any(t.get("model") == "openrouter/anthropic/claude-3.5-sonnet" for t in sess_done["trace"] if t.get("type") == "reasoning_step")

    # Compact with overridden compactor model
    comp_res = agent_service.compact_session_context(sid)
    assert comp_res["compacted"] is True
    assert comp_res["model"] == "gemini/gemini-3.5-flash-lite"
    compact_calls = [c for c in call_log if c[0] == "agent_context_compact"]
    assert compact_calls[-1][3] == "gemini/gemini-3.5-flash-lite"


def test_truncate_session_messages_revert_to_point():
    import pytest
    rid = _seed_report()
    sess = db.create_agent_session(rid, scope="night")
    sid = sess["id"]
    msgs = [
        {"role": "assistant", "type": "artifact", "artifact_id": 1, "version": 1, "title": "v1"},
        {"role": "user", "type": "message", "content": "Follow-up 1"},
        {"role": "assistant", "type": "reply", "content": "Reply 1"},
        {"role": "user", "type": "message", "content": "Follow-up 2"},
        {"role": "assistant", "type": "reply", "content": "Reply 2"},
    ]
    db.update_agent_session(
        sid,
        status="completed",
        messages=msgs,
        context_stats={
            "buckets": {"system_tools": 500, "telemetry_digest": 500, "agent_brain": 0, "working_digest": 0, "tool_outputs": 0, "qa_history": 200},
            "total_used": 1200,
            "soft_budget": 16000,
            "model_context_limit": 128000,
            "usage_pct_of_budget": 7.5,
            "usage_pct_of_model": 0.94,
        },
    )

    res = agent_service.truncate_session_messages(sid, from_index=2)
    assert res["removed_count"] == 3
    assert res["remaining_count"] == 2
    assert len(res["session"]["messages"]) == 2
    assert res["session"]["messages"][1]["content"] == "Follow-up 1"
    assert res["context_stats"]["buckets"]["qa_history"] < 200

    with pytest.raises(ValueError):
        agent_service.truncate_session_messages(sid, from_index=10)


def test_edit_message_and_rerun_truncates_following_and_reasons(monkeypatch):
    rid = _seed_report()
    db.create_report_artifact(rid, "night", "# v1\nInitial summary.", mode="interactive")
    sess = db.create_agent_session(rid, scope="night")
    sid = sess["id"]
    db.update_agent_session(
        sid,
        status="completed",
        final_report_md="# v1\nInitial summary.",
        messages=[
            {"role": "assistant", "type": "artifact", "artifact_id": 1, "version": 1, "title": "v1"},
            {"role": "user", "type": "message", "content": "Old question"},
            {"role": "assistant", "type": "reply", "content": "Old answer"},
            {"role": "user", "type": "message", "content": "Later question"},
            {"role": "assistant", "type": "reply", "content": "Later answer"},
        ],
    )

    seen_prompts = []

    def fake_llm(messages, **kwargs):
        seen_prompts.append(messages[-1]["content"])
        return json.dumps({
            "action": "reply_user",
            "thought": "Answering edited question",
            "message_markdown": "New grounded answer for edited question.",
            "memory_updates": [],
        })

    monkeypatch.setattr(llm_manager, "call_llm_tracked", fake_llm)

    ev = _parse_sse(list(agent_service.edit_message_and_rerun_stream(sid, 1, "Edited pivotal question")))
    assert any(e["type"] == "assistant_message" for e in ev)
    assert "Edited pivotal question" in seen_prompts[0]
    assert "Old question" not in seen_prompts[0]
    assert "Later question" not in seen_prompts[0]

    updated = db.get_agent_session(sid)
    assert len(updated["messages"]) == 3
    assert updated["messages"][1]["content"] == "Edited pivotal question"
    assert updated["messages"][1]["edited"] is True
    assert updated["messages"][2]["content"] == "New grounded answer for edited question."


def test_allow_once_covers_multi_call_turn_and_allow_session_overrides_supervised(monkeypatch):
    rid = _seed_report()
    db.set_setting("agent_autonomy_mode", "balanced")
    monkeypatch.setattr(
        agent_tools.web_search,
        "search_battery_knowledge",
        lambda q, **kw: {"query": q, "results": [], "summary": f"Result for {q}"},
    )

    responses = iter([
        # Turn 1: two web_search calls before synthesizing
        json.dumps({"action": "tool_call", "tool": "web_search", "args": {"query": "q1"}, "thought": "Search 1"}),
        json.dumps({"action": "tool_call", "tool": "web_search", "args": {"query": "q2"}, "thought": "Search 2"}),
        json.dumps({"action": "synthesize_report", "thought": "Done", "report_markdown": "# v1", "memory_updates": []}),
        # Turn 2 (follow-up): asks again because allow_once was only for Turn 1
        json.dumps({"action": "tool_call", "tool": "web_search", "args": {"query": "q3"}, "thought": "Search 3"}),
        json.dumps({"action": "reply_user", "thought": "Reply", "message_markdown": "Answered after allow_session."}),
    ])
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *args, **kwargs: next(responses))

    ev1 = _parse_sse(list(agent_service.start_investigation_stream(rid, scope="night")))
    sid = next(e["session_id"] for e in ev1 if e["type"] == "session_created")
    assert any(e["type"] == "tool_approval_required" and e["tool"] == "web_search" for e in ev1)

    # allow_once -> runs q1 AND q2 in the same turn without asking a second time!
    ev2 = _parse_sse(list(agent_service.approve_tool_stream(sid, "allow_once")))
    assert not any(e["type"] == "tool_approval_required" for e in ev2)
    assert sum(1 for e in ev2 if e["type"] == "tool_result" and e["tool"] == "web_search") == 2
    assert any(e["type"] == "completed" for e in ev2)
    assert agent_tools.get_saved_tool_policies()["web_search"] == "ask"

    # Follow-up message -> asks again; now switch global mode to supervised and grant allow_session
    db.set_setting("agent_autonomy_mode", "supervised")
    ev3 = _parse_sse(list(agent_service.send_followup_message_stream(sid, "Check q3 too")))
    assert any(e["type"] == "tool_approval_required" and e["tool"] == "web_search" for e in ev3)

    ev4 = _parse_sse(list(agent_service.approve_tool_stream(sid, "allow_session")))
    assert any(e["type"] == "assistant_message" for e in ev4)
    sess_after = db.get_agent_session(sid)
    assert sess_after["tool_policies"]["web_search"] == "session_auto"
    # Global policy remains untouched
    assert agent_tools.get_saved_tool_policies()["web_search"] == "ask"
    assert agent_tools.resolve_tool_policy("web_search", autonomy_mode="supervised", session_overrides=sess_after["tool_policies"]) == "auto"


def test_normalize_legacy_session_turns_partitions_chronologically():
    rid = _seed_report()
    sess = db.create_agent_session(rid, scope="night")
    sid = sess["id"]
    legacy_trace = [
        {"type": "tool_result", "tool": "inspect_package_details", "args": {"package_or_uid": "gms"}, "output": "Initial GMS"},
        {"type": "reasoning_step", "action": "synthesize_report", "thought": "Write v1", "created_at": "2026-12-01T20:00:05"},
        {"type": "reasoning_step", "action": "reply_user", "thought": "Answer follow-up", "created_at": "2026-12-01T20:05:05"},
        {"type": "tool_result", "tool": "web_search", "args": {"query": "new"}, "output": "Current turn search", "created_at": "2026-12-01T20:10:05"},
    ]
    legacy_msgs = [
        {"role": "assistant", "type": "artifact", "artifact_id": 1, "version": 1, "title": "v1", "created_at": "2026-12-01 20:00:05"},
        {"role": "user", "type": "message", "content": "Follow-up 1", "created_at": "2026-12-01T20:05:00"},
        {"role": "assistant", "type": "reply", "content": "Reply 1", "created_at": "2026-12-01T20:05:05"},
        {"role": "user", "type": "message", "content": "Search web now", "created_at": "2026-12-01T20:10:00"},
    ]
    updated = db.update_agent_session(sid, status="awaiting_approval", trace=legacy_trace, messages=legacy_msgs)
    norm = agent_service.normalize_legacy_session_turns(updated)

    assert len(norm["messages"][0]["steps"]) == 2
    assert norm["messages"][2]["steps"][0]["thought"] == "Answer follow-up"
    # Only the active turn's web_search remains unattached
    unattached = [t for t in norm["trace"] if not t.get("turn_attached")]
    assert len(unattached) == 1
    assert unattached[0]["tool"] == "web_search"


def test_brain_updates_emitted_as_activity_steps_and_legacy_backfill(monkeypatch):
    rid = _seed_report()
    responses = [
        json.dumps({
            "action": "synthesize_report",
            "thought": "Record recurring culprit in Brain and draft report.",
            "report_markdown": "## Diagnosis\nGMS drain.",
            "memory_updates": [
                {
                    "category": "recurring_culprit",
                    "entity_key": "com.google.android.gms",
                    "summary": "High WakeLockTime across nights",
                    "confidence": 0.9,
                }
            ],
        })
    ]

    def fake_ask(*args, **kwargs):
        return responses.pop(0)

    monkeypatch.setattr(agent_service.llm_manager, "call_llm_tracked", fake_ask)

    events = _parse_sse(list(agent_service.start_investigation_stream(rid, scope="night")))
    brain_events = [e for e in events if e.get("type") == "brain_update"]
    assert len(brain_events) == 1
    assert brain_events[0]["memory"]["entity_key"] == "com.google.android.gms"

    comp_ev = [e for e in events if e.get("type") == "completed"][0]
    art_steps = comp_ev["session"]["messages"][0]["steps"]
    brain_steps = [s for s in art_steps if s.get("type") == "brain_update"]
    assert len(brain_steps) == 1
    assert brain_steps[0]["entity_key"] == "com.google.android.gms"
    assert brain_steps[0]["category"] == "recurring_culprit"

    # Legacy session with memory_updates but no brain_update step gets backfilled
    sess2 = db.create_agent_session(rid, scope="night")
    updated2 = db.update_agent_session(
        sess2["id"],
        status="completed",
        trace=[{"type": "reasoning_step", "action": "synthesize_report", "thought": "Done", "created_at": "2026-12-01T20:00:05"}],
        messages=[{"role": "assistant", "type": "artifact", "artifact_id": 2, "version": 1, "title": "v1", "created_at": "2026-12-01T20:00:05"}],
        memory_updates=[{"id": 10, "category": "user_preference", "entity_key": "doze_mode", "summary": "Prefers aggressive Doze", "occurrence_count": 2}],
    )
    norm2 = agent_service.normalize_legacy_session_turns(updated2)
    norm_brain_steps = [s for s in norm2["messages"][0]["steps"] if s.get("type") == "brain_update"]
    assert len(norm_brain_steps) == 1
    assert norm_brain_steps[0]["entity_key"] == "doze_mode"
    assert norm_brain_steps[0]["occurrence_count"] == 2


def test_compare_with_previous_reports_includes_apps_wakeups_and_config_diff():
    r1_id = db.save_report(
        file_hash="cmp_hash_1",
        filename="20261201_bugreport.zip",
        custom_name="Day 1",
        description="",
        initial_analysis="",
        timestamp_str="2026 12 01 07 00 00",
        device_info="Google Blazer | Android 16",
        summary_text="Estimated Power Use:\n  Uid u0a149: 9.4 mAh\n",
        chart_df=pd.DataFrame({"Component": ["Google"], "mAh": [9.4]}),
        history_df=pd.DataFrame({
            "Time": pd.to_datetime(["2026-11-30 23:00:00", "2026-12-01 06:00:00"]),
            "Level": [90, 83],
            "Screen": ["off", "off"],
            "Charging": ["no", "no"],
        }),
        config_snapshot={
            "source": "bugreport",
            "settings": {"global": {"mobile_data_always_on": "1"}, "secure": {}},
            "doze": {"deep_enabled": True, "whitelist_user_apps": ["com.example.keep", "com.example.old"]},
            "appops": {
                "run_any_in_background_ignore": ["com.google.android.googlequicksearchbox"],
                "packages": {"com.google.android.googlequicksearchbox": {"RUN_ANY_IN_BACKGROUND": "ignore"}},
            },
            "standby_buckets": {"com.example.app": {"code": 10, "label": "ACTIVE"}},
        },
        structured_telemetry={
            "apps": [{"uid": "u0a149", "package": "com.google.android.googlequicksearchbox", "friendly": "Google App", "total_mah": 9.4, "fgs_mah": 1.0, "fg_mah": 1.0, "bg_mah": 7.4, "cached_mah": 0.0, "screen_off_mah": 6.0}],
            "wakeup_reasons": [{"reason": "1238 dhdpcie_host_wake", "count": 40108, "duration_str": "6h 42m"}],
            "partial_wakelocks": [],
        },
    )
    r2_id = db.save_report(
        file_hash="cmp_hash_2",
        filename="20261202_bugreport.zip",
        custom_name="Day 2",
        description="",
        initial_analysis="",
        timestamp_str="2026 12 02 07 00 00",
        device_info="Google Blazer | Android 16",
        summary_text="Estimated Power Use:\n  Uid 1021: 54.3 mAh\n",
        chart_df=pd.DataFrame({"Component": ["GPS"], "mAh": [54.3]}),
        history_df=pd.DataFrame({
            "Time": pd.to_datetime(["2026-12-01 23:00:00", "2026-12-02 06:00:00"]),
            "Level": [100, 82],
            "Screen": ["off", "off"],
            "Charging": ["yes", "no"],
        }),
        config_snapshot={
            "source": "bugreport",
            "settings": {"global": {"mobile_data_always_on": "0"}, "secure": {}},
            "doze": {"deep_enabled": True, "whitelist_user_apps": ["com.example.keep"]},
            "appops": {
                "run_any_in_background_ignore": ["com.google.android.googlequicksearchbox", "com.example.new"],
                "packages": {
                    "com.google.android.googlequicksearchbox": {"RUN_ANY_IN_BACKGROUND": "ignore"},
                    "com.example.new": {"RUN_ANY_IN_BACKGROUND": "ignore"},
                },
            },
            "standby_buckets": {"com.example.app": {"code": 45, "label": "RESTRICTED"}},
        },
        structured_telemetry={
            "apps": [{"uid": "1021", "package": "GPS / Location (UID 1021)", "friendly": "GPS / Location", "total_mah": 54.3, "fgs_mah": 0.0, "fg_mah": 0.0, "bg_mah": 54.3, "cached_mah": 0.0, "screen_off_mah": 50.0}],
            "wakeup_reasons": [{"reason": "1238 dhdpcie_host_wake", "count": 19243, "duration_str": "2h 40m"}],
            "partial_wakelocks": [],
        },
    )

    r2 = db.get_report_by_id(r2_id)
    out = agent_tools.execute_tool("compare_with_previous_reports", {"count": 4}, r2, scope="night")
    assert f"CURRENT R#{r2_id}" in out
    assert f"R#{r1_id}" in out
    assert "charging=True" in out
    assert "GPS / Location (UID 1021) (54.3mAh)" in out
    assert "com.google.android.googlequicksearchbox (9.4mAh)" in out
    assert "1238 dhdpcie_host_wake (40108x, 6h 42m)" in out
    assert "Doze user WL diff: -['com.example.old']" in out
    assert "global.mobile_data_always_on: '1' -> '0'" in out
    assert "com.example.new" in out
    assert "com.example.app: ACTIVE -> RESTRICTED" in out


def test_deep_tools_support_historical_report_id():
    r1_id = db.save_report(
        file_hash="hist_hash_1",
        filename="20261201_hist.zip",
        custom_name="Hist 1",
        description="",
        initial_analysis="",
        timestamp_str="2026 12 01 07 00 00",
        device_info="Google Blazer | Android 16",
        summary_text="Estimated Power Use:\n  Uid u0a149: 9.4 mAh\n",
        chart_df=pd.DataFrame({"Component": ["Google"], "mAh": [9.4]}),
        history_df=pd.DataFrame({
            "Time": pd.to_datetime(["2026-11-30 23:00:00", "2026-12-01 06:00:00"]),
            "Level": [90, 83],
            "Screen": ["off", "off"],
            "Charging": ["no", "no"],
        }),
        config_snapshot={
            "source": "bugreport",
            "settings": {"global": {"mobile_data_always_on": "1"}, "secure": {}, "system": {}},
            "doze": {"deep_enabled": True, "whitelist_user_apps": ["com.example.hist"]},
            "appops": {"packages": {"com.example.hist": {"RUN_ANY_IN_BACKGROUND": "ignore"}}},
            "standby_buckets": {"com.example.hist": {"code": 10, "label": "ACTIVE"}},
        },
        structured_telemetry={
            "apps": [{"uid": "u0a149", "package": "com.example.hist", "friendly": "Hist App", "total_mah": 12.5, "fg_mah": 0.0, "bg_mah": 12.5, "fgs_mah": 0.0, "cached_mah": 0.0, "screen_off_mah": 12.5}],
            "partial_wakelocks": [],
        },
        timeline_events=[{"time_str": "2026-12-01T01:15:00", "level": 88, "tokens": ["+wake_lock=u0a149:HistSync"]}],
    )
    r2_id = db.save_report(
        file_hash="hist_hash_2",
        filename="20261202_cur.zip",
        custom_name="Hist 2",
        description="",
        initial_analysis="",
        timestamp_str="2026 12 02 07 00 00",
        device_info="Google Blazer | Android 16",
        summary_text="Estimated Power Use:\n",
        chart_df=pd.DataFrame(),
        history_df=pd.DataFrame(),
        config_snapshot={"source": "bugreport", "settings": {"global": {"mobile_data_always_on": "0"}}, "doze": {}, "appops": {"packages": {}}},
    )
    r2 = db.get_report_by_id(r2_id)

    pkg_out = agent_tools.execute_tool("inspect_package_details", {"package_or_uid": "com.example.hist", "report_id": r1_id}, r2, scope="night")
    assert f"[Package Inspection R#{r1_id}" in pkg_out
    assert "total=12.5 mAh" in pkg_out

    cfg_out = agent_tools.execute_tool("inspect_system_settings", {"keys": ["mobile_data_always_on"], "report_id": r1_id}, r2, scope="night")
    assert f"Snapshot R#{r1_id}" in cfg_out
    assert "global.mobile_data_always_on = 1" in cfg_out

    tl_out = agent_tools.execute_tool("query_timeline_window", {"filter_text": "histsync", "report_id": r1_id, "scope": "night"}, r2, scope="night")
    assert f"[Timeline Events R#{r1_id} in night" in tl_out
    assert "HistSync" in tl_out

    missing_out = agent_tools.execute_tool("inspect_package_details", {"package_or_uid": "com.example.hist", "report_id": 999999}, r2, scope="night")
    assert "not found" in missing_out


def test_compare_with_previous_reports_returns_all_ten_without_truncating_table():
    rids = []
    for day in range(1, 12):
        rid = db.save_report(
            file_hash=f"ten_hash_{day}",
            filename=f"202611{day:02d}_bugreport.zip",
            custom_name=f"Day {day}",
            description="",
            initial_analysis="",
            timestamp_str=f"2026 11 {day:02d} 07 {day:02d} 00",
            device_info="Google Blazer | Android 16",
            summary_text="Estimated Power Use:\n",
            chart_df=pd.DataFrame({"Component": ["Android System"], "mAh": [50.0 + day]}),
            history_df=pd.DataFrame({
                "Time": pd.to_datetime([f"2026-11-{day:02d} 00:00:00", f"2026-11-{day:02d} 06:00:00"]),
                "Level": [90, 80],
                "Screen": ["off", "off"],
                "Charging": ["no", "no"],
            }),
            config_snapshot={"source": "bugreport", "settings": {"global": {"mobile_data_always_on": "1"}}, "doze": {}, "appops": {}},
            structured_telemetry={
                "apps": [{"uid": "1000", "package": "Android System", "friendly": "Android System", "total_mah": 50.0 + day, "fgs_mah": 0.0, "fg_mah": 0.0, "bg_mah": 50.0, "cached_mah": 0.0, "screen_off_mah": 50.0}],
                "wakeup_reasons": [{"reason": "1238 dhdpcie_host_wake", "count": 1000 * day, "duration_str": "1h 10m 0s"}],
                "partial_wakelocks": [],
            },
        )
        rids.append(rid)

    cur = db.get_report_by_id(rids[-1])
    out = agent_tools.execute_tool("compare_with_previous_reports", {"count": 10}, cur, scope="night")
    for idx, rid in enumerate(rids, 1):
        assert f"R#{rid} [2026-11-{idx:02d} 07:{idx:02d}]" in out


def test_compare_package_history_and_get_scope_telemetry():
    r1_id = db.save_report(
        file_hash="pkg_hist_1",
        filename="20261130_bugreport.zip",
        custom_name="Day 1",
        description="",
        initial_analysis="",
        timestamp_str="2026 11 30 11 39 33",
        device_info="Google Blazer | Android 16",
        summary_text="Estimated Power Use:\n",
        chart_df=pd.DataFrame({"Component": ["Whereami"], "mAh": [314.0]}),
        history_df=pd.DataFrame({
            "Time": pd.to_datetime(["2026-11-29 22:00:00", "2026-11-30 06:00:00"]),
            "Level": [91, 69],
            "Screen": ["off", "off"],
            "Charging": ["no", "no"],
        }),
        config_snapshot={"source": "bugreport", "doze": {"whitelist_user_apps": ["online.hatala.whereami"]}, "appops": {"packages": {}}},
        structured_telemetry={
            "apps": [{"uid": "u0a200", "package": "online.hatala.whereami", "friendly": "Whereami", "total_mah": 314.0, "screen_off_mah": 200.0, "fgs_mah": 105.0, "bg_mah": 109.0, "fg_mah": 0.0, "cached_mah": 0.0}],
            "partial_wakelocks": [{"package": "online.hatala.whereami", "uid": "u0a200", "tag": "WhereAmI:MotionBurst", "duration_str": "1h 12m", "count": 40}],
        },
    )
    r2_id = db.save_report(
        file_hash="pkg_hist_2",
        filename="20261201_bugreport.zip",
        custom_name="Day 2",
        description="",
        initial_analysis="",
        timestamp_str="2026 12 01 20 13 09",
        device_info="Google Blazer | Android 16",
        summary_text="Estimated Power Use:\n",
        chart_df=pd.DataFrame({"Component": ["Whereami"], "mAh": [0.9]}),
        history_df=pd.DataFrame({
            "Time": pd.to_datetime(["2026-11-30 22:00:00", "2026-12-01 06:00:00", "2026-12-01 12:00:00"]),
            "Level": [89, 67, 55],
            "Screen": ["off", "off", "on"],
            "Charging": ["no", "no", "no"],
        }),
        config_snapshot={"source": "bugreport", "doze": {"whitelist_user_apps": ["online.hatala.whereami"]}, "appops": {"packages": {}}},
        structured_telemetry={
            "apps": [{"uid": "u0a200", "package": "online.hatala.whereami", "friendly": "Whereami", "total_mah": 0.9, "screen_off_mah": 0.85, "fgs_mah": 0.0, "bg_mah": 0.9, "fg_mah": 0.0, "cached_mah": 0.0}],
            "partial_wakelocks": [],
        },
    )
    r2 = db.get_report_by_id(r2_id)
    hist_out = agent_tools.execute_tool("compare_package_history", {"package_or_uid": "whereami", "count": 5}, r2, scope="night")
    assert f"CURRENT R#{r2_id}" in hist_out
    assert f"R#{r1_id}" in hist_out
    assert "total=314.00mAh" in hist_out
    assert "total=0.90mAh" in hist_out
    assert "WhereAmI:MotionBurst" in hist_out

    scope_out = agent_tools.execute_tool("get_scope_telemetry", {"scope": "all"}, r2, scope="night")
    assert f"[Scope Telemetry R#{r2_id} (all)]" in scope_out
    assert "Drop: 34%" in scope_out


def test_mid_turn_compaction_preserves_current_turn_and_tool_dedup(monkeypatch):
    rid = _seed_report()
    sess = db.create_agent_session(rid, scope="night")
    sid = sess["id"]
    # Seed 3 prior-turn tool results so exclude_current_turn=True only touches prior turns
    db.update_agent_session(
        sid,
        trace=[
            {"type": "tool_result", "tool": "inspect_system_settings", "args": {}, "output": "old1", "turn_attached": True, "compacted": False},
            {"type": "tool_result", "tool": "inspect_system_settings", "args": {}, "output": "old2", "turn_attached": True, "compacted": False},
            {"type": "tool_result", "tool": "inspect_package_details", "args": {"package_or_uid": "gms"}, "output": "cur_turn_keep", "turn_attached": False, "compacted": False},
        ],
    )
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *a, **kw: "Prior digest summary.")
    res = agent_service.compact_session_context(sid, keep_recent_messages=0, exclude_current_turn=True)
    assert res["compacted"] is True
    sess_after = db.get_agent_session(sid)
    cur_items = [t for t in sess_after["trace"] if t.get("output") == "cur_turn_keep"]
    assert len(cur_items) == 1 and cur_items[0]["compacted"] is False

    # Verify duplicate compare_with_previous_reports calls in the same turn are deduplicated
    calls = []
    responses = [
        json.dumps({"action": "tool_call", "tool": "compare_with_previous_reports", "args": {"count": 4}, "thought": "First fetch"}),
        json.dumps({"action": "tool_call", "tool": "compare_with_previous_reports", "args": {"count": 4}, "thought": "Duplicate fetch"}),
        json.dumps({"action": "synthesize_report", "report_title": "Test Title", "report_markdown": "## Summary\nDone.", "memory_updates": []}),
    ]

    def fake_llm(*args, **kwargs):
        return responses.pop(0)

    orig_exec = agent_tools.execute_tool

    def spy_exec(tid, targs, rep, **kw):
        calls.append(tid)
        return orig_exec(tid, targs, rep, **kw)

    monkeypatch.setattr(llm_manager, "call_llm_tracked", fake_llm)
    monkeypatch.setattr(agent_tools, "execute_tool", spy_exec)
    list(agent_service.start_investigation_stream(rid, scope="night"))
    assert calls.count("compare_with_previous_reports") == 1


def test_descriptive_artifact_title_and_no_duplicate_v1_seeding():
    rid = _seed_report()
    title = db.build_descriptive_artifact_title(
        scope="night",
        kpis={"rate_per_hr": 2.5, "drop_pct": 20},
        content_md="# 1. Executive Summary\n## Wi-Fi Wakeups & GPS Spike\nDetails",
        mode="interactive",
    )
    assert title == "Night Drain (2.50%/hr, -20%) · Wi-Fi Wakeups & GPS Spike"

    # Normalize lowercase LLM heading in descriptive title
    norm_title = db.build_descriptive_artifact_title(
        scope="night",
        kpis={"rate_per_hr": 0.61, "drop_pct": 5},
        content_md="### 2. root-Cause Analysis (Actionable Culprits)\nDetails",
        mode="one_shot",
    )
    assert norm_title == "Night Drain (0.61%/hr, -5%) · Root-Cause Analysis (Actionable Culprits)"

    # Seeding twice is strictly idempotent and never duplicates v1
    db.update_report_analysis(rid, "## Diagnosis\nTest analysis.", "trace", "2026-12-03 10:00:00", scope="all", meta={"mode": "one_shot"})
    db.ensure_legacy_artifacts_seeded(rid)
    db.ensure_legacy_artifacts_seeded(rid)
    arts = db.list_report_artifacts(rid, scope="all")
    assert len(arts) == 1


def test_conversation_context_anchors_to_latest_interactive_artifact():
    rid = _seed_report()
    # Case 1: Only One-Shot reports exist -> catalog-only (never auto-attach One-Shot body text)
    db.create_report_artifact(
        report_id=rid,
        scope="night",
        mode="one_shot",
        title="Night Drain (0.61%/hr, -5%) · One-Shot",
        content_md="One-shot body should not be auto-attached",
    )
    ctx_one_shot_only = agent_service._build_conversation_context({
        "report_id": rid,
        "scope": "night",
        "trace": [],
        "qa_history": [],
        "messages": [],
    })
    assert "One-shot body should not be auto-attached" not in ctx_one_shot_only
    assert "AVAILABLE ONE-SHOT REPORTS (ON-DEMAND VIA inspect_saved_diagnoses)" in ctx_one_shot_only
    assert "night v1" in ctx_one_shot_only

    # Case 2: Holistic Interactive Dossier saved on scope='all' -> anchored even when viewing scope='night'
    db.create_report_artifact(
        report_id=rid,
        scope="all",
        mode="interactive",
        title="Holistic Dossier v1",
        content_md="Interactive holistic body v1",
    )
    ctx_with_dossier = agent_service._build_conversation_context({
        "report_id": rid,
        "scope": "night",
        "trace": [],
        "qa_history": [],
        "messages": [],
    })
    assert "ACTIVE INTERACTIVE DOSSIER" in ctx_with_dossier
    assert "Interactive holistic body v1" in ctx_with_dossier
    assert "One-shot body should not be auto-attached" not in ctx_with_dossier
    assert "AVAILABLE ONE-SHOT REPORTS (ON-DEMAND VIA inspect_saved_diagnoses)" in ctx_with_dossier


def test_synthesize_report_completeness_retry(monkeypatch):
    rid = _seed_report()
    truncated_body = "### 1. Executive Summary & Drain Profile\n" + ("Detailed summary text. " * 20)
    full_body = (
        "### 1. Executive Summary & Drain Profile\nFull summary.\n\n"
        "### 2. Root-Cause Analysis & Telemetry Evidence\nRoot cause.\n\n"
        "### 3. Historical Comparison & Pinned Monitoring Rules\nComparison.\n\n"
        "### 4. Prioritized Action Plan & Trade-Offs\nActions."
    )
    responses = [
        json.dumps({
            "action": "synthesize_report",
            "report_title": "Truncated Title",
            "report_markdown": truncated_body,
            "memory_updates": [],
        }),
        json.dumps({
            "action": "synthesize_report",
            "report_title": "Complete Title",
            "report_markdown": full_body,
            "memory_updates": [],
        }),
    ]
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *a, **kw: responses.pop(0))
    events = list(agent_service.start_investigation_stream(rid, scope="night"))
    art_events = [e for e in events if '"type": "artifact"' in e]
    assert len(art_events) == 1
    arts = db.list_report_artifacts(rid, scope="night")
    assert "Prioritized Action Plan" in arts[0]["content_md"]


def test_synthesize_report_missing_section4_triggers_retry(monkeypatch):
    """A 3-section report (missing ### 4. / Action Plan) must trigger the completeness retry."""
    rid = _seed_report()
    three_section_body = (
        "### 1. Executive Summary & Drain Profile\n" + ("Summary details. " * 10) + "\n\n"
        "### 2. Root-Cause Analysis & Telemetry Evidence\n" + ("Telemetry details. " * 10) + "\n\n"
        "### 3. Historical Comparison & Pinned Monitoring Rules\nComparison details."
    )
    full_body = (
        "### 1. Executive Summary & Drain Profile\nFull summary.\n\n"
        "### 2. Root-Cause Analysis & Telemetry Evidence\nRoot cause.\n\n"
        "### 3. Historical Comparison & Pinned Monitoring Rules\nComparison.\n\n"
        "### 4. Prioritized Action Plan & Trade-Offs\nActions."
    )
    responses = [
        json.dumps({
            "action": "synthesize_report",
            "report_title": "Missing Section 4",
            "report_markdown": three_section_body,
            "memory_updates": [],
        }),
        json.dumps({
            "action": "synthesize_report",
            "report_title": "Complete 4 Sections",
            "report_markdown": full_body,
            "memory_updates": [],
        }),
    ]
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *a, **kw: responses.pop(0))
    events = list(agent_service.start_investigation_stream(rid, scope="night"))
    art_events = [e for e in events if '"type": "artifact"' in e]
    assert len(art_events) == 1
    arts = db.list_report_artifacts(rid, scope="night")
    assert "### 4. Prioritized Action Plan & Trade-Offs" in arts[0]["content_md"]


def test_fresh_scope_tool_verification_guardrail_and_presets(monkeypatch):
    assert "live_adb_probe" in agent_service._ADVISOR_PRESETS
    assert "propose_experiment" in agent_service._ADVISOR_PRESETS
    assert "Do NOT emit `synthesize_report` yet" in agent_service._ADVISOR_PRESETS["investigate"]
    import inspect
    assert "recycling older DHCP IPs from Agent Brain memory" in inspect.getsource(agent_service._build_system_prompt)

    # Seed two reports for the same device so fresh-scope tool verification applies
    rid1 = _seed_report()
    rid2 = db.save_report(
        file_hash="hash_scope_guard_2",
        filename="bugreport_2.zip",
        custom_name="Night 2",
        description="",
        timestamp_str="2026-12-02 08:00",
        device_info="Google Blazer | Build: TEST1 | Capacity: 4822 mAh",
        summary_text="Estimated power use (mAh):\n  CPU: 100 mAh",
        chart_df=pd.DataFrame([{"Component": "CPU", "mAh": 100.0}]),
        history_df=pd.DataFrame([{"Time": pd.Timestamp("2026-12-01 23:00:00"), "Level": 95, "Screen": "off"}]),
        initial_analysis="Pending",
        reasoning_trace="Initial",
        device_key="Google Blazer",
    )
    assert rid2 > rid1

    full_body = (
        "### 1. Executive Summary & Drain Profile\nFull summary.\n\n"
        "### 2. Root-Cause Analysis & Telemetry Evidence\nRoot cause.\n\n"
        "### 3. Historical Comparison & Pinned Monitoring Rules\nComparison.\n\n"
        "### 4. Prioritized Action Plan & Trade-Offs\nActions."
    )
    responses = [
        # 1st attempt: jumps straight to synthesize_report with 0 tools -> should be rejected once
        json.dumps({
            "action": "synthesize_report",
            "report_title": "Unverified Report",
            "report_markdown": full_body,
            "memory_updates": [],
        }),
        # 2nd attempt: calls compare_with_previous_reports
        json.dumps({
            "action": "tool_call",
            "tool": "compare_with_previous_reports",
            "args": {"count": 4, "scope": "all"},
            "thought": "Verify exact scope metrics first",
        }),
        # 3rd attempt: now synthesize_report succeeds
        json.dumps({
            "action": "synthesize_report",
            "report_title": "Verified Full Report",
            "report_markdown": full_body,
            "memory_updates": [],
        }),
    ]
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *a, **kw: responses.pop(0))
    events = _parse_sse(
        list(
            agent_service.start_or_continue_device_advisor_stream(
                device_key="Google Blazer",
                report_id=rid2,
                scope="all",
                action_preset="write_report",
                request_new_report=True,
            )
        )
    )
    tool_events = [e for e in events if e.get("type") == "tool_result"]
    assert len(tool_events) == 1
    assert tool_events[0]["tool"] == "compare_with_previous_reports"
    assert any(e.get("type") == "completed" for e in events)


def test_investigate_preset_stores_clean_label_and_guards_empty_reply(monkeypatch):
    rid1 = _seed_report()
    rid2 = db.save_report(
        file_hash="hash_empty_guard_2",
        filename="Day82_bugreport.zip",
        custom_name="Day 82",
        description="",
        timestamp_str="2026-12-10 10:04",
        device_info="Google Blazer | Build: TEST1 | Capacity: 4822 mAh",
        summary_text="Estimated power use (mAh):\n  CPU: 100 mAh",
        chart_df=pd.DataFrame([{"Component": "CPU", "mAh": 100.0}]),
        history_df=pd.DataFrame([{"Time": pd.Timestamp("2026-12-10 01:00:00"), "Level": 90, "Screen": "off"}]),
        initial_analysis="Pending",
        reasoning_trace="Initial",
        device_key="Google Blazer",
    )
    assert rid2 > rid1

    responses = [
        # 1st attempt: empty response -> must retry instead of hollow JSON repair or blank reply
        "",
        # 2nd attempt: hollow reply_user with empty message_markdown -> must retry / force tool verification
        json.dumps({"action": "reply_user", "thought": "", "message_markdown": ""}),
        # 3rd attempt: properly inspects history first
        json.dumps({
            "action": "tool_call",
            "tool": "compare_with_previous_reports",
            "args": {"count": 4, "scope": "all"},
            "thought": "Compare multi-night telemetry before replying",
        }),
        # 4th attempt: substantive grounded reply_user
        json.dumps({
            "action": "reply_user",
            "thought": "Evidence verified",
            "message_markdown": "### Findings\nDrain is 2.78%/hr.\n\n**Next Step:** Click Write Report to save a Canvas summary.",
            "memory_updates": [],
        }),
    ]
    calls = {"n": 0}

    def _fake_llm(*args, **kwargs):
        idx = calls["n"]
        calls["n"] += 1
        return responses[idx] if idx < len(responses) else responses[-1]

    monkeypatch.setattr(llm_manager, "call_llm_tracked", _fake_llm)
    events = _parse_sse(
        list(
            agent_service.start_or_continue_device_advisor_stream(
                device_key="Google Blazer",
                report_id=rid2,
                scope="all",
                action_preset="investigate",
            )
        )
    )
    msg_events = [e for e in events if e.get("type") == "assistant_message"]
    assert len(msg_events) == 1
    assert "Drain is 2.78%/hr" in msg_events[0]["message"]["content"]

    sess = db.get_active_device_agent_session("Google Blazer")
    user_msgs = [m for m in sess["messages"] if m.get("role") == "user"]
    assert user_msgs[-1]["content"] == f"Investigate: Day 82 (#{rid2}) · Full Timeline"
    assert user_msgs[-1]["preset"] == "investigate"
    assert "Do NOT emit" not in user_msgs[-1]["content"]
    assistant_msgs = [m for m in sess["messages"] if m.get("role") == "assistant"]
    assert all((m.get("content") or "").strip() for m in assistant_msgs)


def test_adb_inspect_dedup_ignores_max_lines_and_rewrites_wifi_multicast(monkeypatch):
    import adb_service
    import agent_tools

    # 1. Verify agent_tools rewrites invalid 'dumpsys wifi multicast' to filtered 'dumpsys wifi'
    captured_cmds = []

    def _fake_inspect(cmd, **kwargs):
        captured_cmds.append((cmd, kwargs.get("filter_regex")))
        return {
            "success": True,
            "serial": "pixel-serial",
            "command": cmd,
            "lines": ["mMulticastEnabled=false"],
            "total_matched_lines": 1,
        }

    monkeypatch.setattr(adb_service, "run_inspect", _fake_inspect)
    monkeypatch.setattr(adb_service, "get_adb_status", lambda *a, **kw: {
        "available": True,
        "devices": [{"serial": "pixel-serial", "state": "device"}],
    })
    rid1 = _seed_report()
    rid2 = db.save_report(
        file_hash="hash_adb_dedup_2",
        filename="Day82_dedup.zip",
        custom_name="Day 82",
        description="",
        timestamp_str="2026-12-10 10:04",
        device_info="Google Blazer | Build: TEST1 | Capacity: 4822 mAh",
        summary_text="Estimated power use (mAh):\n  CPU: 100 mAh",
        chart_df=pd.DataFrame([{"Component": "CPU", "mAh": 100.0}]),
        history_df=pd.DataFrame([{"Time": pd.Timestamp("2026-12-10 01:00:00"), "Level": 90, "Screen": "off"}]),
        initial_analysis="Pending",
        reasoning_trace="Initial",
        device_key="Google Blazer",
    )
    out = agent_tools.execute_tool(
        "adb_inspect",
        {"command": "dumpsys wifi multicast", "max_lines": 50},
        db.get_report_by_id(rid2),
    )
    assert "mMulticastEnabled=false" in out
    assert captured_cmds[0][0] == "dumpsys wifi"
    assert "Multicast" in (captured_cmds[0][1] or "")

    # 2. Verify bumping max_lines (50 -> 60) triggers per-turn deduplication in live_adb_probe,
    #    and subsequent investigate still requires compare_with_previous_reports
    db.set_setting("agent_tool_policies", json.dumps({"adb_inspect": "auto"}))
    responses_adb = [
        json.dumps({"action": "tool_call", "tool": "adb_inspect", "args": {"command": "dumpsys wifi", "max_lines": 50}, "thought": "1st"}),
        json.dumps({"action": "tool_call", "tool": "adb_inspect", "args": {"command": "dumpsys wifi", "max_lines": 60}, "thought": "2nd bump"}),
        json.dumps({"action": "reply_user", "thought": "Done", "message_markdown": "ADB verified."}),
    ]
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *a, **kw: responses_adb.pop(0))
    events_adb = _parse_sse(
        list(
            agent_service.start_or_continue_device_advisor_stream(
                device_key="Google Blazer",
                report_id=rid2,
                scope="night",
                action_preset="live_adb_probe",
            )
        )
    )
    tool_events_adb = [e for e in events_adb if e.get("type") == "tool_result"]
    assert [e["tool"] for e in tool_events_adb] == ["adb_inspect"]

    responses_inv = [
        # Try replying without compare_with_previous_reports -> rejected once despite earlier adb_inspect
        json.dumps({"action": "reply_user", "thought": "Skip compare", "message_markdown": "Too early."}),
        json.dumps({"action": "tool_call", "tool": "compare_with_previous_reports", "args": {"count": 4, "scope": "night"}, "thought": "Compare"}),
        json.dumps({"action": "reply_user", "thought": "Done", "message_markdown": "Verified comparison and live ADB."}),
    ]
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *a, **kw: responses_inv.pop(0))
    events = _parse_sse(
        list(
            agent_service.start_or_continue_device_advisor_stream(
                device_key="Google Blazer",
                report_id=rid2,
                scope="night",
                action_preset="investigate",
            )
        )
    )
    tool_events = [e for e in events if e.get("type") == "tool_result"]
    assert [e["tool"] for e in tool_events] == ["compare_with_previous_reports"]
    msg_events = [e for e in events if e.get("type") == "assistant_message"]
    assert "Verified comparison and live ADB." in msg_events[0]["message"]["content"]


def test_consecutive_dedups_force_immediate_reply_without_looping(monkeypatch):
    """Two consecutive [Dedup] tool calls must cap tool_calls_this_turn and force immediate finalization."""
    import agent_tools

    report_id = _seed_report()
    db.set_setting("agent_tool_policies", json.dumps({"adb_inspect": "auto"}))
    monkeypatch.setattr(agent_tools, "execute_tool", lambda *a, **kw: "Multicaster{localWifi uid=10480}")

    captured_directives = []
    responses = [
        json.dumps({"action": "tool_call", "tool": "adb_inspect", "args": {"command": "dumpsys wifi"}, "thought": "1st"}),
        json.dumps({"action": "tool_call", "tool": "adb_inspect", "args": {"command": "dumpsys wifi"}, "thought": "dup 1"}),
        json.dumps({"action": "tool_call", "tool": "adb_inspect", "args": {"command": "dumpsys wifi"}, "thought": "dup 2"}),
        json.dumps({"action": "reply_user", "thought": "Final", "message_markdown": "Tuya Smart holds localWifi multicast lock."}),
    ]

    def fake_call_llm(messages, **kwargs):
        captured_directives.append(messages[-1]["content"])
        return responses.pop(0)

    monkeypatch.setattr(llm_manager, "call_llm_tracked", fake_call_llm)
    events = _parse_sse(
        list(
            agent_service.start_or_continue_device_advisor_stream(
                device_key="Google Blazer",
                report_id=report_id,
                scope="night",
                action_preset="live_adb_probe",
            )
        )
    )
    tool_results = [e for e in events if e.get("type") == "tool_result"]
    assert [e["tool"] for e in tool_results] == ["adb_inspect"]
    assert any("Repeated duplicate tool calls detected" in d for d in captured_directives)
    msg_events = [e for e in events if e.get("type") == "assistant_message"]
    assert "Tuya Smart holds localWifi multicast lock." in msg_events[0]["message"]["content"]


def test_adb_inspect_per_command_cap_and_multicast_active_vs_history(monkeypatch):
    """3rd dumpsys wifi with tweaked filter_regex hits dedup, and WifiMulticastLockManager separates active vs historical."""
    import adb_service
    import agent_tools

    report_id = _seed_report()
    db.set_setting("agent_tool_policies", json.dumps({"adb_inspect": "auto"}))

    sample_wifi_lines = [
        "mInIdleMode false",
        "mStaFrequency: 5220",
        "mMulticastEnabled 2887",
        "Active lock owners: {10167=2}",
        "2026-12-10T21:13:46 - uid=10422, lockTag=multicast.test, packageName=com.xiaomi.smarthome, durationMs=655",
    ]
    monkeypatch.setattr(
        adb_service,
        "run_inspect",
        lambda *a, **kw: {
            "success": True,
            "serial": "192.168.1.100:41295",
            "command": "dumpsys wifi",
            "lines": sample_wifi_lines,
            "total_matched_lines": len(sample_wifi_lines),
        },
    )

    rep = db.get_report_by_id(report_id)
    out = agent_tools.execute_tool("adb_inspect", {"command": "dumpsys wifi", "filter_regex": "Multicast"}, rep)
    assert "CURRENTLY ACTIVE Multicast Locks:" in out
    assert "NONE (no app currently holds an active WifiManager.MulticastLock)" in out
    assert "Historical Multicast Lock Log (ALREADY RELEASED - NOT currently active):" in out

    # Now verify 3rd dumpsys wifi with tweaked filter_regex is blocked by per-command cap (max 2)
    exec_calls = []
    monkeypatch.setattr(
        agent_tools,
        "execute_tool",
        lambda t_name, t_args, *a, **kw: (exec_calls.append(t_args) or "ok"),
    )
    responses = [
        json.dumps({"action": "tool_call", "tool": "adb_inspect", "args": {"command": "dumpsys wifi", "filter_regex": "Multicast"}, "thought": "1"}),
        json.dumps({"action": "tool_call", "tool": "adb_inspect", "args": {"command": "dumpsys wifi", "filter_regex": "Multicast|lock"}, "thought": "2"}),
        json.dumps({"action": "tool_call", "tool": "adb_inspect", "args": {"command": "dumpsys wifi", "filter_regex": "Multicast|lock|uid"}, "thought": "3"}),
        json.dumps({"action": "reply_user", "thought": "Done", "message_markdown": "Checked live Wi-Fi."}),
    ]
    monkeypatch.setattr(llm_manager, "call_llm_tracked", lambda *a, **kw: responses.pop(0))
    events = _parse_sse(
        list(
            agent_service.start_or_continue_device_advisor_stream(
                device_key="Google Blazer",
                report_id=report_id,
                scope="night",
                action_preset="live_adb_probe",
            )
        )
    )
    assert len(exec_calls) == 2
    sess = db.get_active_device_agent_session("Google Blazer")
    dedup_results = [t for t in (sess.get("trace") or []) if t.get("type") == "tool_result" and t.get("dedup")]
    assert len(dedup_results) == 1


def test_compare_with_previous_reports_custom_scope_and_wlan_delta():
    from datetime import datetime, timedelta
    import agent_tools

    now = datetime(2026, 12, 10, 20, 0, 0)
    df = pd.DataFrame({
        "Time": [now, now + timedelta(hours=2), now + timedelta(hours=10)],
        "Level": [90, 88, 78],
        "Screen": ["on", "off", "off"],
    })
    r1 = db.save_report(
        file_hash="cmp_wlan_r1",
        filename="r1.zip",
        custom_name="R1",
        description="",
        timestamp_str="2026-12-10 06:00",
        device_info="Google Blazer | Build: TEST | Capacity: 4822 mAh",
        summary_text="",
        chart_df=pd.DataFrame(),
        history_df=df,
        initial_analysis="Init",
        reasoning_trace="Trace",
        structured_telemetry={
            "wifi_multicast_forensics": {
                "wlan_wake_reasons": {"rx_unicast": 1000, "rx_multicast": 50, "rx_broadcast": 100}
            }
        },
    )
    r2 = db.save_report(
        file_hash="cmp_wlan_r2",
        filename="r2.zip",
        custom_name="R2",
        description="",
        timestamp_str="2026-12-11 06:00",
        device_info="Google Blazer | Build: TEST | Capacity: 4822 mAh",
        summary_text="",
        chart_df=pd.DataFrame(),
        history_df=df,
        initial_analysis="Init",
        reasoning_trace="Trace",
        structured_telemetry={
            "wifi_multicast_forensics": {
                "wlan_wake_reasons": {"rx_unicast": 2000, "rx_multicast": 51, "rx_broadcast": 102}
            }
        },
    )
    out = agent_tools.execute_tool(
        "compare_with_previous_reports",
        {"count": 2, "scope": "custom"},
        db.get_report_by_id(r2),
        scope="custom",
        custom_start="20:00",
        custom_end="06:00",
    )
    assert "(custom 20:00-06:00)" in out
    assert f"Inter-Report WLAN RX Wake Delta (R#{r1} -> R#{r2}" in out
    assert "+1,003 total (+1,000 unicast [99.7%], +2 broadcast, +1 multicast)" in out


def test_summarize_live_wifi_multicast_resolves_numeric_uids():
    import agent_tools

    lines = [
        "mMulticastEnabled 1",
        "Active lock owners:",
        "Multicaster{com.ckjmdns.RNReactNativeCkMdnsModule uid=10504 tag=ck}",
        "Inactive lock owners:",
        "lockTag=MdnsServiceBrowserImpl uid=10167 durationMs=5000",
    ]
    out = agent_tools._summarize_live_wifi_multicast(
        lines,
        uid_map={"u0a504": "eWeLink Smart Home", "u0a167": "Google Play Services"},
    )
    assert out is not None
    assert "uid=10504 [Resolved: eWeLink Smart Home]" in out
    assert "uid=10167 [Resolved: Google Play Services]" in out


def test_custom_bounds_change_compacts_stale_tools_and_injects_override(monkeypatch):
    rid = _seed_report()
    rep = db.get_report_by_id(rid)
    sess = db.create_agent_session(
        report_id=rid,
        device_key="Google Blazer",
        scope="custom",
        custom_start="2026-12-03T22:00:00",
        custom_end="2026-12-04T07:47:00",
    )
    db.update_agent_session(
        sess["id"],
        trace=[
            {"type": "tool_result", "tool": "get_scope_telemetry", "args": {"scope": "custom"}, "output": "old 24h", "compacted": False},
            {"type": "tool_result", "tool": "inspect_package_details", "args": {"package": "foo"}, "output": "pkg", "compacted": False},
        ],
    )
    res = agent_service.switch_session_focus(
        sess["id"],
        report_id=rid,
        scope="custom",
        custom_start="2026-12-04T00:00:00",
        custom_end="2026-12-04T06:00:00",
    )
    updated_trace = res["session"]["trace"]
    assert updated_trace[0]["compacted"] is True
    assert updated_trace[1]["compacted"] is False

    prompt = agent_service._build_system_prompt(
        rep,
        scope="custom",
        digest_text="=== EXECUTIVE TELEMETRY DIGEST ===",
        temporal_ctx="",
        drift_info={},
        brain_card={},
        tool_policies={"get_scope_telemetry": "always_allow"},
    )
    assert "ACTIVE CUSTOM WINDOW OVERRIDE" in prompt


def test_audit_device_and_save_dossier_presets_and_ledger_rule():
    import inspect
    assert "audit_device" in agent_service._ADVISOR_PRESETS
    assert "save_dossier" in agent_service._ADVISOR_PRESETS
    assert "DETERMINISTIC FORENSIC OPPORTUNITY LEDGER" in agent_service._ADVISOR_PRESETS["audit_device"]
    assert "OPPORTUNITY LEDGER FIRST" in inspect.getsource(agent_service._build_system_prompt)
    rep = {"id": 97, "custom_name": "Day 85", "filename": "r97.zip"}
    assert "Audit Device: Day 85 (#97)" in agent_service._format_preset_display_label("audit_device", rep, "all")
    assert "Save Optimization Dossier: Day 85 (#97)" in agent_service._format_preset_display_label("save_dossier", rep, "all")


def test_historical_causality_guardrail_forces_compare_tool_and_transitions(monkeypatch):
    import pandas as pd

    r1_id = db.save_report(
        file_hash="hist_guard_1",
        filename="20261211_bugreport.zip",
        custom_name="Day 83",
        description="",
        initial_analysis="",
        timestamp_str="2026 12 11 06 00 00",
        device_info="Google Blazer | Build: CP3A.261005.005 | Android 16",
        summary_text="Estimated Power Use:\n",
        chart_df=pd.DataFrame({"Component": ["Wi-Fi"], "mAh": [100.0]}),
        history_df=pd.DataFrame({
            "Time": pd.to_datetime(["2026-12-10 22:00:00", "2026-12-11 06:00:00"]),
            "Level": [90, 75],
            "Screen": ["off", "off"],
            "Charging": ["no", "no"],
        }),
        config_snapshot={
            "source": "bugreport",
            "settings": {"global": {"mobile_data_always_on": "0"}},
            "doze": {},
            "appops": {"run_in_background_ignore": ["com.example.old"], "run_any_in_background_ignore": []},
        },
        structured_telemetry={"apps": [], "wakeup_reasons": [], "partial_wakelocks": []},
    )
    r2_id = db.save_report(
        file_hash="hist_guard_2",
        filename="20261213_bugreport.zip",
        custom_name="Day 85",
        description="",
        initial_analysis="",
        timestamp_str="2026 12 13 06 00 00",
        device_info="Google Blazer | Build: CP4A.261205.008.B3 | Android 16",
        summary_text="Estimated Power Use:\n",
        chart_df=pd.DataFrame({"Component": ["Wi-Fi"], "mAh": [20.0]}),
        history_df=pd.DataFrame({
            "Time": pd.to_datetime(["2026-12-12 22:00:00", "2026-12-13 06:00:00"]),
            "Level": [90, 84],
            "Screen": ["off", "off"],
            "Charging": ["no", "no"],
        }),
        config_snapshot={
            "source": "bugreport",
            "settings": {"global": {"mobile_data_always_on": "0"}},
            "doze": {},
            "appops": {"run_in_background_ignore": ["com.example.old", "com.example.new"], "run_any_in_background_ignore": []},
        },
        structured_telemetry={
            "apps": [],
            "wakeup_reasons": [],
            "partial_wakelocks": [],
            "wifi_multicast_forensics": {"locks_held": [{"package": "com.coolkit", "tag": "mDNS"}]},
        },
    )
    r3_id = db.save_report(
        file_hash="hist_guard_3",
        filename="20261214_bugreport.zip",
        custom_name="Day 86",
        description="",
        initial_analysis="",
        timestamp_str="2026 12 14 06 00 00",
        device_info="Google Blazer | Build: CP4A.261205.008.B3 | Android 16",
        summary_text="Estimated Power Use:\n",
        chart_df=pd.DataFrame({"Component": ["Wi-Fi"], "mAh": [18.0]}),
        history_df=pd.DataFrame({
            "Time": pd.to_datetime(["2026-12-13 22:00:00", "2026-12-14 06:00:00"]),
            "Level": [90, 85],
            "Screen": ["off", "off"],
            "Charging": ["no", "no"],
        }),
        config_snapshot={
            "source": "bugreport",
            "settings": {"global": {"mobile_data_always_on": "0"}},
            "doze": {},
            "appops": {"run_in_background_ignore": ["com.example.old", "com.example.new"], "run_any_in_background_ignore": []},
        },
        structured_telemetry={"apps": [], "wakeup_reasons": [], "partial_wakelocks": []},
    )

    cur = db.get_report_by_id(r3_id)
    cmp_out = agent_tools.execute_tool("compare_with_previous_reports", {"count": 10}, cur, scope="night")
    assert "build=CP3A.261005.005" in cmp_out
    assert "locks=['com.coolkit']" in cmp_out
    assert "mob=0, ign=" in cmp_out
    assert "[Historical Config & Build Transitions]" in cmp_out
    assert f"R#{r1_id} -> R#{r2_id}:" in cmp_out
    assert "CP3A.261005.005 -> CP4A.261205.008.B3" in cmp_out
    assert "com.example.new" in cmp_out

    assert agent_service._is_historical_causality_question(
        "Tell me from historical reports what reduced the high battery drain over nights?"
    )
    assert not agent_service._is_historical_causality_question("What is my current battery level?")

    # Ensure free-text historical question without tool calls triggers retry -> compare_with_previous_reports
    replies = [
        json.dumps({"action": "reply_user", "thought": "answer from memory", "message_markdown": "Memory guess.", "memory_updates": []}),
        json.dumps({"action": "tool_call", "thought": "fetch history", "tool": "compare_with_previous_reports", "args": {"count": 12, "scope": "night"}}),
        json.dumps({"action": "reply_user", "thought": "grounded answer", "message_markdown": "Verified historical answer.\n\n**Next Step:** Done.", "memory_updates": []}),
    ]
    call_idx = {"n": 0}
    seen_prompts = []

    def fake_llm(**kwargs):
        i = min(call_idx["n"], len(replies) - 1)
        call_idx["n"] += 1
        seen_prompts.append(str(kwargs.get("messages") or ""))
        return replies[i]

    monkeypatch.setattr(llm_manager, "call_llm_tracked", fake_llm)
    # Test from scope='all' while asking an overnight/historical question -> must force scope='night'
    events = _parse_sse(
        list(
            agent_service.start_or_continue_device_advisor_stream(
                device_key="Google Blazer",
                report_id=r3_id,
                scope="all",
                message="Tell me from historical reports what reduced my overnight battery drain?",
            )
        )
    )
    assert call_idx["n"] == 3
    assert "scope='night'" in seen_prompts[1]
    assert "[Historical Config & Build Transitions]" in seen_prompts[1]
    tool_events = [e for e in events if e.get("type") == "tool_result" and e.get("tool") == "compare_with_previous_reports"]
    assert len(tool_events) == 1
    assert any(
        e.get("type") == "assistant_message"
        and "Verified historical answer" in str((e.get("message") or {}).get("content") or "")
        for e in events
    )


def test_audit_device_curiosity_guardrail_asks_user_only_without_note(monkeypatch):
    import forensic_engine

    monkeypatch.setattr(
        forensic_engine,
        "compute_observer_hints",
        lambda *a, **kw: {
            "status": "attention",
            "needs_user_context": not kw.get("has_user_note", False),
            "summary_line": "1 signal",
            "hints": [
                {
                    "id": "overnight_swing",
                    "severity": "positive",
                    "title": "Overnight drain dropped -62% (1.95 -> 0.74%/hr)",
                    "detail": "Also shifted: multicast lock 100% -> 0%.",
                }
            ],
        },
    )

    rid1 = _seed_report()
    rid2 = db.save_report(
        file_hash="hash_audit_curiosity_2",
        filename="Day91.zip",
        custom_name="Day 91",
        description="",
        timestamp_str="2026-12-30 10:18",
        device_info="Google Blazer | Build: TEST1 | Capacity: 4805 mAh",
        summary_text="Estimated power use (mAh):\n  CPU: 100 mAh",
        chart_df=pd.DataFrame([{"Component": "CPU", "mAh": 100.0}]),
        history_df=pd.DataFrame([{"Time": pd.Timestamp("2026-12-30 01:00:00"), "Level": 85, "Screen": "off"}]),
        initial_analysis="Pending",
        reasoning_trace="Initial",
        device_key="Google Blazer",
    )

    # 1. Without user note: model calls compare_with_previous_reports, tries reply_user, guardrail forces ask_user
    seen = []
    replies = [
        json.dumps({"action": "tool_call", "thought": "Compare", "tool": "compare_with_previous_reports", "args": {"count": 4}}),
        json.dumps({"action": "reply_user", "thought": "Skip straight to brief", "message_markdown": "Premature brief."}),
        json.dumps({
            "action": "ask_user",
            "thought": "Ask what changed",
            "findings_so_far": "Overnight drain dropped 62% from 1.95 to 0.74%/hr.",
            "questions": [
                {
                    "id": "q1",
                    "topic": "Bedtime change",
                    "question": "What changed before bed?",
                    "why_asking": "Explains the 62% drop",
                    "options": ["Force-stopped apps", "Turned off Wireless ADB"],
                    "allow_free_text": True,
                }
            ],
        }),
    ]
    idx = {"n": 0}

    def _fake_llm_no_note(messages, **kwargs):
        seen.append("\n".join(str(m.get("content") or "") for m in messages))
        i = idx["n"]
        idx["n"] += 1
        return replies[i] if i < len(replies) else replies[-1]

    monkeypatch.setattr(llm_manager, "call_llm_tracked", _fake_llm_no_note)
    events_q = _parse_sse(
        list(
            agent_service.start_or_continue_device_advisor_stream(
                device_key="Google Blazer",
                report_id=rid2,
                scope="all",
                action_preset="audit_device",
            )
        )
    )
    assert any(e.get("type") == "questions" for e in events_q)
    assert any("An unexplained >30% overnight swing" in p for p in seen)

    # 2. With user note supplied up front: guardrail does NOT fire, reply_user succeeds immediately
    db.archive_device_agent_sessions("Google Blazer")
    replies2 = [
        json.dumps({"action": "tool_call", "thought": "Compare", "tool": "compare_with_previous_reports", "args": {"count": 4}}),
        json.dumps({"action": "reply_user", "thought": "User gave context", "message_markdown": "Verified brief with your note.\n\n**Next Step:** Save Dossier."}),
    ]
    idx2 = {"n": 0}

    def _fake_llm_with_note(messages, **kwargs):
        i = idx2["n"]
        idx2["n"] += 1
        return replies2[i] if i < len(replies2) else replies2[-1]

    monkeypatch.setattr(llm_manager, "call_llm_tracked", _fake_llm_with_note)
    events_note = _parse_sse(
        list(
            agent_service.start_or_continue_device_advisor_stream(
                device_key="Google Blazer",
                report_id=rid2,
                scope="all",
                action_preset="audit_device",
                message="I force-stopped eWeLink and SmartLife before bed.",
            )
        )
    )
    assert not any(e.get("type") == "questions" for e in events_note)
    assert any(
        e.get("type") == "assistant_message"
        and "Verified brief with your note" in str((e.get("message") or {}).get("content") or "")
        for e in events_note
    )


def test_query_timeline_window_summarizes_packages_and_disambiguates_tiktok_worker():
    import agent_tools

    rid = db.save_report(
        file_hash="hash_tl_tiktok_worker",
        filename="Day92.zip",
        custom_name="Day 92",
        description="",
        timestamp_str="2027-01-01 15:38",
        device_info="Google Blazer | Build: TEST1 | Capacity: 4805 mAh",
        summary_text=(
            "Estimated power use (mAh):\n"
            "  com.google.android.googlequicksearchbox (u0a238): 12.0 mAh\n"
            "  com.garmin.android.apps.connectmobile (u0a350): 5.0 mAh\n"
        ),
        chart_df=pd.DataFrame([{"Component": "CPU", "mAh": 100.0}]),
        history_df=pd.DataFrame([
            {"Time": pd.Timestamp("2027-01-01 02:10:00"), "Level": 58, "Screen": "off"},
            {"Time": pd.Timestamp("2027-01-01 09:00:00"), "Level": 50, "Screen": "off"},
        ]),
        initial_analysis="",
        reasoning_trace="",
        device_key="Google Blazer",
        timeline_events=[
            {"time_str": "2027-01-01 02:12:00.000", "level": 58, "tokens": ['+job=u0a238:"#TikTokWorker#"']},
            {"time_str": "2027-01-01 02:14:00.000", "level": 58, "tokens": ["wakeupap=u0a238"]},
            {"time_str": "2027-01-01 02:36:00.000", "level": 57, "tokens": ['+job=u0a350:"#Uploader#"']},
        ],
    )
    out = agent_tools.execute_tool("query_timeline_window", {"scope": "night", "limit": 10}, db.get_report_by_id(rid))
    assert "[Top Active Packages in Window (3 matched events)]" in out
    assert "com.google.android.googlequicksearchbox" in out
    assert "NOT the TikTok social media app" in out










