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

_CORE_EMAIL_CLIENTS: Set[str] = {
    "com.google.android.gm",
    "com.microsoft.office.outlook",
    "com.fsck.k9",
    "net.thunderbird.android",
    "ch.protonmail.android",
    "me.proton.android.mail",
    "com.samsung.android.email.provider",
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


def _aggregate_partial_wakelocks(st: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Aggregate partial wakelock durations and metadata keyed by package."""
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
    return wl_by_pkg


def compute_same_cycle_deltas(
    report: Dict[str, Any],
    prev_report: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Compute incremental per-app and wakelock deltas when Android did not reset stats between captures.

    Android only resets ``Statistics since last charge`` when a charge crosses its full-charge threshold.
    Two bugreports with the exact same ``stats_cycle.start_clock_time`` and increasing ``time_on_battery_ms``
    share cumulative counters; subtracting ``prev_report`` reveals true incremental activity in the new span.
    """
    if not report or not prev_report:
        return None
    if report.get("id") and prev_report.get("id") and report.get("id") == prev_report.get("id"):
        return None

    st_curr = report.get("structured_telemetry") or {}
    st_prev = prev_report.get("structured_telemetry") or {}
    sc_curr = st_curr.get("stats_cycle") or {}
    sc_prev = st_prev.get("stats_cycle") or {}

    clk_curr = str(sc_curr.get("start_clock_time") or "").strip()
    clk_prev = str(sc_prev.get("start_clock_time") or "").strip()
    if not clk_curr or clk_curr != clk_prev:
        return None

    ms_curr = int(sc_curr.get("time_on_battery_ms") or 0)
    ms_prev = int(sc_prev.get("time_on_battery_ms") or 0)
    # Require at least 5 minutes of new battery-cycle progression
    if ms_curr <= 0 or ms_prev <= 0 or (ms_curr - ms_prev) < 300_000:
        return None

    curr_apps = {(a.get("package") or a.get("uid") or "").strip(): a for a in (st_curr.get("apps") or []) if (a.get("package") or a.get("uid"))}
    prev_apps = {(a.get("package") or a.get("uid") or "").strip(): a for a in (st_prev.get("apps") or []) if (a.get("package") or a.get("uid"))}
    curr_wl = _aggregate_partial_wakelocks(st_curr)
    prev_wl = _aggregate_partial_wakelocks(st_prev)

    app_deltas: Dict[str, Dict[str, float]] = {}
    zero_growth_carryover: List[Dict[str, Any]] = []
    top_deltas: List[Dict[str, Any]] = []
    gms_gnss_delta_s = 0.0
    gms_mr_delta_mah = 0.0
    gms_scr_off_delta_mah = 0.0

    all_pkgs = set(curr_apps.keys()) | set(curr_wl.keys())
    for pkg in all_pkgs:
        ca = curr_apps.get(pkg) or {}
        pa = prev_apps.get(pkg) or {}
        cw = curr_wl.get(pkg) or {}
        pw = prev_wl.get(pkg) or {}
        friendly = str(ca.get("friendly") or cw.get("friendly") or pkg)

        c_tot = float(ca.get("total_mah") or 0.0)
        p_tot = float(pa.get("total_mah") or 0.0)
        c_scr = float(ca.get("screen_off_mah") or 0.0)
        p_scr = float(pa.get("screen_off_mah") or 0.0)
        c_cached = float(ca.get("cached_mah") or 0.0)
        p_cached = float(pa.get("cached_mah") or 0.0)
        c_fg = float(ca.get("fg_mah") or 0.0)
        p_fg = float(pa.get("fg_mah") or 0.0)
        c_fgs = float(ca.get("fgs_mah") or 0.0)
        p_fgs = float(pa.get("fgs_mah") or 0.0)

        cbd = ca.get("screen_off_breakdown") or {}
        pbd = pa.get("screen_off_breakdown") or {}
        d_cam = max(0.0, float(cbd.get("camera") or 0.0) - float(pbd.get("camera") or 0.0))
        d_cpu = max(0.0, float(cbd.get("cpu") or 0.0) - float(pbd.get("cpu") or 0.0))
        d_mr = max(0.0, float(cbd.get("mobile_radio") or 0.0) - float(pbd.get("mobile_radio") or 0.0))
        d_gnss_mah = max(0.0, float(cbd.get("gnss") or 0.0) - float(pbd.get("gnss") or 0.0))
        d_gnss_s = max(
            0.0,
            _parse_duration_seconds(cbd.get("gnss_duration"))
            - _parse_duration_seconds(pbd.get("gnss_duration")),
        )

        c_wl_s = float(cw.get("wl_total_s") or 0.0)
        p_wl_s = float(pw.get("wl_total_s") or 0.0)
        d_tot = max(0.0, c_tot - p_tot)
        d_scr = max(0.0, c_scr - p_scr)
        d_wl_s = max(0.0, c_wl_s - p_wl_s)
        d_cached = max(0.0, c_cached - p_cached)
        d_fg = max(0.0, c_fg - p_fg)
        d_fgs = max(0.0, c_fgs - p_fgs)

        app_deltas[pkg] = {
            "total_mah": round(d_tot, 3),
            "screen_off_mah": round(d_scr, 3),
            "cached_mah": round(d_cached, 3),
            "fg_mah": round(d_fg, 3),
            "fgs_mah": round(d_fgs, 3),
            "camera_mah": round(d_cam, 3),
            "cpu_mah": round(d_cpu, 3),
            "mobile_radio_mah": round(d_mr, 3),
            "gnss_mah": round(d_gnss_mah, 3),
            "gnss_s": round(d_gnss_s, 3),
            "wl_s": round(d_wl_s, 3),
        }

        if pkg == "com.google.android.gms" or pkg.startswith("com.google.android.gms."):
            gms_gnss_delta_s += d_gnss_s
            gms_mr_delta_mah += d_mr
            gms_scr_off_delta_mah += d_scr

        uid = str(ca.get("uid") or "")
        c_cam = float(cbd.get("camera") or 0.0)
        if not _is_system_uid(pkg, uid):
            if (
                ((c_wl_s >= 180.0 or c_scr >= 10.0) and d_wl_s < 15.0 and max(0.0, d_scr - d_cam) < 1.5 and d_cam < 1.0)
                or (c_wl_s >= 600.0 and d_wl_s < 5.0 and max(0.0, d_scr - d_cam) < 5.0)
                or (c_cam >= 10.0 and d_cam < 5.0 and d_wl_s < 15.0 and max(0.0, d_scr - d_cam) < 1.5)
            ):
                reason_tag = cw.get("top_wl_tag") or ("camera" if c_cam >= 10.0 else "carry-over")
                if "/" in str(reason_tag):
                    reason_tag = str(reason_tag).split("/")[-1]
                zero_growth_carryover.append({
                    "package": pkg,
                    "friendly": friendly,
                    "tag": reason_tag,
                    "cum_wl_s": round(c_wl_s, 1),
                    "cum_scr_mah": round(c_scr, 1),
                    "delta_wl_s": round(d_wl_s, 1),
                    "delta_scr_mah": round(d_scr, 2),
                })
            elif max(0.0, d_scr - d_cam) >= 5.0 or d_wl_s >= 120.0:
                top_deltas.append({
                    "package": pkg,
                    "friendly": friendly,
                    "delta_scr_mah": round(max(0.0, d_scr - d_cam), 1),
                    "delta_wl_s": round(d_wl_s, 1),
                })

    zero_growth_carryover.sort(key=lambda x: (x["cum_scr_mah"], x["cum_wl_s"]), reverse=True)
    top_deltas.sort(key=lambda x: (x["delta_scr_mah"], x["delta_wl_s"]), reverse=True)

    return {
        "prev_report_id": prev_report.get("id"),
        "start_clock_time": clk_curr,
        "prev_cycle_hrs": round(ms_prev / 3_600_000.0, 1),
        "curr_cycle_hrs": round(ms_curr / 3_600_000.0, 1),
        "delta_hrs": round((ms_curr - ms_prev) / 3_600_000.0, 1),
        "app_deltas": app_deltas,
        "zero_growth_carryover": zero_growth_carryover[:5],
        "top_deltas": top_deltas[:5],
        "gms_gnss_delta_s": round(gms_gnss_delta_s, 2),
        "gms_mr_delta_mah": round(gms_mr_delta_mah, 1),
        "gms_scr_off_delta_mah": round(gms_scr_off_delta_mah, 1),
    }


def _is_fmd_offline_already_disabled(active_memories: Optional[List[Dict[str, Any]]]) -> bool:
    """Return True when active Brain memory already confirms Find My Device offline network is off."""
    for mem in active_memories or []:
        if not isinstance(mem, dict):
            continue
        ek = str(mem.get("entity_key") or "").lower()
        sm = str(mem.get("summary") or "").lower()
        combined = f"{ek} {sm}"
        if ("find_my_device" in combined or "find my device" in combined) and (
            "without network" in combined or "disabled" in combined or " off" in combined
        ):
            return True
    return False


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
    previous_report: Optional[Dict[str, Any]] = None,
    active_memories: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Cross-join telemetry tables against config_snapshot & Brain rules into verified opportunities."""
    st = report.get("structured_telemetry") or {}
    cfg = report.get("config_snapshot") or {}
    appops_cfg = cfg.get("appops") or {}
    bg_ign_set = set(appops_cfg.get("run_in_background_ignore") or [])
    any_ign_set = set(appops_cfg.get("run_any_in_background_ignore") or [])
    doze_wl_set = set(cfg.get("doze_whitelist") or []) | set((cfg.get("doze") or {}).get("whitelist_user_apps") or [])
    buckets_cfg = cfg.get("standby_buckets") or {}
    has_config = bool(cfg)

    protected_set = {p.strip() for p in (protected_packages or []) if isinstance(p, str) and p.strip()}
    cycle_delta = compute_same_cycle_deltas(report, previous_report)
    delta_map = (cycle_delta or {}).get("app_deltas") or {}

    # Index apps by package
    apps_by_pkg: Dict[str, Dict[str, Any]] = {}
    for a in (st.get("apps") or []):
        pkg = (a.get("package") or a.get("uid") or "").strip()
        if not pkg:
            continue
        apps_by_pkg[pkg] = a

    # Aggregate partial wakelocks by package
    wl_by_pkg = _aggregate_partial_wakelocks(st)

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

    active_pinned_drain_mah = 0.0
    active_pinned_wl_s = 0.0

    for pkg in sorted(candidates):
        app = apps_by_pkg.get(pkg) or {}
        winfo = wl_by_pkg.get(pkg) or {}
        locks = locks_by_pkg.get(pkg) or []
        uid = str(app.get("uid") or "")
        friendly = str(app.get("friendly") or winfo.get("friendly") or (locks[0].get("friendly") if locks else "") or pkg)

        cum_total_mah = float(app.get("total_mah") or 0.0)
        cum_fg_mah = float(app.get("fg_mah") or 0.0)
        cum_fgs_mah = float(app.get("fgs_mah") or 0.0)
        cum_screen_off_mah = float(app.get("screen_off_mah") or 0.0)
        scr_bd = app.get("screen_off_breakdown") or {}
        cum_cached_mah = float(app.get("cached_mah") or 0.0)
        cum_camera_mah = float(scr_bd.get("camera") or 0.0)
        cum_cpu_mah = float(scr_bd.get("cpu") or 0.0)
        cum_mr_mah = float(scr_bd.get("mobile_radio") or 0.0)
        cum_wl_total_s = float(winfo.get("wl_total_s") or 0.0)

        d_entry = delta_map.get(pkg) if cycle_delta else None
        if cycle_delta is not None:
            total_mah = float((d_entry or {}).get("total_mah") or 0.0)
            fg_mah = float((d_entry or {}).get("fg_mah") or 0.0)
            fgs_mah = float((d_entry or {}).get("fgs_mah") or 0.0)
            screen_off_mah = float((d_entry or {}).get("screen_off_mah") or 0.0)
            cached_mah = float((d_entry or {}).get("cached_mah") or 0.0)
            camera_mah = float((d_entry or {}).get("camera_mah") or 0.0)
            cpu_mah = float((d_entry or {}).get("cpu_mah") or 0.0)
            mobile_radio_mah = float((d_entry or {}).get("mobile_radio_mah") or 0.0)
            wl_total_s = float((d_entry or {}).get("wl_s") or 0.0)
        else:
            total_mah = cum_total_mah
            fg_mah = cum_fg_mah
            fgs_mah = cum_fgs_mah
            screen_off_mah = cum_screen_off_mah
            cached_mah = cum_cached_mah
            camera_mah = cum_camera_mah
            cpu_mah = cum_cpu_mah
            mobile_radio_mah = cum_mr_mah
            wl_total_s = cum_wl_total_s

        effective_idle_mah = max(0.0, screen_off_mah - camera_mah)
        top_wl_tag = winfo.get("top_wl_tag") or ""
        top_wl_dur = _fmt_duration_short(wl_total_s) if cycle_delta else (winfo.get("top_wl_dur_str") or _fmt_duration_short(wl_total_s))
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
            mr_mah = mobile_radio_mah
            gnss_mah = float((d_entry or {}).get("gnss_mah") if cycle_delta else (scr_bd.get("gnss") or 0.0))
            gnss_dur = (
                _fmt_duration_short(float((d_entry or {}).get("gnss_s") or 0.0))
                if cycle_delta
                else (scr_bd.get("gnss_duration") or "")
            )
            fmd_done = _is_fmd_offline_already_disabled(active_memories)
            # Only surface a GMS settings lever when GNSS, mobile-radio screen-off, or multicast lock is genuinely elevated.
            if gnss_mah >= 1.0 or screen_off_mah >= 45.0 or has_mcast_lock:
                delta_prefix = "delta " if cycle_delta else ""
                reason_parts = [f"{screen_off_mah:.1f} mAh {delta_prefix}screen-off"]
                if mr_mah >= 5.0:
                    reason_parts.append(f"{mr_mah:.1f} mAh mobile radio")
                if gnss_mah >= 1.0:
                    reason_parts.append(f"{gnss_mah:.1f} mAh GNSS" + (f" ({gnss_dur})" if gnss_dur else ""))
                if has_mcast_lock:
                    reason_parts.append(f"holding mDNS multicast lock ({locks[0].get('tag', 'mDNS')})")

                rec_parts: List[str] = []
                if not fmd_done:
                    rec_parts.append(
                        "Optionally set Settings > Google > All services > Find My Device > Find your offline devices to 'Without network'"
                    )
                if gnss_mah >= 1.0 or mr_mah >= 25.0:
                    rec_parts.append(
                        "review Google Location Accuracy if background mobile-radio/GNSS polling is higher than needed"
                    )
                if has_mcast_lock and not rec_parts:
                    rec_parts.append(
                        "mDNS/Cast multicast lock is standard GMS discovery; do not force-stop GMS"
                    )

                if rec_parts:
                    rec_text = "NEVER AppOps-restrict or force-stop GMS. " + "; ".join(rec_parts) + "."
                    actionable_settings_only.append({
                        "package": pkg,
                        "friendly": friendly,
                        "reason": ", ".join(reason_parts),
                        "recommendation": rec_text,
                    })
            continue

        if pkg in protected_set:
            active_pinned_drain_mah += effective_idle_mah
            active_pinned_wl_s += wl_total_s
            wl_note = f", +{_fmt_duration_short(wl_total_s)} wl" if wl_total_s >= 60.0 else ""
            note = (
                f"{total_mah:.1f} mAh delta / {screen_off_mah:.1f} mAh screen-off{wl_note}, DozeWL={doze_wl}"
                if cycle_delta
                else f"{cum_total_mah:.1f} mAh total / {cum_screen_off_mah:.1f} mAh screen-off{wl_note}, DozeWL={doze_wl}"
            )
            advice = (
                "Protected by pinned monitoring rule (never restrict via AppOps/Settings). "
                + (
                    "If you want to trim idle drain, widen stationary polling intervals inside the app's own settings."
                    if effective_idle_mah >= 25.0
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

        if pkg in _CORE_MESSENGERS and effective_idle_mah < 10.0:
            continue

        # Media playback sessions (AudioMix wakelock >= 30m in effective span)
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
                    "score": 120.0 + cum_screen_off_mah,
                    "evidence": f"Already AppOps-restricted, but holding active Wi-Fi Multicast Lock ({locks[0].get('tag', 'multicast')})",
                    "config_state": f"bg_ign={bg_ign}, any_ign={any_ign}, bucket={bucket_label}",
                    "adb_commands": [f"adb shell am force-stop {pkg}"],
                    "tradeoff": "Releases the lingering Wi-Fi multicast lock immediately; local discovery resumes next time the app opens.",
                })
            else:
                already_restricted.append({
                    "package": pkg,
                    "friendly": friendly,
                    "screen_off_mah": cum_screen_off_mah,
                    "bucket": bucket_label,
                })
            continue

        if total_mah >= 10.0 and effective_idle_mah < 1.5 and wl_total_s < 180.0 and not has_mcast_lock:
            foreground_only.append({"package": pkg, "friendly": friendly, "total_mah": total_mah, "screen_off_mah": effective_idle_mah})
            continue

        is_cached_radio_tail = (
            total_mah > 0.0
            and (cached_mah / total_mah) >= 0.80
            and wl_total_s < 90.0
            and cpu_mah < 0.75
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

        if pkg in _CORE_EMAIL_CLIENTS and not has_mcast_lock and wl_total_s < 300.0:
            if effective_idle_mah >= 5.0:
                actionable_settings_only.append({
                    "package": pkg,
                    "friendly": friendly,
                    "reason": f"{effective_idle_mah:.1f} mAh screen-off ({mobile_radio_mah:.1f} mAh mobile radio), push email client",
                    "recommendation": (
                        "Avoid AppOps RUN_IN_BACKGROUND ignore if you rely on timely push email; "
                        "optionally trim synced folders/labels or attachment auto-download inside the app's own settings."
                    ),
                })
            continue

        # Evaluate actionable ADB restriction criteria (exclude trivial sub-noise widgets/syncs)
        has_long_idle_wl = wl_total_s >= 300.0 or (wl_total_s >= 180.0 and effective_idle_mah >= 2.5)
        has_idle_mah = effective_idle_mah >= 5.0 and (total_mah <= 0.0 or (effective_idle_mah / total_mah) >= 0.35)
        if has_mcast_lock or has_long_idle_wl or has_idle_mah:
            cmds: List[str] = []
            if not bg_ign and not any_ign:
                cmds.append(f"adb shell cmd appops set {pkg} RUN_IN_BACKGROUND ignore")
            if not any_ign:
                cmds.append(f"adb shell cmd appops set {pkg} RUN_ANY_IN_BACKGROUND ignore")
            if has_mcast_lock:
                cmds.append(f"adb shell am force-stop {pkg}")

            ev_parts: List[str] = []
            delta_lbl = "delta " if cycle_delta else ""
            if wl_total_s >= 180.0:
                short_tag = top_wl_tag.split("/")[-1] if "/" in top_wl_tag else top_wl_tag
                ev_parts.append(f"{delta_lbl}wakelock {_fmt_duration_short(wl_total_s)} ({short_tag or 'partial'})")
            if has_mcast_lock:
                ev_parts.append(f"active Wi-Fi multicast lock ({locks[0].get('tag', 'mDNS')})")
            if effective_idle_mah >= 1.5:
                ev_parts.append(f"{effective_idle_mah:.1f} mAh {delta_lbl}screen-off (fg={fg_mah:.1f})")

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
    if active_pinned_drain_mah >= 10.0 or active_pinned_wl_s >= 60.0:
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
            f"Overnight screen-off rate ({observed_night_rate:.2f}%/hr) is already near or below the realistic ~{est_floor:.2f}%/hr "
            f"physical floor ({' + '.join(floor_parts)}). Focus only on genuine daytime/unrestricted culprits rather than chasing overnight micro-tweaks."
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

    if floor_status == "NEAR_PHYSICAL_FLOOR" and not actionable_adb:
        opt_verdict = {
            "status": "BASELINE_OPTIMAL_STOP",
            "note": (
                "Standby drain is already near the physical floor and NO high-yield unrestricted ADB culprits remain. "
                "Explicitly tell the user that NO further ADB/AppOps restrictions are needed (diminishing returns) and omit filler CLI commands."
            ),
        }
    elif actionable_adb:
        opt_verdict = {
            "status": "ACTIONABLE_TARGETS_FOUND",
            "note": f"{len(actionable_adb)} verified unrestricted ADB target(s) remain.",
        }
    else:
        opt_verdict = {
            "status": "SETTINGS_OR_HABIT_ONLY",
            "note": "No unrestricted ADB culprits remain; only optional Settings or usage adjustments apply.",
        }

    return {
        "scope": scope,
        "cycle_delta": cycle_delta,
        "burst_analysis": burst_analysis,
        "network_assessment": network_assessment,
        "baseline_verdict": {
            "status": floor_status,
            "observed_rate_per_hr": round(observed_night_rate, 2),
            "estimated_floor_per_hr": est_floor,
            "note": floor_note,
        },
        "optimization_verdict": opt_verdict,
        "actionable_adb": actionable_adb[:6],
        "actionable_settings_only": actionable_settings_only[:4],
        "cached_radio_tail": cached_radio_tail[:4],
        "already_restricted": already_restricted[:10],
        "pinned_protected": pinned_protected,
        "foreground_only": foreground_only[:6],
    }


def format_opportunity_ledger_for_llm(ledger: Dict[str, Any], max_chars: int = 4400) -> str:
    """Format the pre-verified Opportunity Ledger as a crisp, token-economical LLM block."""
    if not ledger:
        return ""
    lines: List[str] = ["=== 🎯 DETERMINISTIC FORENSIC OPPORTUNITY LEDGER (Pre-Verified Against Config & Brain) ==="]

    cdelta = ledger.get("cycle_delta")
    if cdelta:
        prev_id = cdelta.get("prev_report_id")
        prev_lbl = f"R#{prev_id}=" if prev_id else "prev="
        parts = [
            f"Unreset cycle since {cdelta['start_clock_time']} ({prev_lbl}{cdelta['prev_cycle_hrs']}h -> now {cdelta['curr_cycle_hrs']}h, +{cdelta['delta_hrs']}h new delta)"
        ]
        carry = cdelta.get("zero_growth_carryover") or []
        if carry:
            carry_s = ", ".join(
                f"{c['friendly']} (+0s/{c['tag']}, cum {_fmt_duration_short(c['cum_wl_s']) if c['cum_wl_s'] >= 60 else str(c['cum_scr_mah']) + 'mAh'})"
                for c in carry[:4]
            )
            parts.append(f"Zero-growth carry-over (DO NOT blame on this period): {carry_s}")
        tdeltas = cdelta.get("top_deltas") or []
        if tdeltas:
            td_s = ", ".join(
                f"{d['friendly']} (+{d['delta_scr_mah']:.1f}mAh"
                + (f", +{_fmt_duration_short(d['delta_wl_s'])} wl" if d["delta_wl_s"] >= 60 else "")
                + ")"
                for d in tdeltas[:4]
            )
            parts.append(f"Top true new deltas: {td_s}")
        if cdelta.get("gms_gnss_delta_s") is not None:
            parts.append(
                f"GMS delta: +{cdelta.get('gms_scr_off_delta_mah', 0.0):.1f}mAh screen-off "
                f"(+{cdelta['gms_gnss_delta_s']:.1f}s GNSS, +{cdelta.get('gms_mr_delta_mah', 0.0):.1f}mAh mobile radio)"
            )
        lines.append("• Same-Cycle Carry-Over Check: " + " | ".join(parts) + ".")

    burst_line = (ledger.get("burst_analysis") or {}).get("summary_line")
    if burst_line:
        lines.append(f"• Temporal Wake Pattern: {burst_line}")

    bver = ledger.get("baseline_verdict") or {}
    if bver.get("note"):
        lines.append(f"• Physical Standby Floor [{bver.get('status')}]: {bver['note']}")

    over = ledger.get("optimization_verdict") or {}
    if over.get("status") == "BASELINE_OPTIMAL_STOP":
        lines.append(f"• Optimization Verdict [BASELINE_OPTIMAL_STOP]: {over['note']}")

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


_CONFLICT_ACTION_KEYWORDS: Tuple[str, ...] = (
    "allow only while using",
    "restrict",
    "ignore",
    "disable",
    "reduce",
    "polling",
    "force-stop",
    "force stop",
    "location permission",
    "background usage",
)


def _extract_pinned_monitoring_packages(active_memories: Optional[List[Dict[str, Any]]]) -> List[str]:
    """Extract unique Android package names protected by pinned monitoring_rule memories."""
    pkgs: List[str] = []
    seen: Set[str] = set()
    for m in active_memories or []:
        if not isinstance(m, dict):
            continue
        if (m.get("category") or "").strip().lower() != "monitoring_rule":
            continue
        if not m.get("pinned"):
            continue
        ek = str(m.get("entity_key") or "").strip()
        cand_pkgs: List[str] = []
        if ek.startswith("pkg:"):
            p = ek[4:].strip()
            if p:
                cand_pkgs.append(p)
        else:
            for found in re.findall(r"\b[a-z][a-z0-9_]*(?:\.[a-z0-9_]+){2,}\b", str(m.get("summary") or "")):
                cand_pkgs.append(found)
        for p in cand_pkgs:
            pl = p.lower()
            if pl not in seen:
                seen.add(pl)
                pkgs.append(p)
    return pkgs


def _safe_scope_metrics(rep: Optional[Dict[str, Any]], scope: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Return (kpis, forensics) for a report scope, accepting pre-attached dicts or calling telemetry_service."""
    if not rep or not isinstance(rep, dict):
        return {}, {}
    pre_k = rep.get(f"{scope}_kpis")
    pre_f = rep.get(f"{scope}_forensics")
    if isinstance(pre_k, dict) or isinstance(pre_f, dict):
        return (pre_k if isinstance(pre_k, dict) else {}), (pre_f if isinstance(pre_f, dict) else {})
    try:
        import telemetry_service as _ts
        payload = _ts.build_telemetry_payload(rep, scope=scope)
        return payload.get("kpis") or {}, payload.get("window_forensics") or {}
    except Exception:
        return {}, {}


def _pick_night_rate(kpis: Dict[str, Any]) -> Optional[float]:
    for key in ("screen_off_rate_per_hr", "rate_per_hr"):
        val = kpis.get(key)
        if val is not None:
            try:
                f = float(val)
                if f > 0.0:
                    return f
            except (TypeError, ValueError):
                continue
    return None


def _median(vals: List[float]) -> Optional[float]:
    if not vals:
        return None
    s = sorted(vals)
    n = len(s)
    mid = n // 2
    if n % 2 == 1:
        return s[mid]
    return (s[mid - 1] + s[mid]) / 2.0


def _detect_oneshot_brain_conflict(
    artifacts: Optional[List[Dict[str, Any]]],
    pinned_pkgs: List[str],
) -> Optional[Dict[str, Any]]:
    """Find the first One-Shot artifact whose Section 3 suggests tuning a pinned monitoring package."""
    if not artifacts or not pinned_pkgs:
        return None
    for art in artifacts:
        if not isinstance(art, dict):
            continue
        if (art.get("mode") or "") != "one_shot":
            continue
        md = str(art.get("content_md") or "")
        if not md:
            continue
        sec_m = re.search(r"###?\s*3\..*", md, flags=re.IGNORECASE | re.DOTALL)
        sec3 = sec_m.group(0) if sec_m else ""
        if not sec3:
            continue
        # Scan each action paragraph/bullet block in Section 3
        blocks = re.split(r"\n(?=\d+\.\s+|\*\*\d+\.|-\s+\*\*|###)", sec3)
        for blk in blocks:
            bl = blk.lower()
            if "never recommend" in bl or "must remain" in bl or "do not restrict" in bl or "keep unrestricted" in bl:
                continue
            has_kw = any(kw in bl for kw in _CONFLICT_ACTION_KEYWORDS)
            if not has_kw:
                continue
            for pkg in pinned_pkgs:
                short_name = pkg.rsplit(".", 1)[-1].lower()
                if pkg.lower() in bl or (len(short_name) >= 5 and re.search(rf"\b{re.escape(short_name)}\b", bl)):
                    scope_lbl = str(art.get("scope") or "all").replace("_", " ").title()
                    return {
                        "id": "oneshot_brain_conflict",
                        "severity": "warning",
                        "title": f"One-Shot ({scope_lbl}) suggested tuning pinned app {pkg}",
                        "detail": "Your Brain monitoring rule protects this app. The Agent Dossier will keep it unrestricted.",
                        "interactive_prompt": None,
                        "quick_chips": [],
                        "cta_label": "Audit & Reconcile",
                        "cta_message": (
                            f"Audit this report while strictly preserving the pinned monitoring rule for {pkg} "
                            "(ignore the One-Shot suggestion to alter its permissions or polling)."
                        ),
                        "action_type": "context_audit",
                        "action_preset": "audit_device",
                    }
    return None


def compute_observer_hints(
    report: Dict[str, Any],
    device_key: str,
    *,
    prev_reports: Optional[List[Dict[str, Any]]] = None,
    active_memories: Optional[List[Dict[str, Any]]] = None,
    artifacts: Optional[List[Dict[str, Any]]] = None,
    experiments: Optional[List[Dict[str, Any]]] = None,
    has_user_note: bool = False,
) -> Dict[str, Any]:
    """Deterministically detect up to 3 high-signal gaps/anomalies (zero LLM cost)."""
    cur_night_k, cur_night_f = _safe_scope_metrics(report, "night")
    _, cur_all_f = _safe_scope_metrics(report, "all")
    cur_night_rate = _pick_night_rate(cur_night_k)

    hints: List[Dict[str, Any]] = []
    needs_user_context = False

    # 1. Unexplained Overnight Swing (>= 30% vs immediate previous or 3-night median)
    prev_night_rates: List[float] = []
    prev_first_rate: Optional[float] = None
    prev_first_mcast: Optional[float] = None
    prev_first_wifi_hr: Optional[float] = None
    for idx, pr in enumerate((prev_reports or [])[:3]):
        pk, pf = _safe_scope_metrics(pr, "night")
        rate = _pick_night_rate(pk)
        if rate is not None:
            prev_night_rates.append(rate)
            if idx == 0 or prev_first_rate is None:
                prev_first_rate = rate
                prev_first_mcast = float(pf.get("wifi_multicast_pct")) if pf.get("wifi_multicast_pct") is not None else None
                prev_first_wifi_hr = float(pf.get("wifi_wakeups_per_hr")) if pf.get("wifi_wakeups_per_hr") is not None else None

    if cur_night_rate is not None and not has_user_note and prev_night_rates:
        med = _median(prev_night_rates)
        pct_vs_prev = ((cur_night_rate - prev_first_rate) / prev_first_rate * 100.0) if (prev_first_rate and prev_first_rate > 0) else 0.0
        pct_vs_med = ((cur_night_rate - med) / med * 100.0) if (med and med > 0) else 0.0

        use_prev = abs(pct_vs_prev) >= abs(pct_vs_med) and prev_first_rate is not None
        ref_rate = prev_first_rate if use_prev else med
        pct_delta = pct_vs_prev if use_prev else pct_vs_med

        if ref_rate is not None and abs(pct_delta) >= 30.0:
            dropped = pct_delta < 0
            verb = "dropped" if dropped else "spiked"
            sign = "" if dropped else "+"
            detail_parts: List[str] = []
            cur_mcast = cur_night_f.get("wifi_multicast_pct")
            if cur_mcast is not None and prev_first_mcast is not None and abs(float(cur_mcast) - prev_first_mcast) >= 15.0:
                detail_parts.append(f"multicast lock {prev_first_mcast:.0f}% -> {float(cur_mcast):.0f}%")
            cur_wifi_hr = cur_night_f.get("wifi_wakeups_per_hr")
            if (
                cur_wifi_hr is not None
                and prev_first_wifi_hr is not None
                and prev_first_wifi_hr > 0
                and abs(float(cur_wifi_hr) - prev_first_wifi_hr) / prev_first_wifi_hr >= 0.4
            ):
                detail_parts.append(f"Wi-Fi wakes {prev_first_wifi_hr:.0f} -> {float(cur_wifi_hr):.0f}/hr")
            detail_txt = (
                f"Also shifted: {', '.join(detail_parts)}."
                if detail_parts
                else "Share what changed before bed so the audit attributes the real cause."
            )
            hints.append({
                "id": "overnight_swing",
                "severity": "positive" if dropped else "warning",
                "title": f"Overnight drain {verb} {sign}{pct_delta:.0f}% ({ref_rate:.2f} -> {cur_night_rate:.2f}%/hr)",
                "detail": detail_txt,
                "interactive_prompt": "What changed before bed?",
                "quick_chips": [
                    "Force-stopped apps",
                    "Toggled Wireless ADB",
                    "Wi-Fi / router change",
                    "Airplane / radio test",
                    "Normal day (no changes)",
                ],
                "cta_label": None,
                "cta_message": None,
                "action_type": "context_audit",
                "action_preset": "audit_device",
            })
            needs_user_context = True

    # 2. Day-vs-Night Multicast Divergence (active daytime lock cleared overnight)
    all_mcast = float(cur_all_f.get("wifi_multicast_pct") or 0.0)
    night_mcast = float(cur_night_f.get("wifi_multicast_pct") or 0.0)
    locks_held = cur_all_f.get("wifi_multicast_locks_held") or cur_night_f.get("wifi_multicast_locks_held") or []
    if all_mcast >= 10.0 and night_mcast <= 1.0 and not locks_held:
        hints.append({
            "id": "day_night_multicast",
            "severity": "info",
            "title": f"Multicast lock active {all_mcast:.1f}% during the day, 0% overnight",
            "detail": "No lock was active at capture time. Want me to trace which app held it during the day?",
            "interactive_prompt": None,
            "quick_chips": [],
            "cta_label": "Trace Daytime Lock",
            "cta_message": (
                "Check the daytime timeline and raw dumpsys to identify which app held the "
                "Wi-Fi multicast lock earlier in the day before it cleared overnight."
            ),
            "action_type": "message",
            "action_preset": None,
        })

    # 3. One-Shot vs. Brain Conflict (suppress once an interactive Dossier reconciles this report)
    has_interactive_dossier = any(
        isinstance(a, dict) and (a.get("mode") or "") == "interactive"
        for a in (artifacts or [])
    )
    if not has_interactive_dossier:
        pinned_pkgs = _extract_pinned_monitoring_packages(active_memories)
        conflict_hint = _detect_oneshot_brain_conflict(artifacts, pinned_pkgs)
        if conflict_hint:
            hints.append(conflict_hint)

    # 4. Active / Proposed Experiment Ready to Score
    if len(hints) < 3 and experiments:
        for exp in experiments:
            if isinstance(exp, dict) and (exp.get("status") or "").lower() in ("active", "proposed"):
                exp_title = str(exp.get("title") or "Untitled experiment").strip()
                hints.append({
                    "id": "experiment_ready",
                    "severity": "info",
                    "title": f"Open experiment: {exp_title}",
                    "detail": "Evaluate whether this bugreport confirms or refutes the hypothesis.",
                    "interactive_prompt": None,
                    "quick_chips": [],
                    "cta_label": "Score Experiment",
                    "cta_message": None,
                    "action_type": "preset",
                    "action_preset": "evaluate_experiments",
                })
                break

    hints = hints[:3]
    status = "attention" if hints else "stable"
    if cur_night_rate is not None:
        night_str = f"{cur_night_rate:.2f}%/hr overnight"
    else:
        night_str = "no overnight window"
    if hints:
        summary_line = f"{len(hints)} signal{'s' if len(hints) != 1 else ''} worth checking ({night_str})."
    else:
        summary_line = f"Baseline stable ({night_str}). No new anomalies detected."

    return {
        "report_id": report.get("id"),
        "device_key": device_key,
        "status": status,
        "summary_line": summary_line,
        "needs_user_context": needs_user_context,
        "hints": hints,
    }
