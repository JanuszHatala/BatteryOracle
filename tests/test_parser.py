import pytest
from datetime import datetime
import parser

def test_calculate_sha256():
    data = b"hello world"
    # sha256 of b"hello world"
    expected = "b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9"
    assert parser.calculate_sha256(data) == expected

def test_parse_filename_timestamp():
    fn1 = "bugreport-coral-QQ3A.200805.001-2020-08-06-12-30-45.zip"
    assert parser.parse_filename_timestamp(fn1) == "2020 08 06 12 30 45"
    
    fn2 = "202609040647_bugreport.zip"
    assert parser.parse_filename_timestamp(fn2) == "2026-09-04 06:47"

def test_extract_device_info():
    headers = [
        "Build fingerprint: 'Google/pixel6/cheetah:13/TQ3A.230901.001/10750761:user/release-keys'",
        "Build: TQ3A.230901.001"
    ]
    batterystats = [
        "Battery History:",
        "Capacity: 5000"
    ]
    info = parser.extract_device_info(headers, batterystats)
    assert "Google Pixel6" in info
    assert "Build: TQ3A.230901.001" in info
    assert "Capacity: 5000 mAh" in info

def test_standard_components_dictionary():
    assert "0" in parser.STANDARD_COMPONENTS
    assert "1000" in parser.STANDARD_COMPONENTS
    assert "wifi" in parser.STANDARD_COMPONENTS

def test_parse_device_inventory_modern_dump():
    dump_text = """=== DEVICE_HEADER ===
model=Pixel 10 Pro
manufacturer=Google
android_version=17
sdk=37
build_id=CP3A.260905.009
=== SETTINGS_GLOBAL ===
mobile_data_always_on=0
cell_on=1
wifi_scan_always_enabled=0
ble_scan_always_enabled=0
=== SETTINGS_SECURE ===
location_mode=3
doze_pulse_on_tap=1
=== SETTINGS_SYSTEM ===
peak_refresh_rate=120.0
screen_off_timeout=15000
=== DEVICEIDLE ===
  Whitelist system apps:
    com.android.providers.calendar
  Whitelist user apps:
    com.google.android.retaildemo
=== APPOPS_RUN_IN_BG ===
com.google.android.GoogleCamera
=== APPOPS_RUN_ANY_IN_BG ===
com.google.android.retaildemo
=== APPOPS_WAKE_LOCK ===
com.google.android.iwlan
"""
    parsed = parser.parse_device_inventory(dump_text)
    assert parsed["device_model"] == "Pixel 10 Pro"
    assert parsed["os_build"] == "CP3A.260905.009"
    assert parsed["android_version"] == "17"
    assert "global" in parsed["settings"]
    assert parsed["settings"]["global"]["mobile_data_always_on"] == "0"
    assert "retaildemo" in parsed["doze_whitelist"]["user_apps"][0]
    assert "retaildemo" in parsed["appops_summary"]["unrestricted"][0]
    assert "network_radio" in parsed["highlights"]
    assert parsed["kpis"]["whitelisted_user_apps"] == 1
    assert parsed["kpis"]["total_settings_keys"] == 8

def test_extract_battery_history_screen_tracking(tmp_path):
    sample_content = """Battery History:
  10-12 06:58:46.345 095 e4891a10 status=charging
  10-12 07:30:00.264 095 c4191a10 +screen
  10-12 07:30:30.968 094 c4091a10 -screen
  10-12 07:35:00.000 093 c4091a10
Per-PID Stats:
"""
    log_file = tmp_path / "batterystats_sample.txt"
    log_file.write_text(sample_content)

    df = parser.extract_battery_history(str(log_file), base_year="2026")
    assert not df.empty
    assert "Screen" in df.columns
    assert "Level" in df.columns
    screens = list(df["Screen"])
    assert "on" in screens
    assert "off" in screens


def test_sanitize_ai_output_adb_commands():
    raw_ai = """
Here are recommendations:
```bash
cmd appops set janush.tech.whereami RUN_ANY_IN_BACKGROUND ignore
cmd appops set janush.tech.whereami WAKE_LOCK ignore
dumpsys deviceidle force-idle deep
adb shell cmd appops set pkg RUN_IN_BACKGROUND ignore
settings put global mobile_data_always_on 0
```
Also you can run `cmd appops set test ignore` or `adb shell cmd appops set already ignore`.
"""
    cleaned = parser.sanitize_ai_output(raw_ai)
    assert "adb shell cmd appops set janush.tech.whereami RUN_ANY_IN_BACKGROUND ignore" in cleaned
    assert "adb shell cmd appops set janush.tech.whereami WAKE_LOCK ignore" in cleaned
    assert "adb shell dumpsys deviceidle force-idle deep" in cleaned
    assert "adb shell settings put global mobile_data_always_on 0" in cleaned
    # Ensure no double "adb shell adb shell"
    assert "adb shell adb shell" not in cleaned
    assert "`adb shell cmd appops set test ignore`" in cleaned
    assert "`adb shell cmd appops set already ignore`" in cleaned


