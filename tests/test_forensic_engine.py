"""Tests for the Deterministic Forensic Opportunity Engine (forensic_engine.py)."""

import forensic_engine


def test_segment_temporal_bursts_isolates_daytime_spike_from_quiet_night():
    buckets = []
    # 16 quiet night/morning buckets (20 wakes each -> ~80/hr total, < 100 per bucket)
    for h in range(0, 4):
        for m in (0, 15, 30, 45):
            buckets.append({
                "bucket_start": f"2026-12-12 {h:02d}:{m:02d}",
                "wake_reasons": {"715 dhdpcie_host_wake": 10, "860 aoc_chre_bt_offload_data_rx": 10},
            })
    # 4 burst buckets (500 Wi-Fi wakes each = 2,000 total)
    for m in (0, 15, 30, 45):
        buckets.append({
            "bucket_start": f"2026-12-12 18:{m:02d}",
            "wake_reasons": {"715 dhdpcie_host_wake": 500, "860 aoc_chre_bt_offload_data_rx": 10},
        })

    seg = forensic_engine.segment_temporal_bursts({"bucket_minutes": 15, "buckets": buckets})
    assert seg["total_wifi_wakes"] == 2160
    assert len(seg["burst_windows"]) == 1
    bw = seg["burst_windows"][0]
    assert bw["start"] == "18:00"
    assert bw["end"] == "19:00"
    assert bw["wakes"] == 2000
    assert "occurred in burst 18:00-19:00" in seg["summary_line"]


