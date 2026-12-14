"""
Deterministic Forensic Opportunity Engine for BatteryOracle.

Cross-joins parsed power/wakelock/multicast/timeline telemetry against
point-in-time `config_snapshot` (AppOps, Doze whitelist, standby buckets) and
pinned Agent Brain rules before any LLM call, so smaller fast models
(`gemini-3.5-flash-lite`) receive pre-verified actionable culprits, temporal
burst segmentation, diminishing-returns LAN verdicts, and physical floor
estimates rather than having to join raw tables on the fly.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

_SYSTEM_UIDS: Set[str] = {"0", "1000", "1001", "1021", "1051", "1073"}

_CORE_SYSTEM_UTILITIES: Set[str] = {
    "com.android.systemui",
    "com.android.phone",
    "com.android.bluetooth",
    "com.android.dialer",
    "com.google.android.dialer",
    "com.samsung.android.dialer",
    "com.google.android.apps.scone",
    "com.google.android.apps.turbo",
    "com.google.android.aicore",
    "com.google.android.as",
    "com.google.android.ims",
    "com.google.android.tts",
    "com.shannon.imsservice",
}

_CORE_MESSENGERS: Set[str] = {
    "org.thoughtcrime.securesms",
    "com.whatsapp",
    "com.google.android.apps.messaging",
    "org.telegram.messenger",
    "com.viber.voip",
    "jp.naver.line.android",
}

_BANKING_2FA_KEYWORDS: Tuple[str, ...] = (
    "bank",
    "bzwbk",
    "pkobp",
    "mbank",
    "revolut",
    "authenticator",
    "authy",
    "duo.mobile",
    "bitwarden",
    "1password",
    "keepass",
    "paypal",
    "wise",
)


def _parse_duration_seconds(dur_str: Optional[str]) -> float:
    """Parse Android duration strings like '3h 3m 11s 149ms' or '22m 19s' into seconds."""
    if not dur_str or not isinstance(dur_str, str):
        return 0.0
    total = 0.0
    for val_s, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(h|m|s|ms)\b", dur_str.lower()):
        val = float(val_s)
        if unit == "h":
            total += val * 3600.0
        elif unit == "m":
            total += val * 60.0
        elif unit == "s":
            total += val
        elif unit == "ms":
            total += val / 1000.0
    return round(total, 3)


def _fmt_duration_short(seconds: float) -> str:
    """Format seconds into a compact human string (e.g. '22m 19s', '3h 3m')."""
    secs = max(0, int(round(seconds)))
    h = secs // 3600
    m = (secs % 3600) // 60
    s = secs % 60
    if h > 0:
        return f"{h}h {m}m"
    if m > 0:
        return f"{m}m {s}s" if s > 0 else f"{m}m"
    return f"{s}s"


def _parse_dt(val: Any) -> Optional[datetime]:
    if isinstance(val, datetime):
        return val
    if not val or not isinstance(val, str):
        return None
    s = val.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(s[:19], fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)
    except Exception:
        return None


def segment_temporal_bursts(
    timeline_rollups: Optional[Dict[str, Any]],
    window_start: Any = None,
    window_end: Any = None,
) -> Dict[str, Any]:
    """Segment 15-minute wakeup buckets into concentrated burst windows vs. quiet baseline hours."""
    buckets = (timeline_rollups or {}).get("buckets") or []
    bucket_mins = int((timeline_rollups or {}).get("bucket_minutes") or 15)
    bucket_hrs_unit = max(0.05, bucket_mins / 60.0)
    ws_dt = _parse_dt(window_start)
    we_dt = _parse_dt(window_end)

    parsed_rows: List[Tuple[str, int, int]] = []
    for b in buckets:
        bs = str(b.get("bucket_start") or "").strip()
        if not bs:
            continue
        b_dt = _parse_dt(bs)
        if ws_dt and we_dt and b_dt and not (ws_dt <= b_dt <= we_dt):
            continue
        wakes = b.get("wake_reasons") or {}
        wifi_w = sum(
            int(v or 0)
            for k, v in wakes.items()
            if "dhdpcie_host_wake" in str(k).lower() or "wlan" in str(k).lower()
        )
        bt_w = sum(
            int(v or 0)
            for k, v in wakes.items()
            if "bt_offload" in str(k).lower() or "bthal" in str(k).lower()
        )
        parsed_rows.append((bs, wifi_w, bt_w))

    if not parsed_rows:
        return {
            "total_wifi_wakes": 0,
            "total_bt_wakes": 0,
            "bucket_hours": 0.0,
            "burst_windows": [],
            "quiet_summary": {"hours": 0.0, "wakes": 0, "wakes_per_hr": 0.0},
            "summary_line": "",
        }

    total_wifi = sum(r[1] for r in parsed_rows)
    total_bt = sum(r[2] for r in parsed_rows)
    total_hours = round(len(parsed_rows) * bucket_hrs_unit, 2)

    # Burst threshold: >= 100 Wi-Fi wakes per 15m bucket (~400/hr)
    is_burst = [r[1] >= 100 for r in parsed_rows]
    # Bridge single quiet bucket between two burst buckets
    for idx in range(1, len(is_burst) - 1):
        if not is_burst[idx] and is_burst[idx - 1] and is_burst[idx + 1]:
            is_burst[idx] = True

    burst_windows: List[Dict[str, Any]] = []
    burst_bucket_count = 0
    burst_wakes_sum = 0
    i = 0
    while i < len(parsed_rows):
        if not is_burst[i]:
            i += 1
            continue
        j = i
        w_sum = 0
        while j < len(parsed_rows) and is_burst[j]:
            w_sum += parsed_rows[j][1]
            j += 1
        cnt = j - i
        dur_h = round(cnt * bucket_hrs_unit, 2)
        end_dt = _parse_dt(parsed_rows[j - 1][0])
        end_label = parsed_rows[j - 1][0][11:16]
        if end_dt:
            from datetime import timedelta
            end_label = (end_dt + timedelta(minutes=bucket_mins)).strftime("%H:%M")
        burst_windows.append({
            "start": parsed_rows[i][0][11:16],
            "end": end_label,
            "start_full": parsed_rows[i][0],
            "duration_hrs": dur_h,
            "wakes": w_sum,
            "wakes_per_hr": round(w_sum / max(0.1, dur_h), 1),
            "share_pct": round((w_sum / max(1, total_wifi)) * 100.0, 1),
        })
        burst_bucket_count += cnt
        burst_wakes_sum += w_sum
        i = j

    quiet_buckets = len(parsed_rows) - burst_bucket_count
    quiet_hours = round(quiet_buckets * bucket_hrs_unit, 2)
    quiet_wakes = max(0, total_wifi - burst_wakes_sum)
    quiet_rate = round(quiet_wakes / max(0.1, quiet_hours), 1) if quiet_hours > 0 else 0.0

    overall_rate = total_wifi / max(0.1, total_hours)
    summary_line = ""
    top_burst = max(burst_windows, key=lambda bw: bw["wakes"]) if burst_windows else None
    if top_burst and total_wifi >= 500 and burst_wakes_sum >= 0.45 * total_wifi:
        share_pct = round((burst_wakes_sum / total_wifi) * 100.0, 1)
        if len(burst_windows) == 1:
            summary_line = (
                f"{share_pct}% of Wi-Fi wakes ({top_burst['wakes']:,}/{total_wifi:,}) occurred in burst "
                f"{top_burst['start']}-{top_burst['end']} (~{top_burst['wakes_per_hr']:,.0f}/hr); "
                f"the remaining {quiet_hours:.1f}h averaged ~{quiet_rate:.0f}/hr."
            )
        else:
            spans = ", ".join(f"{bw['start']}-{bw['end']}" for bw in burst_windows[:3])
            summary_line = (
                f"{share_pct}% of Wi-Fi wakes ({burst_wakes_sum:,}/{total_wifi:,}) occurred in {len(burst_windows)} bursts "
                f"({spans}); the remaining {quiet_hours:.1f}h averaged ~{quiet_rate:.0f}/hr."
            )
    elif total_wifi > 0 and overall_rate < 50.0:
        summary_line = f"Low, steady Wi-Fi wake baseline across {total_hours:.1f}h (~{overall_rate:.1f}/hr; no burst spikes)."
    elif total_wifi >= 500:
        summary_line = f"Sustained Wi-Fi wakes across {total_hours:.1f}h (~{overall_rate:.0f}/hr)."

    return {
        "total_wifi_wakes": total_wifi,
        "total_bt_wakes": total_bt,
        "bucket_hours": total_hours,
        "burst_windows": burst_windows,
        "quiet_summary": {
            "hours": quiet_hours,
            "wakes": quiet_wakes,
            "wakes_per_hr": quiet_rate,
        },
        "summary_line": summary_line,
    }


def _is_system_uid(pkg: str, uid: str = "") -> bool:
    if uid in _SYSTEM_UIDS or pkg in _SYSTEM_UIDS:
        return True
    if not pkg or "." not in pkg:
        return True
    return False


def _is_core_system_util(pkg: str) -> bool:
    return (
        pkg in _CORE_SYSTEM_UTILITIES
        or pkg.startswith("com.android.providers.")
        or pkg.startswith("com.google.android.appsearch")
        or pkg.endswith(".apk")
    )


def _is_banking_or_2fa(pkg: str) -> bool:
    low = (pkg or "").lower()
    return any(kw in low for kw in _BANKING_2FA_KEYWORDS)


def build_actionable_opportunity_ledger(
    report: Dict[str, Any],
    scope: str = "all",
    custom_start: Optional[str] = None,
    custom_end: Optional[str] = None,
    protected_packages: Optional[List[str]] = None,
    kpis: Optional[Dict[str, Any]] = None,
    rollup_summary: Optional[Dict[str, Any]] = None,
    night_kpis: Optional[Dict[str, Any]] = None,
    night_rollup: Optional[Dict[str, Any]] = None,
    window_start: Any = None,
    window_end: Any = None,
) -> Dict[str, Any]:
    """Cross-join telemetry tables against config_snapshot & Brain rules into verified opportunities."""
    st = report.get("structured_telemetry") or {}
    cfg = report.get("config_snapshot") or {}
    appops_cfg = cfg.get("appops") or {}
    bg_ign_set = set(appops_cfg.get("run_in_background_ignore") or [])
    any_ign_set = set(appops_cfg.get("run_any_in_background_ignore") or [])
    doze_wl_set = set(cfg.get("doze_whitelist") or [])
    buckets_cfg = cfg.get("standby_buckets") or {}
    has_config = bool(cfg)

    protected_set = {p.strip() for p in (protected_packages or []) if isinstance(p, str) and p.strip()}

    # Index apps by package
    apps_by_pkg: Dict[str, Dict[str, Any]] = {}
    for a in (st.get("apps") or []):
        pkg = (a.get("package") or a.get("uid") or "").strip()
        if not pkg:
            continue
        apps_by_pkg[pkg] = a

    # Aggregate partial wakelocks by package
    wl_by_pkg: Dict[str, Dict[str, Any]] = {}
    for w in (st.get("partial_wakelocks") or []):
        pkg = (w.get("package") or w.get("uid") or "").strip()
        if not pkg:
            continue
        sec = _parse_duration_seconds(w.get("duration_str"))
        tag = str(w.get("tag") or "")
        entry = wl_by_pkg.setdefault(
            pkg,
            {
                "wl_total_s": 0.0,
                "top_wl_tag": tag,
                "top_wl_s": -1.0,
                "top_wl_dur_str": str(w.get("duration_str") or ""),
                "has_audiomix": False,
                "friendly": w.get("friendly") or pkg,
            },
        )
        entry["wl_total_s"] += sec
        if "audiomix" in tag.lower():
            entry["has_audiomix"] = True
        if sec > entry["top_wl_s"]:
            entry["top_wl_s"] = sec
            entry["top_wl_tag"] = tag
            entry["top_wl_dur_str"] = str(w.get("duration_str") or "")

    # Aggregate active multicast locks by package
    mc_for = st.get("wifi_multicast_forensics") or {}
    locks_by_pkg: Dict[str, List[Dict[str, Any]]] = {}
    for lh in (mc_for.get("locks_held") or []):
        pkg = (lh.get("package") or "").strip()
        if pkg:
            locks_by_pkg.setdefault(pkg, []).append(lh)

    # Candidate package union
    candidates: Set[str] = set()
    for pkg, a in apps_by_pkg.items():
        if float(a.get("screen_off_mah") or 0.0) >= 1.5 or float(a.get("total_mah") or 0.0) >= 15.0:
            candidates.add(pkg)
    for pkg, winfo in wl_by_pkg.items():
        if winfo["wl_total_s"] >= 120.0:
            candidates.add(pkg)
    for pkg in locks_by_pkg:
        candidates.add(pkg)
    for pkg in protected_set:
        if pkg in apps_by_pkg or pkg in wl_by_pkg:
            candidates.add(pkg)

    actionable_adb: List[Dict[str, Any]] = []
    actionable_settings_only: List[Dict[str, Any]] = []
    cached_radio_tail: List[Dict[str, Any]] = []
    already_restricted: List[Dict[str, Any]] = []
    pinned_protected: List[Dict[str, Any]] = []
    foreground_only: List[Dict[str, Any]] = []

    for pkg in sorted(candidates):
        app = apps_by_pkg.get(pkg) or {}
        winfo = wl_by_pkg.get(pkg) or {}
        locks = locks_by_pkg.get(pkg) or []
        uid = str(app.get("uid") or "")
        friendly = str(app.get("friendly") or winfo.get("friendly") or (locks[0].get("friendly") if locks else "") or pkg)

        total_mah = float(app.get("total_mah") or 0.0)
        fg_mah = float(app.get("fg_mah") or 0.0)
        fgs_mah = float(app.get("fgs_mah") or 0.0)
        screen_off_mah = float(app.get("screen_off_mah") or 0.0)
        scr_bd = app.get("screen_off_breakdown") or {}
        cached_mah = float(app.get("cached_mah") or 0.0)
        camera_mah = float(scr_bd.get("camera") or 0.0)
        cpu_mah = float(scr_bd.get("cpu") or 0.0)
        mobile_radio_mah = float(scr_bd.get("mobile_radio") or 0.0)
        effective_idle_mah = max(0.0, screen_off_mah - camera_mah)
        wl_total_s = float(winfo.get("wl_total_s") or 0.0)
        top_wl_tag = winfo.get("top_wl_tag") or ""
        top_wl_dur = winfo.get("top_wl_dur_str") or _fmt_duration_short(wl_total_s)
        has_audiomix = bool(winfo.get("has_audiomix"))
        has_mcast_lock = len(locks) > 0

        bg_ign = pkg in bg_ign_set
        any_ign = pkg in any_ign_set
        doze_wl = pkg in doze_wl_set
        bucket_label = str((buckets_cfg.get(pkg) or {}).get("label") or "UNKNOWN")

        if _is_system_uid(pkg, uid):
            continue

        is_gms = pkg == "com.google.android.gms" or pkg.startswith("com.google.android.gms.")
        if is_gms:
            if screen_off_mah >= 15.0 or has_mcast_lock:
                mr_mah = float(scr_bd.get("mobile_radio") or 0.0)
                gnss_mah = float(scr_bd.get("gnss") or 0.0)
                gnss_dur = scr_bd.get("gnss_duration") or ""
                reason_parts = [f"{screen_off_mah:.1f} mAh screen-off"]
                if mr_mah >= 5.0:
                    reason_parts.append(f"{mr_mah:.1f} mAh mobile radio")
                if gnss_mah >= 1.0:
                    reason_parts.append(f"{gnss_mah:.1f} mAh GNSS" + (f" ({gnss_dur})" if gnss_dur else ""))
                if has_mcast_lock:
                    reason_parts.append(f"holding mDNS multicast lock ({locks[0].get('tag', 'mDNS')})")
                actionable_settings_only.append({
                    "package": pkg,
                    "friendly": friendly,
                    "reason": ", ".join(reason_parts),
                    "recommendation": (
                        "NEVER AppOps-restrict or force-stop GMS. Optionally set "
                        "Settings > Google > All services > Find My Device > Find your offline devices to 'Without network', "
                        "and review Google Location Accuracy if background mobile-radio/GNSS polling is higher than needed."
                    ),
                })
            continue

        if pkg in protected_set:
            note = f"{total_mah:.1f} mAh total / {screen_off_mah:.1f} mAh screen-off, DozeWL={doze_wl}"
            advice = (
                "Protected by pinned monitoring rule (never restrict via AppOps/Settings). "
                + (
                    "If you want to trim idle drain, widen stationary polling intervals inside the app's own settings."
                    if screen_off_mah >= 25.0
                    else "Operating within normal monitored bounds."
                )
            )
            pinned_protected.append({
                "package": pkg,
                "friendly": friendly,
                "note": note,
                "advice": advice,
            })
            continue

        if _is_core_system_util(pkg) or _is_banking_or_2fa(pkg):
            continue

        if pkg in _CORE_MESSENGERS and screen_off_mah < 10.0:
            continue

        # Media playback sessions (AudioMix wakelock >= 30m)
        if has_audiomix and wl_total_s >= 1800.0:
            actionable_settings_only.append({
                "package": pkg,
                "friendly": friendly,
                "reason": f"AudioMix partial wakelock held {_fmt_duration_short(wl_total_s)} ({fgs_mah:.1f} mAh FGS, {screen_off_mah:.1f} mAh screen-off)",
                "recommendation": "Pause/close media playback cleanly when finished so AudioMix does not linger; do not restrict active media playback.",
            })
            continue

        if has_config and any_ign:
            if has_mcast_lock:
                actionable_adb.append({
                    "package": pkg,
                    "friendly": friendly,
                    "score": 120.0 + screen_off_mah,
                    "evidence": f"Already AppOps-restricted, but holding active Wi-Fi Multicast Lock ({locks[0].get('tag', 'multicast')})",
                    "config_state": f"bg_ign={bg_ign}, any_ign={any_ign}, bucket={bucket_label}",
                    "adb_commands": [f"adb shell am force-stop {pkg}"],
                    "tradeoff": "Releases the lingering Wi-Fi multicast lock immediately; local discovery resumes next time the app opens.",
                })
            else:
                already_restricted.append({
                    "package": pkg,
                    "friendly": friendly,
                    "screen_off_mah": screen_off_mah,
                    "bucket": bucket_label,
                })
            continue

        if total_mah >= 10.0 and effective_idle_mah < 1.5 and wl_total_s < 180.0 and not has_mcast_lock:
            foreground_only.append({"package": pkg, "friendly": friendly, "total_mah": total_mah, "screen_off_mah": effective_idle_mah})
            continue

        is_cached_radio_tail = (
            total_mah > 0.0
            and (cached_mah / total_mah) >= 0.85
            and wl_total_s < 30.0
            and cpu_mah < 0.5
            and not has_mcast_lock
        )
        if is_cached_radio_tail and effective_idle_mah >= 3.0:
            cached_radio_tail.append({
                "package": pkg,
                "friendly": friendly,
                "screen_off_mah": round(effective_idle_mah, 1),
                "cached_pct": round((cached_mah / total_mah) * 100.0, 0),
                "mobile_radio_mah": round(mobile_radio_mah, 1),
                "config_state": f"bg_ign={bg_ign}, any_ign={any_ign}, bucket={bucket_label}" if has_config else "config unknown",
            })
            continue

        # Evaluate actionable ADB restriction criteria
        has_long_idle_wl = wl_total_s >= 180.0 and (fg_mah < 2.0 or effective_idle_mah >= 1.5)
        has_idle_mah = effective_idle_mah >= 3.0 and (total_mah <= 0.0 or (effective_idle_mah / total_mah) >= 0.35)
        if has_mcast_lock or has_long_idle_wl or has_idle_mah:
            cmds: List[str] = []
            if not bg_ign and not any_ign:
                cmds.append(f"adb shell cmd appops set {pkg} RUN_IN_BACKGROUND ignore")
            if not any_ign:
                cmds.append(f"adb shell cmd appops set {pkg} RUN_ANY_IN_BACKGROUND ignore")
            if has_mcast_lock:
                cmds.append(f"adb shell am force-stop {pkg}")

            ev_parts: List[str] = []
            if wl_total_s >= 180.0:
                short_tag = top_wl_tag.split("/")[-1] if "/" in top_wl_tag else top_wl_tag
                ev_parts.append(f"wakelock {_fmt_duration_short(wl_total_s)} ({short_tag or 'partial'})")
            if has_mcast_lock:
                ev_parts.append(f"active Wi-Fi multicast lock ({locks[0].get('tag', 'mDNS')})")
            if effective_idle_mah >= 1.5:
                ev_parts.append(f"{effective_idle_mah:.1f} mAh screen-off (fg={fg_mah:.1f})")

            score = (120.0 if has_mcast_lock else 0.0) + (wl_total_s / 30.0) + (effective_idle_mah * 2.0)
            actionable_adb.append({
                "package": pkg,
                "friendly": friendly,
                "score": round(score, 1),
                "evidence": ", ".join(ev_parts),
                "config_state": f"bg_ign={bg_ign}, any_ign={any_ign}, bucket={bucket_label}" if has_config else "config unknown",
                "adb_commands": cmds,
                "tradeoff": "Stops background jobs/locks while app is idle; foreground usage remains normal.",
            })

    actionable_adb.sort(key=lambda x: x["score"], reverse=True)
    cached_radio_tail.sort(key=lambda x: x["screen_off_mah"], reverse=True)

    # Temporal burst segmentation
    burst_analysis = segment_temporal_bursts(st.get("timeline_rollups"), window_start=window_start, window_end=window_end)

    # Network & diminishing-returns assessment
    wlan_rx = mc_for.get("wlan_wake_reasons") or {}
    dhd_delta = mc_for.get("dhd_rx_wake_delta") or {}
    total_rx = int(wlan_rx.get("total_rx_data_wake") or 0)
    bcast_pct = float(wlan_rx.get("broadcast_multicast_pct") or 0.0)
    bcast_total = int(wlan_rx.get("rx_broadcast") or 0) + int(wlan_rx.get("rx_multicast") or 0)
    dur_hrs = float((kpis or {}).get("duration_hrs") or burst_analysis.get("bucket_hours") or 24.0)
    bcast_per_hr = round(bcast_total / max(1.0, dur_hrs), 1)
    win_wifi_rate = float((rollup_summary or {}).get("wifi_wakeups_per_hr") or 0.0)

    if total_rx >= 500 and bcast_pct < 15.0:
        network_assessment = {
            "lan_broadcast_verdict": "LOW_YIELD",
            "broadcast_multicast_pct": bcast_pct,
            "bcast_per_hr": bcast_per_hr,
            "note": (
                f"Since-boot LAN broadcast/multicast share is only {bcast_pct}% ({bcast_total:,} wakes, ~{bcast_per_hr}/hr -> < 0.05%/hr max savings). "
                "Do NOT prioritize moving IoT devices to Guest Wi-Fi as Action #1."
            ),
        }
    elif int(dhd_delta.get("delta_total") or 0) >= 50 and float(dhd_delta.get("delta_unicast_pct") or 0.0) >= 80.0:
        network_assessment = {
            "lan_broadcast_verdict": "UNICAST_DOMINATED",
            "broadcast_multicast_pct": bcast_pct,
            "bcast_per_hr": bcast_per_hr,
            "note": (
                f"Recent WLAN RX wakes were {dhd_delta.get('delta_unicast_pct', 0.0)}% unicast "
                "(remote TCP / Wireless ADB / push sockets rather than LAN broadcasts)."
            ),
        }
    elif bcast_pct >= 30.0 and win_wifi_rate >= 100.0:
        network_assessment = {
            "lan_broadcast_verdict": "HIGH_BROADCAST",
            "broadcast_multicast_pct": bcast_pct,
            "bcast_per_hr": bcast_per_hr,
            "note": f"LAN broadcast/multicast share is high ({bcast_pct}%) with {win_wifi_rate:.0f} Wi-Fi wakes/hr; isolating noisy IoT devices on Guest Wi-Fi is worthwhile.",
        }
    else:
        network_assessment = {
            "lan_broadcast_verdict": "LOW_BASELINE",
            "broadcast_multicast_pct": bcast_pct,
            "bcast_per_hr": bcast_per_hr,
            "note": f"Wi-Fi wake rate is low ({win_wifi_rate:.1f}/hr); no major LAN broadcast bottleneck in this window.",
        }

    # Physical standby floor estimator (prefers night window if available)
    ref_kpis = night_kpis or kpis or {}
    ref_rollup = night_rollup or rollup_summary or {}
    cell_off_pct = float(ref_rollup.get("cellular_off_pct") or 0.0)
    both_off_pct = float(ref_rollup.get("both_radios_off_pct") or 0.0)
    if both_off_pct >= 50.0:
        est_floor = 0.20
        floor_parts = ["offline Airplane Mode"]
    elif cell_off_pct >= 50.0:
        est_floor = 0.35
        floor_parts = ["single-radio Wi-Fi"]
    else:
        est_floor = 0.55
        floor_parts = ["dual-radio Wi-Fi + Cellular ON"]

    night_bt_rate = 0.0
    if night_rollup is not None:
        n_seg = segment_temporal_bursts(st.get("timeline_rollups"))
        # Estimate BT offload rate across night or full buckets
        if n_seg["bucket_hours"] > 0:
            night_bt_rate = n_seg["total_bt_wakes"] / n_seg["bucket_hours"]
    if night_bt_rate >= 30.0:
        est_floor += 0.20
        floor_parts.append(f"BLE accessory offload (~{night_bt_rate:.0f}/hr)")
    if pinned_protected:
        est_floor += 0.10
        floor_parts.append("pinned Doze-whitelisted tracker")
    est_floor = round(est_floor, 2)

    observed_night_rate = float(
        ref_kpis.get("screen_off_rate_per_hr")
        if ref_kpis.get("screen_off_rate_per_hr") is not None
        else (ref_kpis.get("rate_per_hr") or 0.0)
    )
    if observed_night_rate <= 0.0:
        floor_status = "INSUFFICIENT_DATA"
        floor_note = "Insufficient discharge data to estimate hardware floor."
    elif observed_night_rate <= est_floor + 0.18:
        floor_status = "NEAR_PHYSICAL_FLOOR"
        floor_note = (
            f"Overnight screen-off rate ({observed_night_rate:.2f}%/hr) is already near the realistic ~{est_floor:.2f}%/hr "
            f"physical floor ({' + '.join(floor_parts)}). Focus on daytime idle culprits above rather than chasing overnight micro-tweaks."
        )
    elif observed_night_rate <= est_floor + 0.55:
        floor_status = "MODERATE_HEADROOM"
        floor_note = (
            f"Overnight screen-off rate ({observed_night_rate:.2f}%/hr) has moderate room (~{observed_night_rate - est_floor:.2f}%/hr) "
            f"above the ~{est_floor:.2f}%/hr hardware floor ({' + '.join(floor_parts)})."
        )
    else:
        floor_status = "ELEVATED_LEAK"
        floor_note = (
            f"Overnight screen-off rate ({observed_night_rate:.2f}%/hr) is significantly above the ~{est_floor:.2f}%/hr "
            f"hardware floor ({' + '.join(floor_parts)})."
        )

    return {
        "scope": scope,
        "burst_analysis": burst_analysis,
        "network_assessment": network_assessment,
        "baseline_verdict": {
            "status": floor_status,
            "observed_rate_per_hr": round(observed_night_rate, 2),
            "estimated_floor_per_hr": est_floor,
            "note": floor_note,
        },
        "actionable_adb": actionable_adb[:6],
        "actionable_settings_only": actionable_settings_only[:4],
        "cached_radio_tail": cached_radio_tail[:4],
        "already_restricted": already_restricted[:10],
        "pinned_protected": pinned_protected,
        "foreground_only": foreground_only[:6],
    }


def format_opportunity_ledger_for_llm(ledger: Dict[str, Any], max_chars: int = 3800) -> str:
    """Format the pre-verified Opportunity Ledger as a crisp, token-economical LLM block."""
    if not ledger:
        return ""
    lines: List[str] = ["=== 🎯 DETERMINISTIC FORENSIC OPPORTUNITY LEDGER (Pre-Verified Against Config & Brain) ==="]

    burst_line = (ledger.get("burst_analysis") or {}).get("summary_line")
    if burst_line:
        lines.append(f"• Temporal Wake Pattern: {burst_line}")

    bver = ledger.get("baseline_verdict") or {}
    if bver.get("note"):
        lines.append(f"• Physical Standby Floor [{bver.get('status')}]: {bver['note']}")

    net = ledger.get("network_assessment") or {}
    if net.get("note"):
        lines.append(f"• LAN / Broadcast Impact [{net.get('lan_broadcast_verdict')}]: {net['note']}")

    adb_items = ledger.get("actionable_adb") or []
    if adb_items:
        lines.append("• Verified Actionable ADB Targets (NOT yet restricted in this bugreport):")
        for item in adb_items[:4]:
            cmds_s = " && ".join(item.get("adb_commands") or [])
            lines.append(
                f"  - {item['friendly']} ({item['package']}): {item['evidence']} | {item['config_state']}\n"
                f"    Cmd: `{cmds_s}`"
            )
    else:
        lines.append("• Verified Actionable ADB Targets: NONE (no unrestricted idle/multicast culprits found).")

    set_items = ledger.get("actionable_settings_only") or []
    if set_items:
        lines.append("• Verified Non-ADB Settings / Usage Levers:")
        for item in set_items[:4]:
            lines.append(f"  - {item['friendly']} ({item['package']}): {item['reason']} -> {item['recommendation']}")

    cached_tail = ledger.get("cached_radio_tail") or []
    if cached_tail:
        lines.append(
            "• Cached-Only Radio Tail (LOW PRIORITY - passive cellular modem tail while cached, NOT an active CPU/wakelock leak; optionally toggle Background Data OFF in Settings if unused, do NOT prioritize ahead of active wakelock culprits or restrict navigation/calling apps): "
            + ", ".join(
                f"{c['friendly']} ({c['package']}: {c['screen_off_mah']:.1f} mAh, {int(c['cached_pct'])}% cached)"
                for c in cached_tail[:3]
            )
        )

    already = ledger.get("already_restricted") or []
    if already:
        lines.append(
            "• Already Fully Restricted (DO NOT recommend AppOps again): "
            + ", ".join(f"{a['friendly']} ({a['package']})" for a in already[:8])
        )

    pinned = ledger.get("pinned_protected") or []
    if pinned:
        lines.append(
            "• Pinned Protected Apps (NEVER AppOps-restrict): "
            + "; ".join(f"{p['friendly']} [{p['note']}]" for p in pinned[:5])
        )

    out = "\n".join(lines)
    if len(out) > max_chars:
        out = out[: max_chars - 24].rstrip() + "\n... (ledger truncated)"
    return out