def test_timeline_activity_aggregation_in_window():
    events = [
        {"time_str": "2026-11-17 14:00:00.000", "tokens": ["+running", "+gps=10147", "+wake_lock=u0a147:\"MotionBurstWakeLock\""]},
        {"time_str": "2026-11-17 23:00:00.000", "tokens": ["+running", "wakeupap=u0a325:\"\"", "+wake_lock=1001:\"*telephony-radio*\""]},
        {"time_str": "2026-11-18 04:00:00.000", "tokens": ["+running", "+job=u0a156:\"com.google.android.apps.turbo\""]},
        {"time_str": "2026-11-18 07:00:00.000", "tokens": ["+running", "+gps=10147"]}
    ]
    s_dt = datetime.fromisoformat("2026-11-17 22:30:00")
    e_dt = datetime.fromisoformat("2026-11-18 06:00:00")
    uid_map = {"u0a147": "Whereami", "u0a325": "Garmin Connect", "u0a156": "Turbo"}

    agg = parser.aggregate_timeline_events_in_window(events, s_dt, e_dt, uid_map)
    assert agg["running_count"] == 2
    assert "u0a325:\"\"" in agg["wakeups"]
    assert "1001:\"*telephony-radio*\"" in agg["wakelocks"]
    assert "u0a156:\"com.google.android.apps.turbo\"" in agg["jobs"]
    assert len(agg["gps"]) == 0  # 0 GPS overnight

    formatted = parser.format_timeline_activity_for_llm(agg, uid_map)
    assert "VERIFIED TIMELINE ACTIVITY DURING THIS EXACT WINDOW" in formatted
    assert "Garmin Connect (u0a325): 1 wakeups" in formatted
    assert "0 GPS locks recorded" in formatted


def test_uid_1000_not_overwritten_by_shared_package(tmp_path):
    bugreport = tmp_path / "br.txt"
    bugreport.write_text(
        "Package [com.android.location.fused] (1234):\n"
        "  appId=1000\n"
        "Package [com.google.android.gms] (5678):\n"
        "  appId=10167\n"
    )
    uid_map = parser.extract_uid_mapping(str(bugreport))
    assert uid_map["1000"] == "Android System (UID 1000)"
    assert uid_map["u0a167"] == "com.google.android.gms"


def test_structured_telemetry_and_chart_1x_no_double_counting():
    power_lines = [
        "  Capacity: 4822, Computed drain: 1500, actual drain: 1500\n",
        "  Global\n",
        "  wifi: 1000.0 apps: 2.0\n",
        "  mobile_radio: 300.0 apps: 100.0\n",
        "    (on battery, screen on)\n",
        "    wifi: 50.0 apps: 1.0\n",
        "    (on battery, screen off/doze)\n",
        "    wifi: 950.0 apps: 1.0\n",
        "    mobile_radio: 250.0 apps: 100.0\n",
        "  UID 1000: 200 bg: 200\n",
        "    (on battery, screen off/doze) cpu=180\n",
        "  UID u0a167: 95.0 fg: 1.0 fgs: 94.0\n",
        "    (on battery, screen off/doze) mobile_radio=70.0 wakelock=15.0\n",
        "  Per-app mobile ms per packet:\n",
        "    UID u0a325: 2175 (800 packets over 29m 0s 47ms) 22x\n",
    ]
    wake_lines = [
        "  Wake lock u0a167 GCM_WORK: 2m 10s (42 times) realtime\n",
    ]
    uid_map = {"1000": "Android System (UID 1000)", "u0a167": "com.google.android.gms", "u0a325": "com.garmin.android.apps.connectmobile"}
    st = parser.parse_structured_telemetry(power_lines, wake_lines, uid_map=uid_map)
    assert st["global_hardware"]["wifi"] == 1000.0
    assert st["screen_off_hardware"]["wifi"] == 950.0
    assert st["apps"][0]["friendly"] == "Android System (UID 1000)"
    assert all(a["uid"] != "u0a325" for a in st["apps"])
    assert parser.get_friendly_label("Whereami (online.hatala.whereami)") == "Whereami (online.hatala.whereami)"
    assert st["partial_wakelocks"][0]["count"] == 42

    chart_df = parser.extract_chart_data(power_lines, uid_map, structured_telemetry=st)
    wifi_row = chart_df[chart_df["Component"] == "Wi-Fi"]
    assert float(wifi_row["mAh"].iloc[0]) == 1000.0
    assert "Google Play Services" in list(chart_df["Component"])