def test_build_opportunity_ledger_cross_joins_config_and_classifies_accurately():
    report = {
        "id": 97,
        "structured_telemetry": {
            "apps": [
                {
                    "uid": "u0a439",
                    "package": "com.estmob.android.sendanywhere",
                    "friendly": "Send Anywhere",
                    "total_mah": 5.26,
                    "fg_mah": 0.0,
                    "bg_mah": 0.68,
                    "fgs_mah": 0.0,
                    "screen_off_mah": 4.89,
                },
                {
                    "uid": "u0a504",
                    "package": "com.coolkit",
                    "friendly": "eWeLink Smart Home",
                    "total_mah": 0.41,
                    "fg_mah": 0.01,
                    "bg_mah": 0.02,
                    "fgs_mah": 0.0,
                    "screen_off_mah": 0.39,
                },
                {
                    "uid": "u0a408",
                    "package": "com.tuya.smartlife",
                    "friendly": "Smart Life (Tuya)",
                    "total_mah": 12.2,
                    "fg_mah": 0.76,
                    "bg_mah": 0.63,
                    "fgs_mah": 0.0,
                    "screen_off_mah": 7.18,
                },
                {
                    "uid": "u0a167",
                    "package": "com.google.android.gms.ui",
                    "friendly": "Google Play Services",
                    "total_mah": 64.7,
                    "fg_mah": 0.0,
                    "bg_mah": 47.3,
                    "fgs_mah": 17.3,
                    "screen_off_mah": 57.5,
                    "screen_off_breakdown": {"mobile_radio": 43.1, "gnss": 5.33, "gnss_duration": "7m 12s"},
                },
                {
                    "uid": "u0a356",
                    "package": "com.spotify.music",
                    "friendly": "Spotify",
                    "total_mah": 107.0,
                    "fg_mah": 3.11,
                    "bg_mah": 1.25,
                    "fgs_mah": 102.0,
                    "screen_off_mah": 23.7,
                },
                {
                    "uid": "u0a147",
                    "package": "online.hatala.whereami",
                    "friendly": "Whereami",
                    "total_mah": 110.0,
                    "fg_mah": 35.5,
                    "bg_mah": 29.8,
                    "fgs_mah": 21.1,
                    "screen_off_mah": 45.7,
                },
                {
                    "uid": "u0a505",
                    "package": "org.thoughtcrime.securesms",
                    "friendly": "Signal",
                    "total_mah": 7.1,
                    "fg_mah": 0.1,
                    "bg_mah": 1.0,
                    "fgs_mah": 0.0,
                    "screen_off_mah": 6.4,
                },
                {
                    "uid": "u0a600",
                    "package": "pl.bzwbk.bzwbk24",
                    "friendly": "Santander",
                    "total_mah": 5.0,
                    "fg_mah": 0.5,
                    "bg_mah": 4.5,
                    "fgs_mah": 0.0,
                    "screen_off_mah": 4.2,
                },
            ],
            "partial_wakelocks": [
                {
                    "package": "com.estmob.android.sendanywhere",
                    "friendly": "Send Anywhere",
                    "tag": "*job*r/com.estmob.android.sendanywhere/com.opensignal.sdk.data.task.TickJobService",
                    "duration_str": "22m 19s 927ms",
                    "count": 5,
                },
                {
                    "package": "com.spotify.music",
                    "friendly": "Spotify",
                    "tag": "AudioMix",
                    "duration_str": "3h 3m 11s 149ms",
                    "count": 0,
                },
            ],
            "wifi_multicast_forensics": {
                "locks_held": [
                    {"package": "com.coolkit", "friendly": "eWeLink Smart Home", "tag": "RNReactNativeCkMdnsModule"}
                ],
                "wlan_wake_reasons": {
                    "total_rx_data_wake": 8267,
                    "rx_unicast": 7982,
                    "rx_multicast": 1,
                    "rx_broadcast": 284,
                    "broadcast_multicast_pct": 3.4,
                },
            },
            "timeline_rollups": {
                "bucket_minutes": 15,
                "buckets": [
                    {"bucket_start": f"2026-12-12 {h:02d}:00", "wake_reasons": {"860 aoc_chre_bt_offload_data_rx": 40}}
                    for h in range(8)
                ],
            },
        },
        "config_snapshot": {
            "appops": {
                "run_in_background_ignore": ["com.tuya.smartlife"],
                "run_any_in_background_ignore": ["com.tuya.smartlife", "com.coolkit"],
            },
            "doze_whitelist": ["online.hatala.whereami"],
            "standby_buckets": {
                "com.estmob.android.sendanywhere": {"label": "RARE"},
                "com.coolkit": {"label": "FREQUENT"},
                "com.tuya.smartlife": {"label": "WORKING_SET"},
            },
        },
    }

    ledger = forensic_engine.build_actionable_opportunity_ledger(
        report,
        scope="all",
        protected_packages=["online.hatala.whereami"],
        kpis={"duration_hrs": 24.0, "rate_per_hr": 2.0, "screen_off_rate_per_hr": 1.81},
        rollup_summary={"wifi_wakeups_per_hr": 346.0, "cellular_off_pct": 0.0},
        night_kpis={"duration_hrs": 11.0, "rate_per_hr": 1.0, "screen_off_rate_per_hr": 0.96},
        night_rollup={"wifi_wakeups_per_hr": 32.0, "cellular_off_pct": 0.0},
    )

    adb_pkgs = [x["package"] for x in ledger["actionable_adb"]]
    assert "com.coolkit" in adb_pkgs
    assert "com.estmob.android.sendanywhere" in adb_pkgs
    assert "com.tuya.smartlife" not in adb_pkgs
    assert "online.hatala.whereami" not in adb_pkgs
    assert "org.thoughtcrime.securesms" not in adb_pkgs
    assert "pl.bzwbk.bzwbk24" not in adb_pkgs
    assert "com.google.android.gms.ui" not in adb_pkgs

    coolkit_entry = next(x for x in ledger["actionable_adb"] if x["package"] == "com.coolkit")
    assert "adb shell am force-stop com.coolkit" in coolkit_entry["adb_commands"]
    assert "RUN_IN_BACKGROUND" not in " ".join(coolkit_entry["adb_commands"])
    assert "RUN_ANY_IN_BACKGROUND" not in " ".join(coolkit_entry["adb_commands"])

    sa_entry = next(x for x in ledger["actionable_adb"] if x["package"] == "com.estmob.android.sendanywhere")
    assert "adb shell cmd appops set com.estmob.android.sendanywhere RUN_IN_BACKGROUND ignore" in sa_entry["adb_commands"]
    assert "adb shell cmd appops set com.estmob.android.sendanywhere RUN_ANY_IN_BACKGROUND ignore" in sa_entry["adb_commands"]

    settings_pkgs = [x["package"] for x in ledger["actionable_settings_only"]]
    assert "com.google.android.gms.ui" in settings_pkgs
    assert "com.spotify.music" in settings_pkgs
    assert [x["package"] for x in ledger["already_restricted"]] == ["com.tuya.smartlife"]
    assert [x["package"] for x in ledger["pinned_protected"]] == ["online.hatala.whereami"]

    assert ledger["network_assessment"]["lan_broadcast_verdict"] == "LOW_YIELD"
    assert ledger["baseline_verdict"]["status"] == "NEAR_PHYSICAL_FLOOR"

    formatted = forensic_engine.format_opportunity_ledger_for_llm(ledger)
    assert "DETERMINISTIC FORENSIC OPPORTUNITY LEDGER" in formatted
    assert "com.estmob.android.sendanywhere" in formatted
    assert "com.coolkit" in formatted
    assert "Already Fully Restricted" in formatted


