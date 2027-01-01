import pytest

import db
import agent_brain


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_brain.db")
    monkeypatch.setenv("BATTERY_ORACLE_DB_PATH", test_db)
    monkeypatch.setattr(db, "DB_PATH", test_db)
    db.init_db()
    yield test_db


def test_normalize_device_key():
    assert agent_brain.normalize_device_key("Google Blazer | Build: CP3A | Capacity: 4822 mAh") == "Google Blazer"
    assert agent_brain.normalize_device_key("") == "Android Device"


def test_upsert_deduplication_and_tier1_token_budget():
    dev = "Google Blazer"
    m1 = agent_brain.upsert_memory(
        device_key=dev,
        category="executed_adb",
        entity_key="setting:global:mobile_data_always_on",
        summary="User disabled mobile_data_always_on via ADB",
        evidence={"expected_value": "0"},
        report_id=10,
    )
    assert m1["occurrence_count"] == 1

    # Upsert same key increments occurrence_count instead of duplicating
    m2 = agent_brain.upsert_memory(
        device_key=dev,
        category="executed_adb",
        entity_key="setting:global:mobile_data_always_on",
        summary="User disabled mobile_data_always_on via ADB (confirmed)",
        evidence={"expected_value": "0"},
        report_id=11,
    )
    assert m2["id"] == m1["id"]
    assert m2["occurrence_count"] == 2
    assert m2["evidence"]["report_ids"] == [10, 11]

    # Add many memories and verify Tier-1 card stays <= 450 tokens
    for i in range(30):
        agent_brain.upsert_memory(
            device_key=dev,
            category="environment_fact",
            entity_key=f"fact:item_{i}",
            summary=f"Long detailed diagnostic observation number {i} about background radio wakeups and standby drain",
            report_id=11,
        )

    card = agent_brain.get_core_device_card(dev)
    assert card["active_memory_count"] == 31
    assert card["token_estimate"] <= agent_brain.TIER1_MAX_TOKENS + 25


def test_detect_os_revert_and_fgs_bypass():
    dev = "Google Blazer"
    agent_brain.upsert_memory(
        device_key=dev,
        category="executed_adb",
        entity_key="setting:global:mobile_data_always_on",
        summary="Disabled mobile_data_always_on via ADB",
        evidence={"expected_value": "0"},
        report_id=70,
    )

    report = {
        "id": 75,
        "device_info": "Google Blazer | Build: CP3A",
        "config_snapshot": {
            "source": "bugreport",
            "settings": {"global": {"mobile_data_always_on": "1"}, "secure": {}, "system": {}},
            "appops": {
                "packages": {
                    "com.google.android.gms": {"RUN_IN_BACKGROUND": "ignore", "RUN_ANY_IN_BACKGROUND": "ignore"}
                }
            },
            "doze": {"whitelist_user_apps": []},
        },
        "structured_telemetry": {
            "apps": [
                {
                    "uid": "u0a167",
                    "package": "com.google.android.gms",
                    "friendly": "Google Play Services",
                    "total_mah": 96.9,
                    "fgs_mah": 95.2,
                    "screen_off_mah": 88.0,
                }
            ]
        },
    }

    drift = agent_brain.detect_config_drift_and_reverts(report)
    assert drift["has_bugreport_config"] is True
    assert len(drift["suspected_reverts"]) == 1
    assert drift["suspected_reverts"][0]["entity_key"] == "setting:global:mobile_data_always_on"
    assert drift["suspected_reverts"][0]["observed"] == "1"
    assert len(drift["fgs_bypasses"]) == 1
    assert drift["fgs_bypasses"][0]["package"] == "com.google.android.gms"


def test_search_brain_and_compaction():
    dev = "Google Blazer"
    agent_brain.upsert_memory(dev, "user_preference", "pkg:online.hatala.whereami", "Keep Whereami whitelisted", pinned=True, report_id=75)
    agent_brain.upsert_memory(dev, "environment_fact", "router:deco_m4r", "TP-Link Deco M4R fixed DTIM", report_id=10)
    agent_brain.upsert_memory(dev, "recurring_culprit", "pkg:com.google.android.gms", "GMS FGS mobile radio wakeups", report_id=75)

    hits = agent_brain.search_brain(dev, query="whereami")
    assert len(hits) >= 1
    assert hits[0]["entity_key"] == "pkg:online.hatala.whereami"

    # Compaction archives unpinned entries unseen for > 30 reports (report 75 - 10 = 65 > 30)
    res = agent_brain.compact_brain(dev, latest_report_id=75)
    assert res["archived_count"] >= 1
    active = db.list_agent_memory(dev, status="active")
    assert any(m["entity_key"] == "pkg:online.hatala.whereami" for m in active)
    assert all(m["entity_key"] != "router:deco_m4r" for m in active)