def test_extract_bugreport_config_snapshot(tmp_path):
    br = tmp_path / "full_br.txt"
    br.write_text(
        "------ DUMP OF SERVICE appops ------\n"
        "  Package com.google.android.googlequicksearchbox:\n"
        "    RUN_IN_BACKGROUND (ignore):\n"
        "    RUN_ANY_IN_BACKGROUND (ignore):\n"
        "    WAKE_LOCK (ignore):\n"
        "  Package com.example.allowed:\n"
        "    RUN_IN_BACKGROUND (allow):\n"
        "------ 0.1s was the duration of 'DUMP OF SERVICE appops' ------\n"
        "------ DUMP OF SERVICE deviceidle ------\n"
        "  mDeepEnabled=true\n"
        "  mLightEnabled=true\n"
        "  Whitelist user apps:\n"
        "    online.hatala.whereami\n"
        "------ 0.1s was the duration of 'DUMP OF SERVICE deviceidle' ------\n"
        "------ DUMP OF SERVICE usagestats ------\n"
        "  package=com.google.android.googlequicksearchbox u=0 bucket=10 reason=u-si\n"
        "------ 0.1s was the duration of 'DUMP OF SERVICE usagestats' ------\n"
        "------ DUMP OF SERVICE settings ------\n"
        "GLOBAL SETTINGS\n"
        "  _id:1 name:mobile_data_always_on pkg:com.android.settings value:1\n"
        "  _id:2 name:wifi_scan_always_enabled pkg:android value:0\n"
        "SECURE SETTINGS\n"
        "  _id:3 name:doze_always_on pkg:com.android.settings value:0\n"
        "------ 0.1s was the duration of 'DUMP OF SERVICE settings' ------\n"
    )
    cfg = parser.extract_bugreport_config_snapshot(str(br))
    assert cfg["source"] == "bugreport"
    assert "com.google.android.googlequicksearchbox" in cfg["appops"]["run_in_background_ignore"]
    assert "com.google.android.googlequicksearchbox" in cfg["appops"]["run_any_in_background_ignore"]
    assert "online.hatala.whereami" in cfg["doze"]["whitelist_user_apps"]
    assert cfg["standby_buckets"]["com.google.android.googlequicksearchbox"]["label"] == "ACTIVE"
    assert cfg["settings"]["global"]["mobile_data_always_on"] == "1"

    llm_cfg = parser.format_bugreport_config_for_llm(cfg)
    assert "Mobile Data Always Active: ENABLED" in llm_cfg
    assert "com.google.android.googlequicksearchbox" in llm_cfg


def test_parse_device_inventory_split_appops_and_sanitize():
    dump = """=== DEVICE_HEADER ===
model=Pixel 10 Pro
=== APPOPS_RUN_IN_BG_ALLOW ===
com.google.android.GoogleCamera
=== APPOPS_RUN_IN_BG_IGNORE ===
com.google.android.gms
=== APPOPS_RUN_ANY_IN_BG_IGNORE ===
com.google.android.googlequicksearchbox
"""
    parsed = parser.parse_device_inventory(dump)
    assert "com.google.android.GoogleCamera" in parsed["appops_summary"]["allow"]
    assert "com.google.android.gms" in parsed["appops_restricted"]
    assert "com.google.android.gms" not in parsed["appops_summary"]["allow"]
    # Ensure get_inventory_summary_for_llm does not raise TypeError on populated appops_restricted
    summary = parser.get_inventory_summary_for_llm(parsed)
    assert "Google Play Services (com.google.android.gms)" in summary

    # Ensure nested adb shell inside quotes is collapsed
    bad_cmd = '```bash\nadb shell "pm path pkg >/dev/null 2>&1 && adb shell cmd appops set pkg RUN_IN_BACKGROUND ignore"\n```'
    fixed = parser.sanitize_ai_output(bad_cmd)
    assert 'adb shell "pm path pkg >/dev/null 2>&1 && cmd appops set pkg RUN_IN_BACKGROUND ignore"' in fixed


def test_compute_window_kpis_charging_and_carry_forward():
    import pandas as pd
    df = pd.DataFrame({
        "Time": pd.to_datetime([
            "2026-11-26 10:31:00",
            "2026-11-26 22:00:00",
            "2026-11-27 07:30:00",
            "2026-11-27 08:30:00",
        ]),
        "Level": [100, 100, 86, 100],
        "Screen": ["off", "off", "off", "off"],
        "Charging": ["no", "no", "no", "yes"],
    })
    kpis = parser.compute_window_kpis(df)
    assert kpis["charging_detected"] is True
    assert kpis["cumulative_discharge_pct"] == 14
    assert kpis["drop_pct"] == 14
    assert kpis["rate_per_hr"] > 0.0