def test_build_opportunity_ledger_excludes_camera_hardware_tts_and_demotes_cached_tail():
    report = {
        "id": 97,
        "structured_telemetry": {
            "apps": [
                {
                    "uid": "u0a143",
                    "package": "com.google.android.GoogleCamera",
                    "friendly": "Pixel Camera",
                    "total_mah": 54.8,
                    "fg_mah": 0.72,
                    "bg_mah": 53.7,
                    "fgs_mah": 0.01,
                    "cached_mah": 0.0,
                    "screen_off_mah": 51.5,
                    "screen_off_breakdown": {"cpu": 1.6, "camera": 49.9, "wakelock": 0.002},
                },
                {
                    "uid": "u0a233",
                    "package": "com.google.android.apps.tachyon",
                    "friendly": "Google Meet",
                    "total_mah": 21.3,
                    "fg_mah": 0.0,
                    "bg_mah": 0.49,
                    "fgs_mah": 0.51,
                    "cached_mah": 20.3,
                    "screen_off_mah": 20.2,
                    "screen_off_breakdown": {"cpu": 0.065, "mobile_radio": 20.1, "wakelock": 0.001},
                },
                {
                    "uid": "u0a215",
                    "package": "com.google.android.apps.maps",
                    "friendly": "Google Maps",
                    "total_mah": 16.1,
                    "fg_mah": 0.0,
                    "bg_mah": 0.002,
                    "fgs_mah": 0.0,
                    "cached_mah": 16.1,
                    "screen_off_mah": 15.1,
                    "screen_off_breakdown": {"cpu": 0.098, "mobile_radio": 15.0, "wakelock": 0.002},
                },
                {
                    "uid": "u0a248",
                    "package": "com.google.android.tts",
                    "friendly": "Speech Recognition & Synthesis",
                    "total_mah": 15.6,
                    "fg_mah": 0.0,
                    "bg_mah": 8.11,
                    "fgs_mah": 7.48,
                    "cached_mah": 0.0,
                    "screen_off_mah": 14.6,
                    "screen_off_breakdown": {"cpu": 0.236, "mobile_radio": 14.4},
                },
                {
                    "uid": "u0a439",
                    "package": "com.estmob.android.sendanywhere",
                    "friendly": "Send Anywhere",
                    "total_mah": 5.26,
                    "fg_mah": 0.0,
                    "bg_mah": 0.68,
                    "fgs_mah": 0.0,
                    "cached_mah": 4.58,
                    "screen_off_mah": 4.89,
                    "screen_off_breakdown": {"wakelock": 4.89},
                },
                {
                    "uid": "u0a167",
                    "package": "com.google.android.gms.ui",
                    "friendly": "Google Play Services",
                    "total_mah": 64.7,
                    "fg_mah": 0.0,
                    "bg_mah": 47.3,
                    "fgs_mah": 17.3,
                    "screen_off_mah": 57.5,
                    "screen_off_breakdown": {"mobile_radio": 43.1, "gnss": 5.33, "gnss_duration": "7m 12s"},
                },
                {
                    "uid": "u0a408",
                    "package": "com.tuya.smartlife",
                    "friendly": "Smart Life",
                    "total_mah": 12.2,
                    "fg_mah": 0.76,
                    "bg_mah": 0.63,
                    "fgs_mah": 0.0,
                    "screen_off_mah": 7.18,
                },
                {
                    "uid": "u0a147",
                    "package": "online.hatala.whereami",
                    "friendly": "Whereami",
                    "total_mah": 110.0,
                    "fg_mah": 35.5,
                    "bg_mah": 29.8,
                    "fgs_mah": 21.1,
                    "screen_off_mah": 45.7,
                },
                {
                    "uid": "u0a201",
                    "package": "com.google.android.dialer",
                    "friendly": "Phone / Dialer",
                    "total_mah": 24.1,
                    "fg_mah": 11.9,
                    "bg_mah": 0.2,
                    "fgs_mah": 0.0,
                    "cached_mah": 0.0,
                    "screen_off_mah": 12.2,
                },
                {
                    "uid": "u0a202",
                    "package": "com.google.android.projection.gearhead",
                    "friendly": "Android Auto",
                    "total_mah": 9.5,
                    "fg_mah": 0.0,
                    "bg_mah": 9.3,
                    "fgs_mah": 0.0,
                    "cached_mah": 0.0,
                    "screen_off_mah": 9.3,
                },
                {
                    "uid": "u0a304",
                    "package": "com.google.android.appsearch.apk",
                    "friendly": "AppSearch Service",
                    "total_mah": 4.26,
                    "fg_mah": 0.0,
                    "bg_mah": 4.26,
                    "fgs_mah": 0.0,
                    "cached_mah": 0.0,
                    "screen_off_mah": 3.41,
                },
            ],
            "partial_wakelocks": [
                {
                    "package": "com.estmob.android.sendanywhere",
                    "friendly": "Send Anywhere",
                    "tag": "*job*r/com.estmob.android.sendanywhere/com.opensignal.sdk.data.task.TickJobService",
                    "duration_str": "22m 19s 927ms",
                    "count": 5,
                },
            ],
            "wifi_multicast_forensics": {"locks_held": [], "wlan_wake_reasons": {}},
            "timeline_rollups": {"bucket_minutes": 15, "buckets": []},
        },
        "config_snapshot": {
            "appops": {
                "run_in_background_ignore": ["com.google.android.GoogleCamera", "com.google.android.tts", "com.tuya.smartlife"],
                "run_any_in_background_ignore": ["com.tuya.smartlife", "com.google.android.projection.gearhead"],
            },
            "doze_whitelist": ["online.hatala.whereami"],
            "standby_buckets": {},
        },
    }

    ledger = forensic_engine.build_actionable_opportunity_ledger(
        report,
        scope="all",
        protected_packages=["online.hatala.whereami"],
    )

    adb_pkgs = [x["package"] for x in ledger["actionable_adb"]]
    assert adb_pkgs == ["com.estmob.android.sendanywhere"]
    assert "com.google.android.GoogleCamera" not in adb_pkgs
    assert "com.google.android.tts" not in adb_pkgs
    assert "com.google.android.dialer" not in adb_pkgs
    assert "com.google.android.projection.gearhead" not in adb_pkgs
    assert "com.google.android.appsearch.apk" not in adb_pkgs
    assert "com.google.android.apps.tachyon" not in adb_pkgs
    assert "com.google.android.apps.maps" not in adb_pkgs

    restricted_pkgs = [x["package"] for x in ledger["already_restricted"]]
    assert "com.google.android.projection.gearhead" in restricted_pkgs

    tail_pkgs = [x["package"] for x in ledger["cached_radio_tail"]]
    assert "com.google.android.apps.tachyon" in tail_pkgs
    assert "com.google.android.apps.maps" in tail_pkgs

    formatted = forensic_engine.format_opportunity_ledger_for_llm(ledger)
    assert "... (ledger truncated)" not in formatted
    assert "Verified Non-ADB Settings / Usage Levers" in formatted
    assert "Cached-Only Radio Tail" in formatted
    assert "Already Fully Restricted" in formatted
    assert "Pinned Protected Apps" in formatted


