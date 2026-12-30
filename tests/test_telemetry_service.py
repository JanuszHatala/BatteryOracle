import io
import zipfile
import pytest
import pandas as pd
from datetime import datetime, timedelta

import telemetry_service
import schemas
import db
import parser


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    """Isolate tests in this module from the production data/battery_oracle.db."""
    test_db = str(tmp_path / "test_telemetry.db")
    monkeypatch.setenv("BATTERY_ORACLE_DB_PATH", test_db)
    monkeypatch.setattr(db, "DB_PATH", test_db)
    db.init_db()
    return test_db


def create_synthetic_bugreport_zip(filename="bugreport-test-2026-09-04-06-47-00.zip"):
    content = """========================================================
== dumpstate: 2026-09-04 06:47:00
========================================================
Build: TQ3A.230901.001
Build fingerprint: 'Google/pixel6/cheetah:13/TQ3A.230901.001/10750761:user/release-keys'

------ DUMP OF SERVICE batterystats ------
Battery History:
    0 (10) 100 status=discharging
    +1m (10) 099
    Capacity: 5000

Estimated power use (mAh):
  Capacity: 5000, Computed drain: 120, actual drain: 100-150
  Screen: 50.0
  Uid 1000: 25.0
  Uid 10001: 15.0

All partial wake locks:
  Wake lock 1000:*alarm*: 10s (5 times) realtime
------ 1.000s was the duration of 'DUMP OF SERVICE batterystats' ------
"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bugreport-test.txt", content)
    return buf.getvalue()


def test_process_bugreport_upload_success():
    zip_bytes = create_synthetic_bugreport_zip()
    res = telemetry_service.process_bugreport_upload(
        filename="202609040647_bugreport.zip",
        file_bytes=zip_bytes,
        timezone="UTC",
        auto_diagnose=False
    )
    assert res["filename"] == "202609040647_bugreport.zip"
    assert "file_hash" in res
    assert "summary_text" in res
    assert isinstance(res["chart_df"], pd.DataFrame)
    assert isinstance(res["history_df"], pd.DataFrame)


def test_process_bugreport_upload_invalid_zip():
    bad_bytes = b"not a valid zip file"
    with pytest.raises(ValueError, match="Invalid bugreport archive"):
        telemetry_service.process_bugreport_upload(
            filename="invalid.zip",
            file_bytes=bad_bytes,
            timezone="UTC",
            auto_diagnose=False
        )


def test_get_effective_telemetry_bounds_and_clamping():
    now = datetime(2026, 9, 4, 0, 0, 0)
    times = [now + timedelta(hours=i) for i in range(10)]
    df_history = pd.DataFrame({
        "Time": times,
        "Level": [100 - i * 2 for i in range(10)],
        "Screen": ["off"] * 10
    })
    report = {
        "id": 1,
        "history_data": df_history,
        "custom_night_start": None,
        "custom_night_end": None
    }

    # Full scope
    s_dt, e_dt, sl_df = telemetry_service.get_effective_telemetry_bounds(report, scope="full")
    assert s_dt == times[0]
    assert e_dt == times[-1]
    assert len(sl_df) == 10

    # Inverted custom scope (end before start) should clamp or fallback safely
    inv_start = (now + timedelta(hours=5)).isoformat()
    inv_end = (now + timedelta(hours=2)).isoformat()
    s_dt, e_dt, sl_df = telemetry_service.get_effective_telemetry_bounds(
        report, scope="custom", custom_start_str=inv_start, custom_end_str=inv_end
    )
    assert s_dt < e_dt
    assert not sl_df.empty


def test_build_telemetry_payload_and_kpis():
    now = datetime(2026, 9, 4, 0, 0, 0)
    times = [now + timedelta(hours=i) for i in range(5)]
    df_history = pd.DataFrame({
        "Time": times,
        "Level": [100, 98, 96, 94, 92],
        "Screen": ["off"] * 5
    })
    df_chart = pd.DataFrame({
        "Component": ["Screen", "Android System"],
        "mAh": [50.0, 25.0]
    })
    report = {
        "id": 1,
        "history_data": df_history,
        "chart_data": df_chart,
        "summary_text": "Estimated power use..."
    }
    payload = telemetry_service.build_telemetry_payload(report, scope="full")
    assert "kpis" in payload
    assert payload["kpis"]["drop_pct"] == 8
    assert payload["kpis"]["start_level"] == 100
    assert payload["kpis"]["end_level"] == 92
    assert "timeline" in payload
    assert "components" in payload
    assert len(payload["timeline"]) == 5


def test_build_telemetry_payload_includes_forensics_and_reset_warning():
    now = datetime(2026, 12, 2, 22, 0, 0)
    times = [now + timedelta(hours=i) for i in range(10)]
    df_history = pd.DataFrame({
        "Time": times,
        "Level": [80 - i * 3 for i in range(10)],
        "Screen": ["off"] * 10,
    })
    report = {
        "id": 99,
        "history_data": df_history,
        "chart_data": pd.DataFrame({"Component": ["Wi-Fi"], "mAh": [2.0]}),
        "summary_text": "",
        "structured_telemetry": {
            "capacity_mah": 4822.0,
            "stats_cycle": {
                "start_clock_time": "2026-12-03 10:41:43",
                "time_on_battery_str": "3m 37s",
                "discharge_mah": 10.0,
            },
            "wakeup_attribution": {
                "Wifi": {"total": 100, "unattributed": 99, "attributed": 1, "top_uids": {}}
            },
            "timeline_rollups": {
                "bucket_minutes": 15,
                "buckets": [
                    {
                        "bucket_start": "2026-12-02 22:00",
                        "cpu_awake_ms": 1_800_000,
                        "cpu_awake_screen_off_ms": 1_800_000,
                        "screen_on_ms": 0,
                        "wifi_wake_count": 500,
                        "suspend_abort_count": 120,
                        "cell_high_tx_count": 40,
                        "charge_start_mah": 3847,
                        "charge_end_mah": 2512,
                        "wake_reasons": {"1238 dhdpcie_host_wake": 500},
                        "app_events": {},
                    }
                ],
                "wakeupap_bursts": [],
            },
        },
    }
    payload = telemetry_service.build_telemetry_payload(report, scope="full")
    assert payload["data_integrity_warning"]
    assert payload["window_forensics"]["wifi_wakeups_total"] == 500
    assert payload["window_forensics"]["wifi_unattributed_pct"] == 99.0
    assert payload["kpis"]["coulomb_drop_mah"] == 1335.0


def test_build_markdown_outputs():
    report = {
        "id": 1,
        "custom_name": "Test Session",
        "timestamp_str": "2026-09-04 06:47",
        "filename": "test.zip",
        "device_info": "Google Pixel 6",
        "description": "Night standby test",
        "summary_text": "Estimated Power Use:\nScreen: 50 mAh",
        "chart_data": pd.DataFrame({"Component": ["Screen"], "mAh": [50.0]})
    }
    kpis = {
        "start_time": "2026-09-04 00:00",
        "end_time": "2026-09-04 06:00",
        "start_level": 100,
        "end_level": 94,
        "drop_pct": 6,
        "duration_hrs": 6.0,
        "rate_per_hr": 1.0,
        "status": "Optimal"
    }
    md = telemetry_service.build_single_report_markdown(
        report=report,
        filter_mode="night",
        kpis=kpis,
        diagnosis_text="No regressions detected."
    )
    assert "# 🔋 Battery Oracle Diagnostic Report: Test Session" in md
    assert "| **Discharge Velocity** | **1.00% / hour** |" in md

    cmp_md = telemetry_service.build_comparative_markdown(
        reports=[report],
        filter_mode="night",
        analysis_text="Comparative analysis synthesis text."
    )
    assert "# 🔀 Battery Oracle: Multi-Report Comparative Analysis" in cmp_md


def test_run_single_diagnosis_injects_brain_card(monkeypatch):
    """Verify One-Shot diagnosis prepends Tier-1 Core Device Card when available."""
    captured = {}

    def _fake_llm(messages, report_id=None, action_type=None):
        captured["prompt"] = messages[0]["content"]
        return "Mock One-Shot Diagnosis"

    import agent_brain
    monkeypatch.setattr(
        agent_brain,
        "get_core_device_card",
        lambda dk: {"device_key": dk, "card_markdown": "=== TIER-1 CORE DEVICE CARD ===\n- [monitoring_rule] pkg:online.hatala.whereami: Always track."},
    )
    monkeypatch.setattr(telemetry_service.llm_manager, "call_llm_tracked", _fake_llm)
    monkeypatch.setattr(telemetry_service.db, "get_latest_device_profile", lambda: None)
    monkeypatch.setattr(telemetry_service.db, "get_active_wifi_routers", lambda: [])

    report = {
        "id": 80,
        "custom_name": "R80",
        "filename": "nonexistent.zip",
        "timestamp_str": "2026-12-04 07:47",
        "device_info": "Google Blazer",
        "summary_text": "Estimated Power Use:\nScreen: 10 mAh",
        "history_data": pd.DataFrame({
            "timestamp": pd.to_datetime(["2026-12-03 22:00:00", "2026-12-04 07:34:00"]),
            "level": [100, 94],
            "screen": [False, False],
        }),
    }
    analysis, _ = telemetry_service.run_single_diagnosis(report, scope="night")
    assert analysis == "Mock One-Shot Diagnosis"
    assert "=== TIER-1 CORE DEVICE CARD ===" in captured["prompt"]
    assert "pkg:online.hatala.whereami" in captured["prompt"]
    single_prompt = telemetry_service.llm_manager.DEFAULT_PROMPTS["single_diagnosis"]
    assert "Pinned Monitoring Rules Compliance" in single_prompt
    assert "NEVER recommend `cmd package suspend`" in single_prompt


def test_format_forensics_includes_multicast_force_stop_guidance():
    st = {
        "wifi_multicast_forensics": {
            "locks_held": [
                {"package": "com.example.iot", "friendly": "Example IoT", "tag": "localWifi"}
            ],
            "wlan_wake_reasons": {
                "total_rx_data_wake": 1000,
                "rx_unicast": 50,
                "rx_multicast": 150,
                "rx_broadcast": 800,
                "broadcast_multicast_pct": 95.0,
            },
        }
    }
    rollup = {
        "cpu_awake_minutes": 100.0,
        "cpu_awake_pct": 40.0,
        "screen_off_cpu_awake_pct": 38.0,
        "screen_on_minutes": 5.0,
        "wifi_wakeups_total": 500,
        "wifi_wakeups_per_hr": 100.0,
        "suspend_aborts_total": 50,
        "cell_high_tx_count": 10,
        "wifi_multicast_pct": 100.0,
        "wifi_multicast_minutes": 250.0,
    }
    txt = telemetry_service._format_forensics_for_llm(st, rollup, {})
    assert "Example IoT (com.example.iot, tag=localWifi)" in txt
    assert "95.0% broadcast/multicast" in txt
    assert "adb shell am force-stop <package>" in txt


def test_custom_scope_returns_full_timeline_with_clamped_kpis():
    now = datetime(2026, 9, 4, 0, 0, 0)
    times = [now + timedelta(hours=i) for i in range(10)]
    df_history = pd.DataFrame({
        "Time": times,
        "Level": [100 - i * 2 for i in range(10)],
        "Screen": ["off"] * 10,
    })
    report = {
        "id": 1,
        "custom_name": "Custom Curve Test",
        "timestamp_str": "2026-09-04 10:00",
        "filename": "test.zip",
        "device_info": "Test Device",
        "summary_text": "Estimated Power Use:\nScreen: 50 mAh",
        "history_data": df_history,
        "custom_night_start": None,
        "custom_night_end": None,
    }
    payload = telemetry_service.build_telemetry_payload(
        report,
        scope="custom",
        custom_start=(now + timedelta(hours=2)).isoformat(),
        custom_end=(now + timedelta(hours=6)).isoformat(),
    )
    # Full 10-point curve is preserved for charting while KPIs clamp to 2h..6h
    assert len(payload["timeline"]) == 10
    assert payload["kpis"]["duration_hrs"] == 4.0
    assert payload["kpis"]["drop_pct"] == 8


def test_night_scope_returns_full_timeline_with_clamped_kpis_and_omits_trivial_reset_components():
    now = datetime(2026, 12, 5, 10, 0, 0)
    times = [now + timedelta(hours=i) for i in range(24)]
    df_history = pd.DataFrame({
        "Time": times,
        "Level": [80 - (i % 10) for i in range(24)],
        "Screen": ["off"] * 24,
    })
    df_chart = pd.DataFrame({"Component": ["1036", "1041"], "mAh": [0.16, 0.04]})
    report = {
        "id": 82,
        "custom_name": "Night Full Curve Test",
        "timestamp_str": "2026-12-06 10:00",
        "filename": "test.zip",
        "device_info": "Google Blazer",
        "summary_text": "Estimated power use (mAh):",
        "history_data": df_history,
        "chart_data": df_chart,
        "custom_night_start": "2026-12-05 22:00:00",
        "custom_night_end": "2026-12-06 06:00:00",
        "structured_telemetry": {
            "capacity_mah": 4822.0,
            "computed_drain_mah": 2.5,
            "stats_cycle": {
                "start_clock_time": "2026-12-06 09:50:00",
                "time_on_battery_ms": 9529,
                "time_on_battery_str": "9s 529ms",
                "screen_off_time_ms": 0,
            },
            "timeline_rollups": {
                "bucket_minutes": 15,
                "buckets": [
                    {
                        "bucket_start": "2026-12-05 23:00",
                        "cpu_awake_ms": 60000,
                        "cpu_awake_screen_off_ms": 60000,
                        "screen_on_ms": 0,
                        "cellular_off_ms": 900000,
                        "wifi_multicast_ms": 0,
                        "wifi_on_ms": 0,
                        "wifi_connected_ms": 0,
                        "wifi_wake_count": 0,
                        "suspend_abort_count": 0,
                        "cell_high_tx_count": 0,
                    }
                ],
            },
        },
    }
    payload = telemetry_service.build_telemetry_payload(report, scope="night")
    # Night scope preserves full 24h timeline while KPIs stay clamped to 22:00..06:00 (8h)
    assert len(payload["timeline"]) == 24
    assert payload["kpis"]["duration_hrs"] == 8.0
    assert payload["components"] == []
    assert payload["window_forensics"]["stats_reset_detected"] is True

    # Forensics formatter must state both radios were OFF together, never that Wi-Fi stayed connected
    forensics_text = telemetry_service._format_forensics_for_llm(
        report["structured_telemetry"],
        {
            "cellular_off_pct": 100.0,
            "cellular_off_minutes": 15.0,
            "wifi_on_pct": 0.0,
            "wifi_off_pct": 100.0,
            "wifi_connected_pct": 0.0,
            "wifi_multicast_pct": 0.0,
            "wifi_multicast_minutes": 0.0,
            "cell_off_and_wifi_on_pct": 0.0,
            "both_radios_off_pct": 100.0,
            "both_radios_off_minutes": 15.0,
        },
        {"stats_reset_detected": True},
    )
    assert "BOTH Cellular AND Wi-Fi were powered OFF together" in forensics_text
    assert "Wi-Fi REMAINED ON & CONNECTED" not in forensics_text

    # When in-window app_activity exists on a post-reset report, components fall back to events
    report["structured_telemetry"]["timeline_rollups"]["buckets"][0]["app_events"] = {
        "u0a167": {"wakeupap": 5, "wakelock": 40, "job": 3, "sync": 2, "gps": 0}
    }
    payload_ev = telemetry_service.build_telemetry_payload(report, scope="night")
    assert payload_ev["window_forensics"]["components_metric"] == "events"
    assert len(payload_ev["components"]) == 1
    assert payload_ev["components"][0]["mah"] == 50.0


def test_config_safety_alerts_and_full_router_dtim_in_digest():
    import db
    cfg = {
        "source": "bugreport",
        "settings": {"global": {"mobile_data_always_on": "0"}, "secure": {}},
        "doze": {"deep_enabled": True, "whitelist_user_apps": ["online.hatala.whereami"]},
        "appops": {
            "run_in_background_ignore": ["com.google.android.gms", "com.garmin.android.apps.connectmobile"],
            "run_any_in_background_ignore": ["com.google.android.gms", "com.android.vending"],
            "wake_lock_ignore": [],
        },
    }
    alerts = telemetry_service._build_config_safety_alerts(
        cfg,
        protected_packages=["online.hatala.whereami", "com.garmin.connectiq"],
    )
    joined = "\n".join(alerts)
    assert "CONFIG SAFETY ALERT (GMS Restricted): com.google.android.gms" in joined
    assert "CONFIG MISMATCH (Protected App Restricted): com.garmin.android.apps.connectmobile" in joined
    assert "com.android.vending" not in joined

    long_dtim = "Not user-configurable in stock firmware (locked at DTIM 1-2)."
    db.save_wifi_router(
        "Deco",
        "TP-Link",
        "M4R",
        {
            "wifi_standard": "Wi-Fi 5 (802.11ac Wave 2)",
            "dtim_support": long_dtim,
            "fast_roaming": "disabled",
            "twt_support": "unsupported",
            "custom_properties": [
                {"key": "UPnP", "value": "Disabled"},
                {"key": "", "value": ""},
            ],
        },
        location_tag="Home",
        notes="Line 1: UPnP disabled.\nLine 2: Tuya plugs on :6667.",
    )
    now = datetime(2026, 9, 4, 0, 0, 0)
    df_history = pd.DataFrame({
        "Time": [now, now + timedelta(minutes=30), now + timedelta(hours=4)],
        "Level": [90, 88, 84],
        "Screen": ["on", "off", "off"],
    })
    rep = {
        "id": 99,
        "custom_name": "Router Digest Test",
        "timestamp_str": "2026-09-04 08:00",
        "filename": "test_router.zip",
        "device_info": "Google Blazer | Build: TEST | Capacity: 4822 mAh",
        "summary_text": "",
        "history_data": df_history,
        "config_snapshot": cfg,
    }
    digest, _ = telemetry_service.build_executive_digest_for_agent(rep, scope="custom", custom_start="00:00", custom_end="04:00")
    assert long_dtim in digest
    assert "CONFIG SAFETY ALERT (GMS Restricted)" in digest
    assert "Custom=[UPnP=Disabled]" in digest
    assert "Notes=Line 1: UPnP disabled. | Line 2: Tuya plugs on :6667." in digest
    assert "% battery drop)" in digest
    assert "FastRoaming=disabled (ALREADY OFF - do not recommend disabling)" in digest

    # Minimal router without wifi_standard/twt_support must not fabricate Wi-Fi 6
    minimal_ctx = parser.format_router_context_for_llm([
        {"router_name": "Plain", "brand": "Test", "model": "R1", "specs": {"fast_roaming": "disabled"}}
    ])
    assert "Wi-Fi 6" not in minimal_ctx
    assert "Unspecified" in minimal_ctx


def test_format_forensics_labels_since_boot_emits_dhd_delta_and_guards_gms_multicast():
    rollup_summary = {
        "has_rollups": True,
        "coverage_pct": 100.0,
        "cpu_awake_minutes": 100.0,
        "cpu_awake_pct": 25.0,
        "cpu_awake_screen_off_pct": 24.0,
        "screen_on_minutes": 2.0,
        "wifi_wakeups": 500,
        "wifi_wakeups_per_hr": 62.5,
        "suspend_aborts": 10,
        "cell_high_tx_count": 5,
        "cellular_off_pct": 0.0,
        "cellular_off_minutes": 0.0,
        "wifi_on_pct": 100.0,
        "wifi_connected_pct": 100.0,
        "wifi_off_pct": 0.0,
        "wifi_multicast_pct": 35.0,
        "wifi_multicast_minutes": 120.0,
    }
    structured = {
        "wifi_multicast_forensics": {
            "locks_held": [
                {"package": "com.google.android.gms", "friendly": "Google Play Services", "tag": "MdnsServiceBrowserImpl"}
            ],
            "wlan_wake_reasons": {
                "total_rx_data_wake": 400000,
                "rx_unicast": 160000,
                "rx_multicast": 10000,
                "rx_broadcast": 230000,
                "broadcast_multicast_pct": 60.0,
            },
            "dhd_rx_wake_delta": {
                "delta_total": 1000,
                "delta_unicast": 995,
                "delta_broadcast": 4,
                "delta_multicast": 1,
                "delta_unicast_pct": 99.5,
                "top_wake_packets": [
                    {
                        "proto": "TCP",
                        "src_ip": "192.168.1.50",
                        "dst_port": 41295,
                        "count": 300,
                        "service_hint": "persistent LAN TCP keepalive (e.g. Wireless ADB / local dev daemon)",
                    }
                ],
            },
        }
    }
    txt = telemetry_service._format_forensics_for_llm(structured, rollup_summary, {})
    assert "(since-boot cumulative, dumpsys wifi)" in txt
    assert "Recent WLAN RX Wake Delta (kernel driver log): +1,000 wakes (+995 unicast [99.5%]" in txt
    assert txt.index("Recent WLAN RX Wake Delta") < txt.index("(since-boot cumulative, dumpsys wifi)")
    assert "PRIMARY RECENT WAKE DRIVER IS UNICAST" in txt
    assert "TCP src 192.168.1.50 -> device :41295 (300x [persistent LAN TCP keepalive" in txt
    assert "NEVER recommend force-stopping com.google.android.gms in Settings UI" in txt


def test_digest_and_single_diagnosis_include_opportunity_ledger_and_companion_snapshot(monkeypatch):
    import llm_manager
    captured = {}

    def fake_llm(messages, **kwargs):
        captured["single_prompt"] = messages[0]["content"]
        return "Mock One-Shot"

    monkeypatch.setattr(llm_manager, "call_llm_tracked", fake_llm)
    monkeypatch.setattr(telemetry_service.db, "get_latest_device_profile", lambda: None)
    monkeypatch.setattr(telemetry_service.db, "get_active_wifi_routers", lambda: [])

    report = {
        "id": 97,
        "custom_name": "R97",
        "filename": "nonexistent.zip",
        "timestamp_str": "2026-12-13 10:28",
        "device_info": "Google Blazer | Build: TEST | Capacity: 4825 mAh",
        "summary_text": "Estimated Power Use:\nScreen: 10 mAh",
        "history_data": pd.DataFrame({
            "timestamp": pd.to_datetime(["2026-12-12 10:30:00", "2026-12-12 23:00:00", "2026-12-13 10:00:00"]),
            "level": [100, 64, 53],
            "screen": [False, False, False],
        }),
        "structured_telemetry": {
            "apps": [
                {"uid": "u0a439", "package": "com.estmob.android.sendanywhere", "friendly": "Send Anywhere", "total_mah": 5.26, "fg_mah": 0.0, "bg_mah": 0.68, "fgs_mah": 0.0, "cached_mah": 4.58, "screen_off_mah": 4.89},
            ],
            "partial_wakelocks": [
                {"uid": "u0a439", "package": "com.estmob.android.sendanywhere", "friendly": "Send Anywhere", "tag": "TickJobService", "duration_str": "22m 19s", "count": 5},
            ],
        },
        "config_snapshot": {
            "source": "bugreport",
            "appops": {"run_in_background_ignore": [], "run_any_in_background_ignore": []},
        },
    }

    digest, _ = telemetry_service.build_executive_digest_for_agent(report, scope="all")
    assert "Companion Night Standby Snapshot:" in digest
    assert "DETERMINISTIC FORENSIC OPPORTUNITY LEDGER" in digest
    assert "com.estmob.android.sendanywhere" in digest

    telemetry_service.run_single_diagnosis(report, scope="all")
    assert "DETERMINISTIC FORENSIC OPPORTUNITY LEDGER" in captured["single_prompt"]
    assert "com.estmob.android.sendanywhere" in captured["single_prompt"]
    assert "adb shell am force-stop <package>" not in txt

    single_prompt = telemetry_service.llm_manager.DEFAULT_PROMPTS["single_diagnosis"]
    assert "Primary Unicast Driver Priority" in single_prompt
    assert "banking, payment, or 2FA/authenticator apps" in single_prompt
    assert "com.google.android.apps.scone" in single_prompt
    assert "screen_off` energy is `< 1 mAh`" in single_prompt


def test_process_bugreport_upload_auto_diagnose_injects_brain_card_and_blocks_protected(monkeypatch):
    import agent_brain
    import llm_manager

    agent_brain.upsert_memory(
        "Google Pixel6",
        "monitoring_rule",
        "pkg:online.hatala.whereami",
        "Keep online.hatala.whereami unrestricted.",
        pinned=True,
    )
    zip_bytes = create_synthetic_bugreport_zip()
    captured_prompts = []

    def fake_llm(messages, **kwargs):
        captured_prompts.append(messages[0]["content"])
        return "```bash\nadb shell cmd appops set online.hatala.whereami RUN_IN_BACKGROUND ignore\n```"

    monkeypatch.setattr(llm_manager, "call_llm_tracked", fake_llm)
    res = telemetry_service.process_bugreport_upload(
        "bugreport-test-2026-09-04-06-47-00.zip",
        zip_bytes,
        auto_diagnose=True,
    )
    assert captured_prompts
    assert "STRICT PROTECTED-APP & GMS SETTINGS RULE" in captured_prompts[0]
    assert "online.hatala.whereami" in captured_prompts[0]
    assert "BLOCKED (protected by active pinned monitoring rule)" in res["initial_analysis"]


def test_format_forensics_marks_quiet_window_scope_mismatch_for_dhd_delta():
    rollup_summary = {
        "has_rollups": True,
        "coverage_pct": 100.0,
        "cpu_awake_minutes": 58.0,
        "cpu_awake_pct": 15.3,
        "screen_off_cpu_awake_pct": 14.0,
        "screen_on_minutes": 8.1,
        "wifi_wakeups_total": 196,
        "wifi_wakeups_per_hr": 30.9,
        "suspend_aborts_total": 90,
        "cell_high_tx_count": 2,
        "cellular_off_pct": 0.0,
        "cellular_off_minutes": 0.0,
        "wifi_on_pct": 100.0,
        "wifi_connected_pct": 100.0,
        "wifi_off_pct": 0.0,
        "wifi_multicast_pct": 2.1,
        "wifi_multicast_minutes": 8.0,
    }
    structured = {
        "wifi_multicast_forensics": {
            "locks_held": [],
            "wlan_wake_reasons": {
                "total_rx_data_wake": 431538,
                "rx_unicast": 185394,
                "rx_multicast": 12979,
                "rx_broadcast": 233165,
                "broadcast_multicast_pct": 57.0,
            },
            "dhd_rx_wake_delta": {
                "delta_total": 6105,
                "delta_unicast": 6100,
                "delta_broadcast": 5,
                "delta_multicast": 0,
                "delta_unicast_pct": 99.9,
                "top_wake_packets": [
                    {
                        "proto": "TCP",
                        "src_ip": "192.168.2.98",
                        "dst_port": 38563,
                        "count": 23,
                        "service_hint": "persistent LAN TCP keepalive (e.g. Wireless ADB / local dev daemon)",
                    }
                ],
            },
        }
    }
    txt = telemetry_service._format_forensics_for_llm(structured, rollup_summary, {})
    assert "SCOPE MISMATCH / QUIET WINDOW" in txt
    assert "PRIMARY RECENT WAKE DRIVER IS UNICAST" not in txt
    assert "TCP src 192.168.2.98 -> device :38563" in txt

    single_prompt = telemetry_service.llm_manager.DEFAULT_PROMPTS["single_diagnosis"]
    assert "SCOPE MISMATCH / QUIET WINDOW" in single_prompt
    assert "netstat" in single_prompt
    assert "dumpsys batterystats --reset" in single_prompt
    assert "NEVER recommend force-stopping Google Play Services" in single_prompt


def test_format_forensics_unicast_warning_fires_even_when_broadcast_pct_is_low():
    rollup_summary = {
        "has_rollups": True,
        "coverage_pct": 100.0,
        "cpu_awake_minutes": 300.0,
        "cpu_awake_pct": 35.0,
        "screen_off_cpu_awake_pct": 31.0,
        "screen_on_minutes": 40.0,
        "wifi_wakeups_total": 8309,
        "wifi_wakeups_per_hr": 346.2,
        "suspend_aborts_total": 199,
        "cell_high_tx_count": 5,
        "cellular_off_pct": 0.0,
        "cellular_off_minutes": 0.0,
        "wifi_on_pct": 100.0,
        "wifi_connected_pct": 100.0,
        "wifi_off_pct": 0.0,
        "wifi_multicast_pct": 37.9,
        "wifi_multicast_minutes": 545.8,
    }
    structured = {
        "wifi_multicast_forensics": {
            "locks_held": [
                {"package": "com.google.android.gms", "friendly": "Google Play Services", "tag": "MdnsServiceBrowserImpl"}
            ],
            "wlan_wake_reasons": {
                "total_rx_data_wake": 8267,
                "rx_unicast": 7982,
                "rx_multicast": 1,
                "rx_broadcast": 284,
                "broadcast_multicast_pct": 3.4,
            },
            "dhd_rx_wake_delta": {
                "delta_total": 6524,
                "delta_unicast": 6444,
                "delta_broadcast": 79,
                "delta_multicast": 1,
                "delta_unicast_pct": 98.8,
                "top_wake_packets": [
                    {
                        "proto": "TCP",
                        "src_ip": "142.251.9.188",
                        "dst_port": 35452,
                        "count": 22,
                    }
                ],
            },
        }
    }
    txt = telemetry_service._format_forensics_for_llm(structured, rollup_summary, {})
    assert "PRIMARY RECENT WAKE DRIVER IS UNICAST" in txt
    assert "since-boot broadcast/multicast share is only 3.4%" in txt
    assert "NEVER recommend force-stopping com.google.android.gms in Settings UI" in txt


def test_digest_and_single_diagnosis_include_opportunity_ledger_and_companion_snapshot(monkeypatch):
    import llm_manager
    captured = {}

    def fake_llm(messages, **kwargs):
        captured["single_prompt"] = messages[0]["content"]
        return "Mock One-Shot"

    monkeypatch.setattr(llm_manager, "call_llm_tracked", fake_llm)
    monkeypatch.setattr(telemetry_service.db, "get_latest_device_profile", lambda: None)
    monkeypatch.setattr(telemetry_service.db, "get_active_wifi_routers", lambda: [])

    report = {
        "id": 97,
        "custom_name": "R97",
        "filename": "nonexistent.zip",
        "timestamp_str": "2026-12-13 10:28",
        "device_info": "Google Blazer | Build: TEST | Capacity: 4825 mAh",
        "summary_text": "Estimated Power Use:\nScreen: 10 mAh",
        "history_data": pd.DataFrame({
            "timestamp": pd.to_datetime(["2026-12-12 10:30:00", "2026-12-12 23:00:00", "2026-12-13 10:00:00"]),
            "level": [100, 64, 53],
            "screen": [False, False, False],
        }),
        "structured_telemetry": {
            "apps": [
                {"uid": "u0a439", "package": "com.estmob.android.sendanywhere", "friendly": "Send Anywhere", "total_mah": 5.26, "fg_mah": 0.0, "bg_mah": 0.68, "fgs_mah": 0.0, "cached_mah": 4.58, "screen_off_mah": 4.89},
            ],
            "partial_wakelocks": [
                {"uid": "u0a439", "package": "com.estmob.android.sendanywhere", "friendly": "Send Anywhere", "tag": "TickJobService", "duration_str": "22m 19s", "count": 5},
            ],
        },
        "config_snapshot": {
            "source": "bugreport",
            "appops": {"run_in_background_ignore": [], "run_any_in_background_ignore": []},
        },
    }

    digest, _ = telemetry_service.build_executive_digest_for_agent(report, scope="all")
    assert "Companion Night Standby Snapshot:" in digest
    assert "DETERMINISTIC FORENSIC OPPORTUNITY LEDGER" in digest
    assert "com.estmob.android.sendanywhere" in digest

    telemetry_service.run_single_diagnosis(report, scope="all")
    assert "DETERMINISTIC FORENSIC OPPORTUNITY LEDGER" in captured["single_prompt"]
    assert "com.estmob.android.sendanywhere" in captured["single_prompt"]


def test_forensics_disambiguates_capture_time_unicast_delta_during_active_multicast_storm():
    rollup_summary = {
        "wifi_multicast_pct": 100.0,
        "wifi_wakeups_total": 23134,
        "wifi_wakeups_per_hr": 2056.4,
    }
    structured = {
        "wifi_multicast_forensics": {
            "locks_held": [
                {"package": "com.example.smarthome", "friendly": "Smart Home", "tag": "mdns-lock"}
            ],
            "wlan_wake_reasons": {
                "total_rx_data_wake": 113330,
                "rx_unicast": 6678,
                "rx_multicast": 5693,
                "rx_broadcast": 100959,
                "broadcast_multicast_pct": 94.1,
            },
            "dhd_rx_wake_delta": {
                "delta_total": 5241,
                "delta_unicast": 4634,
                "delta_broadcast": 500,
                "delta_multicast": 107,
                "delta_unicast_pct": 88.4,
                "top_wake_packets": [
                    {
                        "proto": "TCP",
                        "src_ip": "192.168.1.50",
                        "dst_port": 34433,
                        "count": 385,
                        "service_hint": "persistent LAN TCP keepalive",
                    }
                ],
            },
        }
    }
    txt = telemetry_service._format_forensics_for_llm(structured, rollup_summary, {})
    assert "PRIMARY RECENT WAKE DRIVER IS UNICAST" not in txt
    assert "CAPTURE-TIME UNICAST DELTA vs. SUSTAINED BROADCAST/MULTICAST STORM" in txt
    assert "100.0%" in txt
    assert "94.1%" in txt


def test_wake_packet_hint_and_empty_multicast_lock_guard(monkeypatch):
    import adb_service
    import parser

    # High-port private TCP session with >= 5 packets and 0 zero-ack is still hinted as Wireless ADB / local transfer
    hint = parser._classify_wake_packet_hint("TCP", "192.168.2.20", 43423, 15, 0)
    assert "Wireless ADB" in hint

    monkeypatch.setattr(adb_service, "_detect_non_loopback_ipv4s", lambda: ["192.168.2.20"])
    rollup_summary = {
        "wifi_multicast_pct": 16.8,
        "wifi_wakeups_total": 1368,
        "wifi_wakeups_per_hr": 57.0,
    }
    structured = {
        "wifi_multicast_forensics": {
            "locks_held": [],
            "wlan_wake_reasons": {
                "total_rx_data_wake": 122616,
                "rx_unicast": 14435,
                "rx_multicast": 5793,
                "rx_broadcast": 102388,
                "broadcast_multicast_pct": 88.2,
            },
            "dhd_rx_wake_delta": {
                "delta_total": 225,
                "delta_unicast": 224,
                "delta_broadcast": 1,
                "delta_multicast": 0,
                "delta_unicast_pct": 99.6,
                "top_wake_packets": [
                    {
                        "proto": "TCP",
                        "src_ip": "192.168.2.20",
                        "dst_port": 43423,
                        "count": 15,
                        "service_hint": hint,
                    }
                ],
            },
        }
    }
    txt = telemetry_service._format_forensics_for_llm(structured, rollup_summary, {})
    assert "NONE active at capture time" in txt
    assert "Do NOT guess or invent a lock holder" in txt
    assert "Battery Oracle host / Wireless ADB capture traffic" in txt