def test_batterystats_extras_rollups_and_stats_coverage(tmp_path):
    from datetime import datetime
    sample = tmp_path / "bugreport_sample.txt"
    lines = [
        "DUMP OF SERVICE batterystats\n",
        "Battery History (0% used, 100KB):\n",
        "  12-02 22:00:00.000 080 80011a10 status=discharging charge=3847 +running +cellular_high_tx_power\n",
        "  12-02 22:00:01.000 080 84011a10 wake_reason=0:\"1238 dhdpcie_host_wake\"\n",
        "  12-02 22:00:02.000 080 84011a10 wake_reason=0:\"Abort: Pending Wakeup Sources: wlan_rx_wake\"\n",
        "  12-02 22:30:00.000 078 00011a10 -running charge=3750\n",
    ]
    # Add a 10-event periodic wakeupap= burst for u0a147 spaced 25s apart
    for idx in range(10):
        sec = (idx * 25) % 60
        minute = 10 + (idx * 25) // 60
        lines.append(f"  12-02 23:{minute:02d}:{sec:02d}.000 076 80011a10 wakeupap=u0a147\n")
    lines.extend([
        "  12-03 07:00:00.000 052 00011a10 -running charge=2512\n",
        "Per-PID Stats:\n",
        "Statistics since last charge:\n",
        "  System starts: 0, currently on battery: false\n",
        "  Time on battery: 3m 37s 271ms (50,0%) realtime\n",
        "  Time on battery screen off: 3m 13s 236ms (88,9%) realtime\n",
        "  Discharge: 10.0 mAh\n",
        "  Screen off discharge: 7.50 mAh\n",
        "  Start clock time: 2026-12-03-10-41-43\n",
        "All kernel wake locks:\n",
        "  Kernel Wake lock wlan_rx_wake: 5s 166ms (40 times) realtime\n",
        "CPU wakeup stats:\n",
        "  Wakeup events:\n",
        "    -5m13s:\n",
        "      Attribution: Wifi []\n",
        "    -4m10s:\n",
        "      Attribution: Wifi [u0a147]\n",
        "Daily from 2026-12-02-01-00-00 to 2026-12-03-03-00-00:\n",
        "  #0: +20m to 65\n",
    ])
    sample.write_text("".join(lines), encoding="utf-8")

    uid_map = {"u0a147": "online.hatala.whereami"}
    extras = parser.extract_batterystats_extras(str(sample))
    assert extras["stats_cycle"]["start_clock_time"] == "2026-12-03 10:41:43"
    assert extras["stats_cycle"]["discharge_mah"] == 10.0
    assert extras["kernel_wakelocks"][0]["name"] == "wlan_rx_wake"
    assert extras["wakeup_attribution"]["Wifi"]["total"] == 2
    assert extras["wakeup_attribution"]["Wifi"]["unattributed"] == 1
    assert extras["daily_stats"][0]["discharge_step_count"] == 1

    rollups = parser.extract_timeline_rollups(str(sample), base_year="2026", uid_map=uid_map)
    assert rollups["history_span"]["total_rows"] >= 14
    assert len(rollups["wakeupap_bursts"]) == 1
    assert rollups["wakeupap_bursts"][0]["uid"] == "u0a147"
    assert rollups["wakeupap_bursts"][0]["count"] == 10

    s_dt = datetime(2026, 12, 2, 22, 0)
    e_dt = datetime(2026, 12, 3, 7, 30)
    summary = parser.summarize_rollups_in_window(rollups, s_dt, e_dt, uid_map=uid_map)
    assert summary["wifi_wakeups_total"] == 2
    assert summary["suspend_aborts_total"] == 1
    assert summary["cell_high_tx_count"] == 1
    assert summary["coulomb_drop_mah"] == 1335.0
    assert summary["cpu_awake_minutes"] == 30.0
    assert summary["top_wake_reasons"][0]["reason"] in (
        "1238 dhdpcie_host_wake",
        "Abort: Pending Wakeup Sources: wlan_rx_wake",
    )

    cov = parser.evaluate_stats_coverage(
        {"capacity_mah": 4822.0, **extras},
        {"drop_pct": 28},
        s_dt,
        e_dt,
        rollup_summary=summary,
    )
    assert cov["stats_reset_detected"] is True
    assert cov["accounting_gap"] is True
    assert "reset" in cov["warning_message"].lower()
    assert "Dec 3, 10:41" in cov["warning_message"]
    assert "Do NOT attribute" not in cov["warning_message"]
    assert "Do NOT attribute" in cov["llm_warning_message"]

    # Verify compact_timeline_events drops +running
    comp = parser.compact_timeline_events([
        {"time_str": "2026-12-02 22:00:00", "level": 80, "tokens": ["+running"]},
        {"time_str": "2026-12-02 22:00:05", "level": 80, "tokens": ["wakeupap=u0a147"]},
    ])
    assert len(comp) == 1
    assert comp[0]["tokens"] == ["wakeupap=u0a147"]


def test_timeline_rollups_cellular_off_and_multicast(tmp_path):
    """Verify phone_state=off, +wifi_multicast, and +cellular_high_tx_power suppression."""
    hist_txt = """Battery History (10 total entries):
  12-03 22:00:00.000 100 84011a18 status=discharging charge=4800 +wifi_multicast phone_state=in
  12-03 22:15:00.000 099 84011a18 +cellular_high_tx_power
  12-03 22:30:00.000 098 84011a18 -wifi_multicast phone_state=off
  12-03 22:45:00.000 097 84011a18 +cellular_high_tx_power
  12-03 23:00:00.000 096 84011a18 charge=4700 phone_state=in
Per-PID Stats:
"""
    p = tmp_path / "hist_radio.txt"
    p.write_text(hist_txt, encoding="utf-8")

    rollups = parser.extract_timeline_rollups(str(p), base_year="2026")
    s_dt = datetime(2026, 12, 3, 22, 0, 0)
    e_dt = datetime(2026, 12, 3, 23, 0, 0)
    summary = parser.summarize_rollups_in_window(rollups, s_dt, e_dt)

    # 22:00-22:30 = 30m multicast (50% of 60m); 22:30-23:00 = 30m cell off (50% of 60m)
    assert summary["wifi_multicast_minutes"] == 30.0
    assert summary["wifi_multicast_pct"] == 50.0
    assert summary["cellular_off_minutes"] == 30.0
    assert summary["cellular_off_pct"] == 50.0
    # 22:15 was phone_state=in (active=1); 22:45 was phone_state=off (suppressed=1)
    assert summary["cell_high_tx_count"] == 1
    assert summary["cell_high_tx_suppressed_count"] == 1