def test_same_cycle_delta_carryover_and_baseline_optimal_stop():
    prev_report = {
        "id": 97,
        "structured_telemetry": {
            "stats_cycle": {
                "start_clock_time": "2026-12-12 11:14:36",
                "time_on_battery_ms": 83_726_290,  # ~23.3h
            },
            "apps": [
                {
                    "uid": "u0a356",
                    "package": "com.spotify.music",
                    "friendly": "Spotify",
                    "total_mah": 116.0,
                    "fg_mah": 4.39,
                    "fgs_mah": 105.0,
                    "screen_off_mah": 26.07,
                    "screen_off_breakdown": {"cpu": 2.36, "wakelock": 23.2},
                },
                {
                    "uid": "u0a171",
                    "package": "com.google.android.apps.weather",
                    "friendly": "Google Weather",
                    "total_mah": 1.17,
                    "screen_off_mah": 1.04,
                    "screen_off_breakdown": {"cpu": 0.04, "wakelock": 1.0},
                },
                {
                    "uid": "u0a167",
                    "package": "com.google.android.gms.ui",
                    "friendly": "Google Play Services",
                    "total_mah": 64.7,
                    "screen_off_mah": 57.5,
                    "screen_off_breakdown": {"mobile_radio": 43.1, "gnss": 5.33, "gnss_duration": "7m 12s 757ms"},
                },
            ],
            "partial_wakelocks": [
                {
                    "package": "com.spotify.music",
                    "friendly": "Spotify",
                    "tag": "AudioMix",
                    "duration_str": "3h 3m 11s 149ms",
                    "count": 0,
                },
                {
                    "package": "com.google.android.apps.weather",
                    "friendly": "Google Weather",
                    "tag": "SessionWorker",
                    "duration_str": "2m 45s 0ms",
                    "count": 4,
                },
            ],
        },
    }

    curr_report = {
        "id": 98,
        "structured_telemetry": {
            "stats_cycle": {
                "start_clock_time": "2026-12-12 11:14:36",
                "time_on_battery_ms": 143_675_828,  # ~39.9h
            },
            "apps": [
                {
                    "uid": "u0a356",
                    "package": "com.spotify.music",
                    "friendly": "Spotify",
                    "total_mah": 116.0,
                    "fg_mah": 4.39,
                    "fgs_mah": 105.0,
                    "screen_off_mah": 26.07,
                    "screen_off_breakdown": {"cpu": 2.36, "wakelock": 23.2},
                },
                {
                    "uid": "u0a171",
                    "package": "com.google.android.apps.weather",
                    "friendly": "Google Weather",
                    "total_mah": 1.64,
                    "screen_off_mah": 1.445,
                    "screen_off_breakdown": {"cpu": 0.04, "wakelock": 1.4},
                },
                {
                    "uid": "u0a167",
                    "package": "com.google.android.gms.ui",
                    "friendly": "Google Play Services",
                    "total_mah": 115.0,
                    "screen_off_mah": 90.9,
                    "screen_off_breakdown": {"mobile_radio": 66.1, "gnss": 5.33, "gnss_duration": "7m 12s 896ms"},
                },
            ],
            "partial_wakelocks": [
                {
                    "package": "com.spotify.music",
                    "friendly": "Spotify",
                    "tag": "AudioMix",
                    "duration_str": "3h 3m 11s 149ms",
                    "count": 0,
                },
                {
                    "package": "com.google.android.apps.weather",
                    "friendly": "Google Weather",
                    "tag": "SessionWorker",
                    "duration_str": "3m 32s 328ms",
                    "count": 6,
                },
            ],
            "wifi_multicast_forensics": {
                "locks_held": [],
                "wlan_wake_reasons": {
                    "total_rx_data_wake": 25714,
                    "rx_unicast": 23357,
                    "rx_multicast": 173,
                    "rx_broadcast": 2184,
                    "broadcast_multicast_pct": 9.2,
                },
            },
            "timeline_rollups": {
                "bucket_minutes": 15,
                "buckets": [
                    {"bucket_start": f"2026-12-13 {h:02d}:00", "wake_reasons": {"860 aoc_chre_bt_offload_data_rx": 35}}
                    for h in range(8)
                ],
            },
        },
        "config_snapshot": {
            "appops": {
                "run_in_background_ignore": ["com.google.android.apps.weather"],
                "run_any_in_background_ignore": [],
            },
            "doze_whitelist": [],
            "standby_buckets": {},
        },
    }

    ledger = forensic_engine.build_actionable_opportunity_ledger(
        curr_report,
        scope="all",
        kpis={"duration_hrs": 24.0, "rate_per_hr": 2.37, "screen_off_rate_per_hr": 1.47},
        rollup_summary={"wifi_wakeups_per_hr": 33.0, "cellular_off_pct": 0.0},
        night_kpis={"duration_hrs": 7.4, "rate_per_hr": 0.81, "screen_off_rate_per_hr": 0.70},
        night_rollup={"wifi_wakeups_per_hr": 21.4, "cellular_off_pct": 0.0},
        previous_report=prev_report,
    )

    assert ledger["cycle_delta"] is not None
    assert ledger["cycle_delta"]["delta_hrs"] == 16.7
    assert ledger["cycle_delta"]["gms_gnss_delta_s"] < 0.5
    assert ledger["cycle_delta"]["gms_scr_off_delta_mah"] == 33.4
    carry_pkgs = [c["package"] for c in ledger["cycle_delta"]["zero_growth_carryover"]]
    assert "com.spotify.music" in carry_pkgs

    # Carry-over Spotify AudioMix (0s delta) should NOT show as active AudioMix culprit; Weather (+47s / +0.4 mAh) is below noise floor
    assert ledger["actionable_adb"] == []
    settings_pkgs = [s["package"] for s in ledger["actionable_settings_only"]]
    assert "com.spotify.music" not in settings_pkgs
    assert ledger["baseline_verdict"]["status"] == "NEAR_PHYSICAL_FLOOR"
    assert ledger["optimization_verdict"]["status"] == "BASELINE_OPTIMAL_STOP"

    formatted = forensic_engine.format_opportunity_ledger_for_llm(ledger)
    assert "Same-Cycle Carry-Over Check" in formatted
    assert "Zero-growth carry-over" in formatted
    assert "33.4mAh screen-off" in formatted
    assert "Optimization Verdict [BASELINE_OPTIMAL_STOP]" in formatted