def test_brain_monitoring_rule_protection_and_stale_decay():
    dev = "Google Blazer"
    # Standing monitoring_rule from LLM is auto-pinned and protected from routine summary overwrites
    m_rule = agent_brain.upsert_memory(
        dev,
        "monitoring_rule",
        "pkg:online.hatala.whereami",
        "Always include dedicated historical Whereami analysis section.",
        report_id=79,
        from_llm=True,
    )
    assert m_rule["pinned"] == 1

    # Routine LLM update with same category/entity_key must NOT clobber pinned summary
    m_rule2 = agent_brain.upsert_memory(
        dev,
        "monitoring_rule",
        "pkg:online.hatala.whereami",
        "Routine 0.85 mAh observation",
        report_id=80,
        from_llm=True,
    )
    assert m_rule2["summary"] == "Always include dedicated historical Whereami analysis section."
    assert m_rule2["occurrence_count"] == 2

    # Analytical hypothesis from LLM cannot auto-pin
    m_hyp = agent_brain.upsert_memory(
        dev,
        "ineffective_mitigation",
        "pkg:com.google.android.googlequicksearchbox:appops_retry_loop",
        "Retry loop theory",
        pinned=True,
        report_id=70,
        from_llm=True,
    )
    assert m_hyp["pinned"] == 0

    # Stale unpinned analytical item unseen for >5 reports (80 - 70 = 10 > 5) is resolved
    resolved_cnt = agent_brain.decay_stale_memories(dev, latest_report_id=80)
    assert resolved_cnt == 1
    refreshed = db.get_agent_memory_by_id(m_hyp["id"])
    assert refreshed["status"] == "resolved"


def test_brain_environment_fact_near_duplicate_deduplication():
    dev = "Google Blazer"
    m1 = agent_brain.upsert_memory(
        dev,
        "environment_fact",
        "environment:airplane_mode_experiment",
        "User enabled Airplane Mode during R#80 night as a one-time isolation experiment.",
        report_id=80,
        pinned=False,
        from_llm=True,
    )
    m2 = agent_brain.upsert_memory(
        dev,
        "environment_fact",
        "environment:report_80_airplane_mode_test",
        "User turned on Airplane Mode for R#80 night window as a controlled test experiment.",
        report_id=80,
        pinned=False,
        from_llm=True,
    )
    assert m2["id"] == m1["id"]
    active = db.list_agent_memory(dev, category="environment_fact", status="active")
    assert len(active) == 1


def test_brain_demotes_telemetry_user_preference_and_consolidates_multicast():
    dev = "Google Blazer"
    m_stat = agent_brain.upsert_memory(
        dev,
        "user_preference",
        "wifi:multicast_environment",
        "Full Wi-Fi introduces heavy dhdpcie_host_wake interruptions (~1500/hr), elevating standby drain to ~2.0%/hr.",
        report_id=88,
        pinned=True,
        from_llm=True,
    )
    assert m_stat["category"] == "environment_fact"
    assert m_stat["pinned"] == 0

    m_dup = agent_brain.upsert_memory(
        dev,
        "environment_fact",
        "wifi:dhdpcie_host_wake:r92",
        "Bugreport #92 recorded 32,150 dhdpcie_host_wake interrupts with multicast broadcast packets on Deco Wi-Fi.",
        report_id=92,
        pinned=False,
        from_llm=True,
    )
    assert m_dup["id"] == m_stat["id"]

    # Also verify non-Broadcom kernel wake sources consolidate generically
    dev_qcom = "Qualcomm Test Device"
    m_qcom = agent_brain.upsert_memory(
        dev_qcom,
        "environment_fact",
        "wifi:qrtr_ws:r93",
        "Report #93 showed 12,400 qrtr_ws wakeups with broadcast noise on router Wi-Fi.",
        report_id=93,
        pinned=False,
        from_llm=True,
    )
    m_qcom_dup = agent_brain.upsert_memory(
        dev_qcom,
        "environment_fact",
        "wifi:qrtr_ws:r94",
        "Report #94 still showed qrtr_ws wakeups from multicast traffic on router Wi-Fi.",
        report_id=94,
        pinned=False,
        from_llm=True,
    )
    assert m_qcom_dup["id"] == m_qcom["id"]


def test_upsert_memory_skips_dossier_saved_meta_entries():
    res = agent_brain.upsert_memory(
        "Google Blazer",
        "user_preference",
        "setting:global:dossier_saved_r105",
        "Saved Optimization Dossier for Day 92.",
        report_id=105,
        from_llm=True,
    )
    assert res is None
    res2 = agent_brain.upsert_memory(
        "Google Blazer",
        "user_preference",
        "setting:global:report_saved_r105",
        "Saved report for Day 92.",
        report_id=105,
        from_llm=True,
    )
    assert res2 is None