def test_sanitize_ai_output_fixes_broken_latex_arrows():
    raw = "100% \x0dightarrow 94%\n22:00 \\rightarrow 07:30\n100% ightarrow 94%\r\nDone."
    cleaned = parser.sanitize_ai_output(raw, {})
    assert "\r" not in cleaned
    assert "ightarrow" not in cleaned
    assert cleaned.count("→") == 3


def test_timeline_rollups_wifi_on_and_connected(tmp_path):
    """Verify +wifi/-wifi and wifi_suppl=completed track wifi_on_pct and wifi_connected_pct even during phone_state=off."""
    hist_txt = """Battery History (10 total entries):
  12-03 22:00:00.000 100 84011a18 status=discharging charge=4800 +wifi wifi_suppl=completed phone_state=in
  12-03 22:30:00.000 099 84011a18 phone_state=off
  12-03 23:00:00.000 098 84011a18 charge=4750 phone_state=in
Per-PID Stats:
"""
    p = tmp_path / "hist_wifi.txt"
    p.write_text(hist_txt, encoding="utf-8")

    rollups = parser.extract_timeline_rollups(str(p), base_year="2026")
    s_dt = datetime(2026, 12, 3, 22, 0, 0)
    e_dt = datetime(2026, 12, 3, 23, 0, 0)
    summary = parser.summarize_rollups_in_window(rollups, s_dt, e_dt)

    assert summary["wifi_on_pct"] == 100.0
    assert summary["wifi_connected_pct"] == 100.0
    assert summary["cellular_off_pct"] == 50.0


def test_sanitize_ai_output_appops_safety_and_redundancy():
    raw = (
        "```bash\n"
        "adb shell cmd appops set com.google.android.gms RUN_ANY_IN_BACKGROUND ignore\n"
        "adb shell cmd appops set com.facebook.katana RUN_IN_BACKGROUND ignore\n"
        "adb shell cmd appops set com.watched.tracker WAKE_LOCK ignore\n"
        "adb shell cmd appops set com.fake.hallucinated RUN_IN_BACKGROUND ignore\n"
        "adb shell cmd appops set pl.allegro RUN_IN_BACKGROUND ignore\n"
        "adb shell cmd package unsuspended pl.allegro\n"
        "```"
    )
    cfg = {
        "appops": {
            "run_in_background_ignore": ["com.facebook.katana"],
            "run_any_in_background_ignore": ["com.facebook.katana"],
        },
        "standby_buckets": {
            "pl.allegro": {"code": 40, "label": "RARE"},
            "com.watched.tracker": {"code": 5, "label": "EXEMPTED"},
            "com.whatsapp": {"code": 10, "label": "ACTIVE"},
            "com.spotify.music": {"code": 20, "label": "WORKING_SET"},
            "com.Slack": {"code": 20, "label": "WORKING_SET"},
        },
    }
    cleaned = parser.sanitize_ai_output(
        raw,
        {},
        config_snapshot=cfg,
        protected_packages=["com.watched.tracker"],
    )
    assert "# BLOCKED (unsafe on Google Play Services" in cleaned
    assert "# SKIPPED (already restricted in this bugreport config):" in cleaned
    assert "# BLOCKED (protected by active pinned monitoring rule):" in cleaned
    assert "# SKIPPED (package not found in this bugreport telemetry/config):" in cleaned
    assert "\nadb shell cmd appops set pl.allegro RUN_IN_BACKGROUND ignore\n" in cleaned
    assert "adb shell cmd package unsuspend pl.allegro" in cleaned
    assert "unsuspended" not in cleaned

    assert parser.STANDARD_COMPONENTS["1051"] == "Network Daemon / netd (UID 1051)"
    raw2 = (
        "```bash\n"
        "adb shell deviceidle deep\n"
        "adb shell dumpsys batterystats --reset\n"
        "```"
    )
    cleaned2 = parser.sanitize_ai_output(raw2, {}, config_snapshot=cfg)
    assert "adb shell dumpsys deviceidle force-idle deep" in cleaned2
    assert "# CAUTION: resets batterystats counters" in cleaned2


def test_extract_batterystats_extras_wifi_multicast_and_wlan_rx(tmp_path):
    dump_txt = """DUMP OF SERVICE batterystats:
Statistics since last charge:
  Time on battery: 1h 0m 0s 0ms (100.0%) realtime
DUMP OF SERVICE wifi:
Dump of WifiMulticastLockManager
mMulticastEnabled 10
mMulticastDisabled 2
Multicast Locks held:
Multicaster{localWifi uid=10408}
2026-12-04T22:32:50.860 - uid=10408, lockTag=multicast-matter, packageName=com.tuya.smartlife, attributionTag=null, tagHash=123, durationMs=41910
Wlan Wake Reasons: totalCmdEventWake 0 totalDriverFwLocalWake 0 totalRxDataWake 1000 rxUnicast 100 rxMulticast 200 rxBroadcast 700 icmp 0
DUMP OF SERVICE activity:
"""
    p = tmp_path / "wifi_mcast.txt"
    p.write_text(dump_txt, encoding="utf-8")

    extras = parser.extract_batterystats_extras(str(p), uid_map={"u0a408": "com.tuya.smartlife"})
    mc = extras["wifi_multicast_forensics"]
    assert len(mc["locks_held"]) == 1
    assert mc["locks_held"][0]["package"] == "com.tuya.smartlife"
    assert mc["locks_held"][0]["tag"] == "localWifi"
    assert mc["wlan_wake_reasons"]["total_rx_data_wake"] == 1000
    assert mc["wlan_wake_reasons"]["broadcast_multicast_pct"] == 90.0