def test_gms_settings_lever_gated_by_elevation_and_brain_memory():
    # 1. Normal baseline GMS (36.6 mAh screen-off, 0.25 mAh GNSS, no mcast lock) -> NO settings nagging
    base_report = {
        "structured_telemetry": {
            "apps": [
                {
                    "uid": "u0a100",
                    "package": "com.google.android.gms.ui",
                    "friendly": "Google Play Services",
                    "total_mah": 38.7,
                    "fg_mah": 0.0,
                    "fgs_mah": 0.0,
                    "screen_off_mah": 36.6,
                    "screen_off_breakdown": {"mobile_radio": 31.1, "gnss": 0.25, "gnss_duration": "18s"},
                }
            ],
            "partial_wakelocks": [],
            "wifi_multicast_forensics": {"locks_held": []},
        },
        "config_snapshot": {"appops": {}, "doze_whitelist": [], "standby_buckets": {}},
    }
    ledger_base = forensic_engine.build_actionable_opportunity_ledger(base_report, scope="all")
    assert [s["package"] for s in ledger_base["actionable_settings_only"]] == []

    # 2. Elevated GNSS GMS (5.3 mAh GNSS) without Brain confirmation -> emits Find My Device + Location Accuracy
    elevated_report = {
        "structured_telemetry": {
            "apps": [
                {
                    "uid": "u0a100",
                    "package": "com.google.android.gms.ui",
                    "friendly": "Google Play Services",
                    "total_mah": 58.0,
                    "fg_mah": 0.0,
                    "fgs_mah": 0.0,
                    "screen_off_mah": 55.0,
                    "screen_off_breakdown": {"mobile_radio": 40.0, "gnss": 5.3, "gnss_duration": "7m 12s"},
                }
            ],
            "partial_wakelocks": [],
            "wifi_multicast_forensics": {"locks_held": []},
        },
        "config_snapshot": {"appops": {}, "doze_whitelist": [], "standby_buckets": {}},
    }
    ledger_elev = forensic_engine.build_actionable_opportunity_ledger(elevated_report, scope="all")
    assert len(ledger_elev["actionable_settings_only"]) == 1
    assert "Find My Device" in ledger_elev["actionable_settings_only"][0]["recommendation"]

    # 3. Same elevated report WITH Brain memory confirming Find My Device -> Without network -> omits Find My Device
    memories = [
        {
            "category": "user_preference",
            "entity_key": "setting:google:find_my_device_network",
            "summary": "Find My Device offline network set to 'Without network'.",
        }
    ]
    ledger_mem = forensic_engine.build_actionable_opportunity_ledger(
        elevated_report, scope="all", active_memories=memories
    )
    assert len(ledger_mem["actionable_settings_only"]) == 1
    assert "Find My Device" not in ledger_mem["actionable_settings_only"][0]["recommendation"]
    assert "Google Location Accuracy" in ledger_mem["actionable_settings_only"][0]["recommendation"]


