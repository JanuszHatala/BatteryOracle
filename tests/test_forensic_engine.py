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
    assert "adb shell cmd appops set com.coolkit RUN_IN_BACKGROUND ignore" in coolkit_entry["adb_commands"]
    assert "adb shell am force-stop com.coolkit" in coolkit_entry["adb_commands"]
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