def test_extract_screen_off_chart_data_ignores_not_on_battery_and_resolves_uids():
    summary_text = """Estimated power use (mAh):
  UID 1036: 0.16
    (not on battery, screen off/doze) cpu=0.16
  UID 1041: 0.04
    (not on battery, screen off/doze) cpu=0.04
  UID 1000: 12.5
    (on battery, screen off/doze) cpu=12.5
"""
    df = parser.extract_screen_off_chart_data(summary_text)
    assert list(df["Component"]) == ["Android System (UID 1000)"]
    assert list(df["mAh"]) == [12.5]
    assert parser.clean_component_name("1036") == "Log Daemon / logd (UID 1036)"
    assert parser.clean_component_name("1041") == "Audio Server (UID 1041)"


def test_summarize_rollups_distinguishes_both_radios_off_from_wifi_on_overlap(tmp_path):
    """When Cellular OFF and Wi-Fi OFF occur in the same buckets, both_radios_off_pct is high and cell_off_and_wifi_on_pct stays 0."""
    hist_txt = """Battery History (10 total entries):
  12-05 22:00:00.000 100 84011a18 status=discharging +wifi wifi_suppl=completed phone_state=in
  12-05 23:00:00.000 099 84011a18 -wifi phone_state=off
  12-06 01:00:00.000 098 84011a18 +wifi wifi_suppl=completed phone_state=in
Per-PID Stats:
"""
    p = tmp_path / "hist_both_off.txt"
    p.write_text(hist_txt, encoding="utf-8")

    rollups = parser.extract_timeline_rollups(str(p), base_year="2026")
    s_dt = datetime(2026, 12, 5, 22, 0, 0)
    e_dt = datetime(2026, 12, 6, 1, 0, 0)
    summary = parser.summarize_rollups_in_window(rollups, s_dt, e_dt)

    assert summary["cellular_off_pct"] > 60.0
    assert summary["both_radios_off_pct"] > 60.0
    assert summary["cell_off_and_wifi_on_pct"] == 0.0


def test_dhd_rx_wake_delta_and_ipv4_packet_decoder(tmp_path):
    """extract_batterystats_extras computes dhd rxwake deltas and decodes IPv4 TCP keepalive & UDP broadcast sources."""
    # Construct 3 TCP zero-ACK keepalive frames from 192.168.1.50 -> 192.168.1.100:41295 (total_len=40=0x0028, proto=6, flags=0x10)
    tcp_sample = (
        "0000: de 4e e1 d1 81 7d 0e a0 6d 2b ed 4d 08 00 45 00 :\n"
        "  0010: 00 28 c2 5d 00 00 40 06 32 5f c0 a8 01 32 c0 a8 :\n"
        "  0020: 01 64 e5 cf a1 4f 89 68 98 b0 0e a6 be c3 50 10 :\n"
        "  0030: 08 00 ab 1e 00 00 00 00 00 00 00 00 :\n"
    )
    # Plus 1 UDP broadcast frame 192.168.1.114 -> 255.255.255.255:6667 (0x1a0b)
    udp_sample = (
        "0000: ff ff ff ff ff ff c4 82 e1 82 41 32 08 00 45 00 :\n"
        "  0010: 00 47 00 00 40 00 40 11 89 b4 c0 a8 01 72 ff ff :\n"
        "  0020: ff ff e9 55 1a 0b 00 33 c4 0b 00 00 55 aa 00 00 :\n"
        "  0030: 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 :\n"
    )
    bug_txt = (
        "------ KERNEL LOG ------\n"
        + tcp_sample + "unicast 1000 muticast 50 broadcast 200 icmp 0\n"
        + tcp_sample + "unicast 1010 muticast 50 broadcast 200 icmp 0\n"
        + tcp_sample + "unicast 1020 muticast 50 broadcast 200 icmp 0\n"
        + udp_sample + "unicast 1025 muticast 50 broadcast 201 icmp 0\n"
        "------ DUMP OF SERVICE batterystats ------\n"
        "Statistics since last charge:\n"
        "  Time on battery: 1h 0m 0s 0ms\n"
        "------ DUMP OF SERVICE wifi: ------\n"
        "Wlan Wake Reasons: totalRxDataWake 1276 rxUnicast 1025 rxMulticast 50 rxBroadcast 201\n"
    )
    p = tmp_path / "dhd_bugreport.txt"
    p.write_text(bug_txt, encoding="utf-8")

    extras = parser.extract_batterystats_extras(str(p))
    mc = extras["wifi_multicast_forensics"]
    delta = mc["dhd_rx_wake_delta"]
    assert delta["sample_count"] == 4
    assert delta["delta_unicast"] == 25
    assert delta["delta_broadcast"] == 1
    assert delta["delta_multicast"] == 0
    assert delta["delta_total"] == 26
    assert delta["delta_unicast_pct"] == 96.2
    top_pkts = delta["top_wake_packets"]
    assert top_pkts[0]["proto"] == "TCP"
    assert top_pkts[0]["src_ip"] == "192.168.1.50"
    assert top_pkts[0]["dst_port"] == 41295
    assert top_pkts[0]["zero_ack_count"] == 3
    assert "TCP keepalive" in top_pkts[0]["service_hint"]
    assert any(pk["proto"] == "UDP" and pk["dst_port"] == 6667 and pk.get("service_hint") == "IoT-UDP-broadcast" for pk in top_pkts)