def test_nested_doze_wl_and_core_email_cached_tail_protection():
    report = {
        "structured_telemetry": {
            "apps": [
                {
                    "uid": "u0a147",
                    "package": "online.hatala.whereami",
                    "friendly": "Whereami",
                    "total_mah": 50.0,
                    "fg_mah": 10.0,
                    "fgs_mah": 30.0,
                    "cached_mah": 0.0,
                    "screen_off_mah": 30.0,
                    "screen_off_breakdown": {"cpu": 5.0, "mobile_radio": 15.0, "gnss": 8.0},
                },
                {
                    "uid": "u0a246",
                    "package": "com.google.android.gm",
                    "friendly": "Gmail",
                    "total_mah": 28.9,
                    "fg_mah": 0.8,
                    "fgs_mah": 0.0,
                    "cached_mah": 24.5,
                    "screen_off_mah": 21.3,
                    "screen_off_breakdown": {"cpu": 0.36, "mobile_radio": 18.8},
                },
                {
                    "uid": "u0a247",
                    "package": "com.microsoft.office.outlook",
                    "friendly": "Outlook",
                    "total_mah": 22.0,
                    "fg_mah": 1.0,
                    "fgs_mah": 0.0,
                    "cached_mah": 2.0,
                    "screen_off_mah": 14.0,
                    "screen_off_breakdown": {"cpu": 2.0, "mobile_radio": 11.0},
                },
            ],
            "partial_wakelocks": [
                {"package": "com.google.android.gm", "friendly": "Gmail", "tag": "GmailSync", "duration_str": "53s", "count": 5},
                {"package": "com.microsoft.office.outlook", "friendly": "Outlook", "tag": "OutlookSync", "duration_str": "45s", "count": 4},
            ],
            "wifi_multicast_forensics": {"locks_held": []},
        },
        "config_snapshot": {
            "source": "bugreport",
            "appops": {"run_in_background_ignore": [], "run_any_in_background_ignore": []},
            "doze": {"whitelist_user_apps": ["online.hatala.whereami"]},
            "standby_buckets": {},
        },
    }
    ledger = forensic_engine.build_actionable_opportunity_ledger(
        report,
        scope="all",
        protected_packages=["online.hatala.whereami"],
    )
    pinned = ledger["pinned_protected"]
    assert len(pinned) == 1
    assert "DozeWL=True" in pinned[0]["note"]

    adb_pkgs = [x["package"] for x in ledger["actionable_adb"]]
    assert "com.google.android.gm" not in adb_pkgs
    assert "com.microsoft.office.outlook" not in adb_pkgs

    tail_pkgs = [x["package"] for x in ledger["cached_radio_tail"]]
    assert "com.google.android.gm" in tail_pkgs

    settings_pkgs = [x["package"] for x in ledger["actionable_settings_only"]]
    assert "com.microsoft.office.outlook" in settings_pkgs