def test_parse_device_inventory_unknown_fallback_and_gms_force_stop_guard():
    parsed = parser.parse_device_inventory("=== DEVICE_HEADER ===\nbuild_id=TEST\n")
    assert parsed["device_model"] == "Unknown Android Device"

    sanitized = parser.sanitize_ai_output("```bash\nadb shell am force-stop com.google.android.gms\n```")
    assert "# BLOCKED (unsafe on Google Play Services - force-stopping breaks FCM push & restarts immediately)" in sanitized


def test_compute_screen_off_kpis_handles_mid_window_charging():
    import pandas as pd
    df = pd.DataFrame({
        "Time": pd.to_datetime([
            "2026-12-10 22:00:00",
            "2026-12-11 04:00:00",
            "2026-12-11 05:00:00",
            "2026-12-11 09:00:00",
        ]),
        "Level": [44, 32, 64, 54],
        "Screen": ["off", "off", "off", "off"],
        "Charging": ["no", "yes", "no", "no"],
    })
    kpis = parser.compute_screen_off_kpis(df)
    assert kpis["charging_detected"] is True
    assert kpis["start_level"] == 44
    assert kpis["end_level"] == 54
    assert kpis["drop_pct"] == 22
    assert kpis["cumulative_discharge_pct"] == 22
    assert kpis["duration_hrs"] == 10.0  # 1h charging interval excluded
    assert kpis["rate_per_hr"] == 2.2

    tel = parser.get_filtered_telemetry_for_llm("Estimated Power Use:\nScreen: 10 mAh", "screen_off", kpis)
    assert "Charging occurred inside window" in tel
    assert "do NOT describe Start->End as a simple downward drop" in tel


def test_sanitize_ai_output_collapses_all_skipped_code_fences():
    cfg = {
        "appops": {
            "run_in_background_ignore": ["com.google.android.apps.photos"],
            "run_any_in_background_ignore": ["com.google.android.apps.photos"],
        },
        "standby_buckets": {
            "com.google.android.apps.photos": {"code": 40, "label": "RARE"},
            "com.example.active": {"code": 10, "label": "ACTIVE"},
        },
    }
    raw_all_skipped = (
        "### Actions\n"
        "```bash\n"
        "adb shell cmd appops set com.google.android.apps.photos RUN_IN_BACKGROUND ignore\n"
        "```\n"
    )
    cleaned_skipped = parser.sanitize_ai_output(raw_all_skipped, {}, config_snapshot=cfg)
    assert "*(ADB command omitted: target package is already restricted or absent in this bugreport.)*" in cleaned_skipped
    assert "```bash" not in cleaned_skipped

    raw_mixed_blocked = (
        "```bash\n"
        "adb shell cmd appops set com.google.android.gms RUN_IN_BACKGROUND ignore\n"
        "adb shell cmd appops set com.google.android.apps.photos RUN_IN_BACKGROUND ignore\n"
        "```"
    )
    cleaned_mixed = parser.sanitize_ai_output(raw_mixed_blocked, {}, config_snapshot=cfg)
    assert "# BLOCKED (unsafe on Google Play Services" in cleaned_mixed
    assert "# SKIPPED (already restricted in this bugreport config):" in cleaned_mixed


def test_get_latest_night_window_trims_active_sleep_edges():
    import pandas as pd
    df = pd.DataFrame({
        "Time": pd.to_datetime([
            "2026-12-14 21:58:00",
            "2026-12-14 22:00:08",
            "2026-12-14 22:13:24",
            "2026-12-15 03:00:00",
            "2026-12-15 05:30:00",
            "2026-12-15 05:45:00",
            "2026-12-15 06:05:00",
        ]),
        "Level": [59, 58, 57, 52, 50, 50, 48],
        "Screen": ["on", "on", "off", "off", "on", "off", "on"],
        "Charging": ["no", "no", "no", "no", "no", "no", "no"],
    })
    min_t = df["Time"].min().to_pydatetime()
    max_t = df["Time"].max().to_pydatetime()

    # Without history_df: keeps raw hour boundaries
    raw_s, raw_e = parser.get_latest_night_window(min_t, max_t, start_hour=22, end_hour=6)
    assert raw_s.hour == 22 and raw_s.minute == 0
    assert raw_e.hour == 6 and raw_e.minute == 0

    # With history_df: trims 22:00->22:13 evening screen-on and 05:30->06:00 morning wake-up
    trim_s, trim_e = parser.get_latest_night_window(min_t, max_t, start_hour=22, end_hour=6, history_df=df)
    assert trim_s == pd.Timestamp("2026-12-14 22:13:24").to_pydatetime()
    assert trim_e == pd.Timestamp("2026-12-15 05:30:00").to_pydatetime()


def test_get_filtered_telemetry_labels_cumulative_wakeup_reasons_by_scope():
    st = {
        "global_hardware": {"screen": 10.0},
        "apps": [],
        "partial_wakelocks": [],
        "wakeup_reasons": [{"reason": "860 aoc_chre_bt_offload_data_rx", "duration_str": "20m", "count": 2293}],
    }
    kpis = {"duration_hrs": 8.2, "start_pct": 88, "end_pct": 83, "rate_per_hr": 0.61, "screen_on_min": 1.1}
    night_tel = parser.get_filtered_telemetry_for_llm("", "night", kpis, structured_telemetry=st)
    assert "TOP KERNEL WAKEUP REASONS (CUMULATIVE CYCLE - NOT WINDOW-CLAMPED" in night_tel

    all_tel = parser.get_filtered_telemetry_for_llm("", "all", kpis, structured_telemetry=st)
    assert "TOP KERNEL WAKEUP REASONS (CUMULATIVE CYCLE) ===" in all_tel


def test_sanitize_ai_output_large_uid_map_fast_and_accurate():
    import time

    uid_map = {f"u0a{i}": f"com.example.app{i}" for i in range(100, 450)}
    uid_map["u0a167"] = "com.google.android.gms"
    text = (
        "Top drain was from App u0a167 and bare `u0a222`.\n"
        "Social App (u0a310) caused minor wakeups.\n"
        + ("No UID mentioned here. " * 200)
    )
    t0 = time.perf_counter()
    cleaned = parser.sanitize_ai_output(text, uid_map)
    elapsed_ms = (time.perf_counter() - t0) * 1000

    assert "Google Play Services (u0a167)" in cleaned
    assert "com.example.app222 (u0a222)" in cleaned
    assert "com.example.app310 (u0a310)" in cleaned
    assert elapsed_ms < 200.0


def test_new_year_rollover_history_events_and_rollups(tmp_path):
    import pandas as pd

    sample = tmp_path / "bugreport_nye.txt"
    sample.write_text(
        "\n".join([
            "Battery History (10% used, 100KB):",
            "  12-31 22:00:00.000 090 c0800010 +running +screen +wifi",
            "  12-31 23:55:00.000 087 c0800010 -screen",
            "  01-01 00:05:00.000 086 c0800010 +running wakeupap=u0a100",
            "  01-01 06:30:00.000 081 c0800010 +screen",
            "Per-PID Stats:",
        ]),
        encoding="utf-8",
    )

    hist_df = parser.extract_battery_history(str(sample), base_year="2027", reference_ts="2027 01 01 10 50 51")
    assert not hist_df.empty
    min_t = hist_df["Time"].min().to_pydatetime()
    max_t = hist_df["Time"].max().to_pydatetime()
    assert min_t == pd.Timestamp("2026-12-31 22:00:00").to_pydatetime()
    assert max_t == pd.Timestamp("2027-01-01 06:30:00").to_pydatetime()
    assert round((max_t - min_t).total_seconds() / 3600.0, 2) == 8.5

    ns, ne = parser.get_latest_night_window(min_t, max_t, start_hour=22, end_hour=6, history_df=hist_df)
    assert ns.date().isoformat() == "2026-12-31"
    assert ne.date().isoformat() == "2027-01-01"

    events = parser.extract_timeline_events(str(sample), base_year="2027", reference_ts="2027 01 01 10 50 51")
    assert events[0]["time_str"].startswith("2026-12-31")
    assert events[-1]["time_str"].startswith("2027-01-01")

    rollups = parser.extract_timeline_rollups(str(sample), base_year="2027", reference_ts="2027 01 01 10 50 51")
    assert rollups["history_span"]["start"].startswith("2026-12-31")
    assert rollups["history_span"]["end"].startswith("2027-01-01")

    # Edge case: capture on Jan 1 while history ends on Dec 31 (no rollover inside file)
    dec31_only = tmp_path / "bugreport_dec31_only.txt"
    dec31_only.write_text(
        "\n".join([
            "Battery History (5% used, 50KB):",
            "  12-31 21:00:00.000 092 c0800010 +running",
            "  12-31 23:59:00.000 089 c0800010 -running",
            "Per-PID Stats:",
        ]),
        encoding="utf-8",
    )
    hist_dec = parser.extract_battery_history(str(dec31_only), base_year="2027", reference_ts="2027 01 01 00 05 00")
    assert hist_dec["Time"].min() == pd.Timestamp("2026-12-31 21:00:00")
    assert hist_dec["Time"].max() == pd.Timestamp("2026-12-31 23:59:00")