def test_compute_observer_hints_swing_divergence_conflict_and_stable():
    cur_report = {
        "id": 103,
        "night_kpis": {"screen_off_rate_per_hr": 0.74, "rate_per_hr": 0.82},
        "night_forensics": {"wifi_multicast_pct": 0.0, "wifi_wakeups_per_hr": 25.2},
        "all_forensics": {"wifi_multicast_pct": 16.8, "wifi_multicast_locks_held": []},
    }
    prev_reports = [
        {
            "id": 102,
            "night_kpis": {"screen_off_rate_per_hr": 1.95, "rate_per_hr": 2.31},
            "night_forensics": {"wifi_multicast_pct": 100.0, "wifi_wakeups_per_hr": 2056.4},
        }
    ]
    active_memories = [
        {
            "category": "monitoring_rule",
            "pinned": 1,
            "entity_key": "pkg:online.hatala.whereami",
            "summary": "Keep online.hatala.whereami unrestricted and monitored.",
        }
    ]
    artifacts = [
        {
            "id": 213,
            "mode": "one_shot",
            "scope": "screen_off",
            "content_md": (
                "### 1. Executive Summary\nOK\n"
                "### 3. Prioritized Action Plan\n"
                "1. **Review Whereami Location Polling Frequency**\n"
                "   - Set Location permission to Allow only while using the app.\n"
            ),
        }
    ]
    res = forensic_engine.compute_observer_hints(
        cur_report,
        "Google Blazer",
        prev_reports=prev_reports,
        active_memories=active_memories,
        artifacts=artifacts,
        has_user_note=False,
    )
    ids = [h["id"] for h in res["hints"]]
    assert res["status"] == "attention"
    assert res["needs_user_context"] is True
    assert "overnight_swing" in ids
    assert "day_night_multicast" in ids
    assert "oneshot_brain_conflict" in ids

    # When user already provided a note, overnight_swing is suppressed and needs_user_context is False
    res_with_note = forensic_engine.compute_observer_hints(
        cur_report,
        "Google Blazer",
        prev_reports=prev_reports,
        has_user_note=True,
    )
    assert res_with_note["needs_user_context"] is False
    assert "overnight_swing" not in [h["id"] for h in res_with_note["hints"]]

    # Quiet, consistent day returns stable with empty hints
    stable_cur = {
        "id": 104,
        "night_kpis": {"screen_off_rate_per_hr": 0.76},
        "night_forensics": {"wifi_multicast_pct": 0.0, "wifi_wakeups_per_hr": 22.0},
        "all_forensics": {"wifi_multicast_pct": 0.0, "wifi_multicast_locks_held": []},
    }
    stable_prev = [
        {
            "id": 103,
            "night_kpis": {"screen_off_rate_per_hr": 0.74},
            "night_forensics": {"wifi_multicast_pct": 0.0, "wifi_wakeups_per_hr": 25.0},
        }
    ]
    res_stable = forensic_engine.compute_observer_hints(stable_cur, "Google Blazer", prev_reports=stable_prev)
    assert res_stable["status"] == "stable"
    assert res_stable["needs_user_context"] is False
    assert res_stable["hints"] == []

    # Once an interactive Dossier exists for the report, oneshot_brain_conflict is suppressed
    reconciled_arts = artifacts + [{"id": 221, "mode": "interactive", "scope": "all", "content_md": "Dossier"}]
    res_reconciled = forensic_engine.compute_observer_hints(
        cur_report,
        "Google Blazer",
        prev_reports=prev_reports,
        active_memories=active_memories,
        artifacts=reconciled_arts,
        has_user_note=True,
    )
    assert "oneshot_brain_conflict" not in [h["id"] for h in res_reconciled["hints"]]
