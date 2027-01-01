import os
import re
import io
import zipfile
import tempfile
from datetime import datetime
from typing import Dict, Any, Tuple, Optional, List, Callable

import pandas as pd

import parser
import db
import llm_manager


def process_bugreport_upload(
    filename: str,
    file_bytes: bytes,
    timezone: str = "UTC",
    auto_diagnose: bool = False,
    progress_callback: Optional[Callable[[str, int, str], None]] = None
) -> Dict[str, Any]:
    """Parse bugreport archive or text file into structured telemetry data."""
    if not file_bytes:
        raise ValueError("Uploaded file is empty.")

    if progress_callback:
        progress_callback("unpacking", 15, f"Unpacking bugreport archive: {filename}")

    file_hash = parser.calculate_sha256(file_bytes)

    with tempfile.TemporaryDirectory() as tmpdirname:
        file_path = os.path.join(tmpdirname, filename)
        with open(file_path, "wb") as f:
            f.write(file_bytes)

        target_txt = file_path
        file_timestamp = parser.parse_filename_timestamp(filename)

        if filename.endswith(".zip"):
            try:
                with zipfile.ZipFile(file_path, "r") as zip_ref:
                    extracted = False
                    for name in zip_ref.namelist():
                        if (name.startswith("bugreport-") or "bugreport" in name) and name.endswith(".txt"):
                            zip_ref.extract(name, tmpdirname)
                            target_txt = os.path.join(tmpdirname, name)
                            file_timestamp = parser.parse_filename_timestamp(name)
                            extracted = True
                            break
                    if not extracted:
                        # Fall back to any .txt in the zip
                        for name in zip_ref.namelist():
                            if name.endswith(".txt"):
                                zip_ref.extract(name, tmpdirname)
                                target_txt = os.path.join(tmpdirname, name)
                                extracted = True
                                break
                    if not extracted:
                        raise ValueError("Invalid bugreport archive: no bugreport text found.")
            except zipfile.BadZipFile as e:
                raise ValueError("Invalid bugreport archive: corrupted zip file.") from e

        # Extract UIDs
        if progress_callback:
            progress_callback("telemetry", 40, "Extracting system UIDs, batterystats & device config...")
        uid_map = parser.extract_uid_mapping(target_txt)

        # Extract Batterystats & Point-in-Time Config
        power_lines, wake_lines, device_info_str = parser.extract_batterystats(target_txt)
        wakeup_reason_lines = parser.extract_wakeup_reasons(target_txt)
        extras = parser.extract_batterystats_extras(target_txt, uid_map=uid_map)
        year_match = re.search(r"(\d{4})", file_timestamp or "")
        base_year = year_match.group(1) if year_match else str(datetime.now().year)
        timeline_rollups = parser.extract_timeline_rollups(
            target_txt, base_year=base_year, uid_map=uid_map, reference_ts=file_timestamp
        )
        structured_telemetry = parser.parse_structured_telemetry(
            power_lines,
            wake_lines,
            wakeup_reason_lines=wakeup_reason_lines,
            uid_map=uid_map,
            extras=extras,
            timeline_rollups=timeline_rollups,
        )
        config_snapshot = parser.extract_bugreport_config_snapshot(target_txt)

        power_lines = parser.replace_uids_safely(power_lines, uid_map)
        wake_lines = parser.replace_uids_safely(wake_lines, uid_map)

        summary_text = "Estimated Power Use:\n" + "".join(power_lines)
        summary_text += "\n\nPartial Wakelocks:\n" + "".join(wake_lines)
        chart_df = parser.extract_chart_data(power_lines, uid_map, structured_telemetry=structured_telemetry)

        if progress_callback:
            progress_callback("history", 65, "Extracting battery discharge & timeline history...")

        history_df = parser.extract_battery_history(target_txt, base_year=base_year, reference_ts=file_timestamp)
        raw_timeline_events = parser.extract_timeline_events(target_txt, base_year=base_year, reference_ts=file_timestamp)
        timeline_events = parser.compact_timeline_events(raw_timeline_events)

        initial_analysis = ""
        reasoning_trace = ""

        if auto_diagnose:
            if progress_callback:
                progress_callback("ai_diagnose", 85, "Generating AI diagnostic plan with LLM...")
            temp_rep = {
                "filename": filename,
                "custom_name": filename.replace(".zip", "").replace(".txt", ""),
                "timestamp_str": file_timestamp,
                "device_info": device_info_str,
                "summary_text": summary_text,
                "history_data": history_df,
                "config_snapshot": config_snapshot,
                "structured_telemetry": structured_telemetry,
                "timeline_events": timeline_events,
            }
            try:
                initial_analysis, _ = run_single_diagnosis(
                    temp_rep,
                    scope="all",
                    action_type_override="initial_diagnosis",
                )
                reasoning_trace = f"Analyzed {len(power_lines)} power records and {len(wake_lines)} wakelocks for {device_info_str}."
            except Exception as e:
                initial_analysis = f"AI diagnosis import deferred: {e}"
                reasoning_trace = f"Initial diagnosis failed: {e}"
        else:
            initial_analysis = "Initial analysis pending. Select scope and generate diagnosis."
            reasoning_trace = "Uploaded without immediate LLM generation."

        custom_name = filename.replace(".zip", "").replace(".txt", "")

        return {
            "file_hash": file_hash,
            "filename": filename,
            "custom_name": custom_name,
            "description": "",
            "timestamp_str": file_timestamp,
            "device_info": device_info_str,
            "summary_text": summary_text,
            "chart_df": chart_df,
            "history_df": history_df,
            "config_snapshot": config_snapshot,
            "structured_telemetry": structured_telemetry,
            "timeline_events": timeline_events,
            "initial_analysis": initial_analysis,
            "reasoning_trace": reasoning_trace
        }


def get_effective_telemetry_bounds(
    report: Dict[str, Any],
    scope: str = "night",
    custom_start_str: Optional[str] = None,
    custom_end_str: Optional[str] = None,
    night_start: Optional[int] = None,
    night_end: Optional[int] = None
) -> Tuple[datetime, datetime, pd.DataFrame]:
    """Calculate effective start/end timestamps and return sliced timeline."""
    if night_start is None:
        try:
            night_start = int(db.get_setting("night_start_hour", "23"))
        except Exception:
            night_start = 23
    if night_end is None:
        try:
            night_end = int(db.get_setting("night_end_hour", "7"))
        except Exception:
            night_end = 7

    df_h = report.get("history_data")
    if df_h is None or df_h.empty or "Time" not in df_h.columns:
        now = datetime.now()
        return now, now, pd.DataFrame()

    r_min = df_h["Time"].min()
    r_max = df_h["Time"].max()
    if hasattr(r_min, "to_pydatetime"):
        r_min = r_min.to_pydatetime()
    if hasattr(r_max, "to_pydatetime"):
        r_max = r_max.to_pydatetime()

    if scope == "screen_off":
        return r_min, r_max, df_h

    if scope == "night":
        auto_s, auto_e = parser.get_latest_night_window(r_min, r_max, night_start, night_end, history_df=df_h)
        if hasattr(auto_s, "to_pydatetime"):
            auto_s = auto_s.to_pydatetime()
        if hasattr(auto_e, "to_pydatetime"):
            auto_e = auto_e.to_pydatetime()

        db_c_s = report.get("custom_night_start")
        db_c_e = report.get("custom_night_end")

        def_s = auto_s
        def_e = auto_e
        if db_c_s and db_c_e:
            try:
                def_s = db_c_s.to_pydatetime() if hasattr(db_c_s, "to_pydatetime") else (db_c_s if isinstance(db_c_s, datetime) else datetime.fromisoformat(str(db_c_s)))
                def_e = db_c_e.to_pydatetime() if hasattr(db_c_e, "to_pydatetime") else (db_c_e if isinstance(db_c_e, datetime) else datetime.fromisoformat(str(db_c_e)))
            except Exception:
                pass

        s_dt = max(r_min, min(r_max, def_s))
        e_dt = max(r_min, min(r_max, def_e))
        if s_dt >= e_dt:
            s_dt, e_dt = auto_s, auto_e

        sl_df = parser.slice_timeline_range(df_h, s_dt, e_dt)
        return s_dt, e_dt, sl_df

    if scope == "custom":
        try:
            s_dt = datetime.fromisoformat(custom_start_str) if custom_start_str else r_min
            e_dt = datetime.fromisoformat(custom_end_str) if custom_end_str else r_max
        except Exception:
            s_dt, e_dt = r_min, r_max

        # Clamp within session bounds
        s_dt = max(r_min, min(r_max, s_dt))
        e_dt = max(r_min, min(r_max, e_dt))

        if s_dt >= e_dt:
            # Safe fallback if inverted
            s_dt = r_min
            e_dt = r_max

        sl_df = parser.slice_timeline_range(df_h, s_dt, e_dt)
        return s_dt, e_dt, sl_df

    # Full scope
    return r_min, r_max, df_h


def build_telemetry_payload(
    report: Dict[str, Any],
    scope: str = "night",
    custom_start: Optional[str] = None,
    custom_end: Optional[str] = None
) -> Dict[str, Any]:
    """Compute KPIs, slice timeline, and format power consumer breakdown."""
    s_dt, e_dt, sliced_df = get_effective_telemetry_bounds(
        report=report,
        scope=scope,
        custom_start_str=custom_start,
        custom_end_str=custom_end
    )

    df_h = report.get("history_data")
    r_min, r_max = None, None
    auto_s, auto_e = None, None
    if df_h is not None and not df_h.empty and "Time" in df_h.columns:
        r_min = df_h["Time"].min()
        r_max = df_h["Time"].max()
        if hasattr(r_min, "to_pydatetime"):
            r_min = r_min.to_pydatetime()
        if hasattr(r_max, "to_pydatetime"):
            r_max = r_max.to_pydatetime()
        try:
            n_start = int(db.get_setting("night_start_hour", "23"))
            n_end = int(db.get_setting("night_end_hour", "7"))
            auto_s, auto_e = parser.get_latest_night_window(r_min, r_max, n_start, n_end, history_df=df_h)
            if hasattr(auto_s, "to_pydatetime"):
                auto_s = auto_s.to_pydatetime()
            if hasattr(auto_e, "to_pydatetime"):
                auto_e = auto_e.to_pydatetime()
        except Exception:
            pass

    # In screen_off scope, calculate specific idle loss metrics
    if scope == "screen_off":
        kpis = parser.compute_screen_off_kpis(df_h)
    elif scope in ["night", "custom"]:
        kpis = parser.compute_window_kpis(sliced_df, window_start=s_dt, window_end=e_dt, full_history_df=df_h)
    else:
        kpis = parser.compute_window_kpis(sliced_df, full_history_df=df_h)

    st_tel = report.get("structured_telemetry") or {}
    uid_map = parser.extract_uid_mapping_from_text(report.get("summary_text", ""))
    rollup_summary = parser.summarize_rollups_in_window(
        st_tel.get("timeline_rollups"), s_dt, e_dt, uid_map=uid_map
    )
    stats_coverage = parser.evaluate_stats_coverage(
        st_tel, kpis, s_dt, e_dt, rollup_summary=rollup_summary
    )
    window_forensics = _build_window_forensics_dict(st_tel, rollup_summary, stats_coverage)
    if rollup_summary:
        kpis["cpu_awake_pct"] = rollup_summary.get("cpu_awake_pct")
        kpis["cpu_awake_minutes"] = rollup_summary.get("cpu_awake_minutes")
        kpis["wifi_wakeups_per_hr"] = rollup_summary.get("wifi_wakeups_per_hr")
        kpis["wifi_wakeups_total"] = rollup_summary.get("wifi_wakeups_total")
        kpis["suspend_aborts_total"] = rollup_summary.get("suspend_aborts_total")
        kpis["cell_high_tx_count"] = rollup_summary.get("cell_high_tx_count")
        kpis["coulomb_drop_mah"] = rollup_summary.get("coulomb_drop_mah")

    # Format timeline points (for custom & night scopes, keep full curve so user sees the audited window in full context)
    timeline = []
    timeline_df = df_h if (scope in ("custom", "night") and df_h is not None and not df_h.empty) else sliced_df
    if timeline_df is not None and not timeline_df.empty:
        for _, row in timeline_df.iterrows():
            t = row["Time"]
            t_str = t.isoformat() if hasattr(t, "isoformat") else str(t)
            scr = row.get("Screen")
            screen_state = str(scr) if scr in ["on", "off"] else "unknown"
            timeline.append({
                "timestamp": t_str,
                "battery_level": int(row.get("Level", 0)),
                "screen_state": screen_state
            })

    # Format components: for screen_off and night scopes, prioritize standby energy drain
    # Omit trivial post-charge stats-reset fragments (<15 mAh or <5m on battery) so UI/KPIs aren't polluted
    components = []
    structured_tel = report.get("structured_telemetry") or {}
    stats_cycle = structured_tel.get("stats_cycle") or {}
    comp_mah_val = float(structured_tel.get("computed_drain_mah") or 0.0)
    time_on_bat_ms = int(stats_cycle.get("time_on_battery_ms") or 0)
    is_trivial_post_reset = bool(stats_coverage.get("stats_reset_detected")) and bool(stats_cycle) and (
        (comp_mah_val < 15.0) or (0 < time_on_bat_ms < 300_000)
    )

    df_c = None if is_trivial_post_reset else report.get("chart_data")
    if not is_trivial_post_reset:
        if scope in ["screen_off", "night"]:
            standby_df = parser.extract_screen_off_chart_data(
                report.get("summary_text", ""), structured_telemetry=structured_tel
            )
            if standby_df is not None and not standby_df.empty:
                df_c = standby_df
            elif stats_coverage.get("stats_reset_detected") and int(stats_cycle.get("screen_off_time_ms") or 0) == 0:
                df_c = None
        elif structured_tel:
            full_df = parser.extract_chart_data(
                report.get("summary_text", "").splitlines(),
                parser.extract_uid_mapping_from_text(report.get("summary_text", "")),
                structured_telemetry=structured_tel,
            )
            if full_df is not None and not full_df.empty:
                df_c = full_df

    components_metric = "mah"
    if df_c is not None and not df_c.empty:
        clean_df = parser.clean_chart_dataframe(df_c, report.get("summary_text", ""))
        total_mah = clean_df["mAh"].sum() if "mAh" in clean_df.columns else 0.0
        for _, row in clean_df.head(20).iterrows():
            comp_mah = float(row.get("mAh", 0.0))
            pct = round((comp_mah / total_mah * 100), 1) if total_mah > 0 else 0.0
            components.append({
                "component": str(row.get("Component", "Unknown")),
                "mah": comp_mah,
                "percentage": pct
            })

    if not components and (is_trivial_post_reset or stats_coverage.get("stats_reset_detected")):
        app_act = (rollup_summary or {}).get("app_activity") or {}
        ranked_act = sorted(
            (
                (a, int(a.get("wakeupap") or 0) + int(a.get("wakelock") or 0) + int(a.get("job") or 0) + int(a.get("sync") or 0) + int(a.get("gps") or 0))
                for a in app_act.values()
            ),
            key=lambda pair: pair[1],
            reverse=True,
        )
        ranked_act = [(a, tot) for a, tot in ranked_act if tot > 0][:15]
        total_ev = sum(tot for _, tot in ranked_act)
        if total_ev > 0:
            components_metric = "events"
            for a, tot in ranked_act:
                components.append({
                    "component": str(a.get("friendly") or a.get("package") or a.get("uid") or "Unknown"),
                    "mah": float(tot),
                    "percentage": round((tot / total_ev) * 100.0, 1),
                })

    if window_forensics is not None:
        window_forensics["components_metric"] = components_metric

    db_c_s = report.get("custom_night_start")
    db_c_e = report.get("custom_night_end")

    # True effective night window for this report (custom saved or auto-detected)
    if db_c_s and db_c_e:
        try:
            eff_night_s = db_c_s.to_pydatetime() if hasattr(db_c_s, "to_pydatetime") else (db_c_s if isinstance(db_c_s, datetime) else datetime.fromisoformat(str(db_c_s)))
            eff_night_e = db_c_e.to_pydatetime() if hasattr(db_c_e, "to_pydatetime") else (db_c_e if isinstance(db_c_e, datetime) else datetime.fromisoformat(str(db_c_e)))
        except Exception:
            eff_night_s, eff_night_e = auto_s, auto_e
    else:
        eff_night_s, eff_night_e = auto_s, auto_e

    return {
        "scope": scope,
        "kpis": kpis,
        "timeline": timeline,
        "components": components,
        "night_bounds": {
            "start": eff_night_s.isoformat() if eff_night_s else None,
            "end": eff_night_e.isoformat() if eff_night_e else None,
            "auto_start": auto_s.isoformat() if auto_s else None,
            "auto_end": auto_e.isoformat() if auto_e else None,
            "is_custom": bool(db_c_s and db_c_e)
        },
        "session_bounds": {
            "min_time": r_min.isoformat() if r_min else None,
            "max_time": r_max.isoformat() if r_max else None
        },
        "data_integrity_warning": stats_coverage.get("warning_message"),
        "window_forensics": window_forensics,
    }


def _build_window_forensics_dict(
    structured_telemetry: Dict[str, Any],
    rollup_summary: Dict[str, Any],
    stats_coverage: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Build compact JSON-safe forensic summary for UI and API responses."""
    wifi_attr = ((structured_telemetry or {}).get("wakeup_attribution") or {}).get("Wifi") or {}
    wifi_total = int(wifi_attr.get("total") or 0)
    wifi_unattr = int(wifi_attr.get("unattributed") or 0)
    wifi_unattr_pct = round((wifi_unattr / wifi_total) * 100.0, 1) if wifi_total > 0 else None

    if not rollup_summary and not stats_coverage.get("stats_reset_detected") and wifi_total == 0:
        return None

    mc_for = (structured_telemetry or {}).get("wifi_multicast_forensics") or {}
    return {
        "cpu_awake_pct": rollup_summary.get("cpu_awake_pct"),
        "cpu_awake_minutes": rollup_summary.get("cpu_awake_minutes"),
        "screen_off_cpu_awake_pct": rollup_summary.get("screen_off_cpu_awake_pct"),
        "wifi_wakeups_total": rollup_summary.get("wifi_wakeups_total"),
        "wifi_wakeups_per_hr": rollup_summary.get("wifi_wakeups_per_hr"),
        "suspend_aborts_total": rollup_summary.get("suspend_aborts_total"),
        "cell_high_tx_count": rollup_summary.get("cell_high_tx_count"),
        "cell_high_tx_suppressed_count": rollup_summary.get("cell_high_tx_suppressed_count"),
        "cellular_off_pct": rollup_summary.get("cellular_off_pct"),
        "cellular_off_minutes": rollup_summary.get("cellular_off_minutes"),
        "wifi_multicast_pct": rollup_summary.get("wifi_multicast_pct"),
        "wifi_multicast_minutes": rollup_summary.get("wifi_multicast_minutes"),
        "wifi_on_pct": rollup_summary.get("wifi_on_pct"),
        "wifi_on_minutes": rollup_summary.get("wifi_on_minutes"),
        "wifi_connected_pct": rollup_summary.get("wifi_connected_pct"),
        "wifi_connected_minutes": rollup_summary.get("wifi_connected_minutes"),
        "coulomb_drop_mah": rollup_summary.get("coulomb_drop_mah"),
        "top_wake_reasons": (rollup_summary.get("top_wake_reasons") or [])[:5],
        "wifi_unattributed_pct": wifi_unattr_pct,
        "wifi_unattributed_count": wifi_unattr if wifi_total > 0 else None,
        "wifi_total_attributed_events": wifi_total if wifi_total > 0 else None,
        "wifi_multicast_locks_held": (mc_for.get("locks_held") or [])[:8],
        "wlan_rx_wake_reasons": mc_for.get("wlan_wake_reasons") or None,
        "dhd_rx_wake_delta": mc_for.get("dhd_rx_wake_delta") or None,
        "stats_reset_detected": bool(stats_coverage.get("stats_reset_detected")),
        "in_window_bursts": (rollup_summary.get("in_window_bursts") or [])[:3],
    }


_GENERIC_VENDOR_PREFIXES = {
    "com.google.",
    "com.android.",
    "android.",
    "org.apache.",
    "com.samsung.",
    "com.xiaomi.",
    "com.miui.",
}


def _build_config_safety_alerts(
    config_snapshot: Optional[Dict[str, Any]],
    protected_packages: Optional[List[str]] = None,
) -> List[str]:
    """Emit explicit safety/mismatch alerts for active GMS or protected-app AppOps restrictions."""
    if not isinstance(config_snapshot, dict):
        return []
    appops = config_snapshot.get("appops") or {}
    run_bg = set(appops.get("run_in_background_ignore") or [])
    run_any = set(appops.get("run_any_in_background_ignore") or [])
    wl_ign = set(appops.get("wake_lock_ignore") or [])

    alerts: List[str] = []

    gms_ops: List[str] = []
    if "com.google.android.gms" in run_bg:
        gms_ops.append("RUN_IN_BACKGROUND=ignore")
    if "com.google.android.gms" in run_any:
        gms_ops.append("RUN_ANY_IN_BACKGROUND=ignore")
    if gms_ops:
        alerts.append(
            f"⚠️ CONFIG SAFETY ALERT (GMS Restricted): com.google.android.gms currently has AppOps restrictions "
            f"({', '.join(gms_ops)}). Restricting Google Play Services breaks FCM push and triggers WorkManager "
            f"retry thrashing; NEVER praise this restriction - flag it and recommend restoring 'allow'."
        )

    all_restricted = run_bg | run_any | wl_ign
    seen_pkgs = set()
    for prot_pkg in (protected_packages or []):
        prot_clean = str(prot_pkg or "").strip()
        if not prot_clean:
            continue
        parts = prot_clean.split(".")
        prefix = f"{parts[0]}.{parts[1]}." if len(parts) >= 2 else ""
        if prefix in _GENERIC_VENDOR_PREFIXES:
            prefix = ""
        for pkg in sorted(all_restricted):
            if pkg in seen_pkgs:
                continue
            if pkg == prot_clean or (prefix and pkg.startswith(prefix)):
                ops: List[str] = []
                if pkg in run_bg:
                    ops.append("RUN_IN_BACKGROUND")
                if pkg in run_any:
                    ops.append("RUN_ANY_IN_BACKGROUND")
                if pkg in wl_ign:
                    ops.append("WAKE_LOCK")
                if ops:
                    seen_pkgs.add(pkg)
                    alerts.append(
                        f"⚠️ CONFIG MISMATCH (Protected App Restricted): {pkg} currently has AppOps "
                        f"{', '.join(ops)}=ignore while {prot_clean} is a pinned monitoring rule. "
                        f"Do NOT claim {pkg} is unrestricted; flag this mismatch clearly and provide "
                        f"the allow command if unrestricted operation is desired."
                    )

    return alerts


def _format_forensics_for_llm(
    structured_telemetry: Dict[str, Any],
    rollup_summary: Dict[str, Any],
    stats_coverage: Dict[str, Any],
) -> str:
    """Format Battery History Window Forensics, Wifi [] attribution, and stats-reset warnings for LLM prompts."""
    out: List[str] = []
    llm_warn = stats_coverage.get("llm_warning_message") or stats_coverage.get("warning_message")
    if llm_warn:
        out.append(f"⚠️ DATA INTEGRITY WARNING (Stats Reset / Scope Mismatch): {llm_warn}")

    if rollup_summary:
        out.append("=== 🔬 BATTERY HISTORY WINDOW FORENSICS (100% Full-Window Coverage) ===")
        out.append(
            f"• CPU Awake (In-Window): Full-Window Awake {rollup_summary.get('cpu_awake_minutes')}m "
            f"({rollup_summary.get('cpu_awake_pct')}% of window) | "
            f"Screen-Off Awake ONLY: {rollup_summary.get('screen_off_cpu_awake_pct')}% | "
            f"Screen-On: {rollup_summary.get('screen_on_minutes')}m"
        )
        cell_tx_active = rollup_summary.get("cell_high_tx_count") or 0
        cell_tx_supp = rollup_summary.get("cell_high_tx_suppressed_count") or 0
        cell_tx_str = f"{cell_tx_active} active" + (f" ({cell_tx_supp} suppressed while phone_state=off)" if cell_tx_supp > 0 else " transitions")
        out.append(
            f"• Wi-Fi Kernel Wakes: {rollup_summary.get('wifi_wakeups_total')} ({rollup_summary.get('wifi_wakeups_per_hr')}/hr) | "
            f"Suspend Aborts: {rollup_summary.get('suspend_aborts_total')} | "
            f"Cellular High-TX: {cell_tx_str}"
            + (f" | Coulomb Drop: {rollup_summary.get('coulomb_drop_mah')} mAh" if rollup_summary.get("coulomb_drop_mah") is not None else "")
        )
        cell_off_pct = rollup_summary.get("cellular_off_pct")
        mcast_pct = rollup_summary.get("wifi_multicast_pct")
        wifi_on_pct = rollup_summary.get("wifi_on_pct")
        wifi_off_pct = rollup_summary.get("wifi_off_pct")
        wifi_conn_pct = rollup_summary.get("wifi_connected_pct")
        cell_off_and_wifi_on_pct = rollup_summary.get("cell_off_and_wifi_on_pct")
        both_radios_off_pct = rollup_summary.get("both_radios_off_pct")
        both_radios_off_min = rollup_summary.get("both_radios_off_minutes")
        if cell_off_pct is not None or mcast_pct is not None or wifi_on_pct is not None:
            wifi_off_part = f" | Wi-Fi OFF: {wifi_off_pct}%" if wifi_off_pct is not None else ""
            both_off_part = (
                f" | Both Cellular & Wi-Fi OFF together: {both_radios_off_pct}% ({both_radios_off_min}m)"
                if (both_radios_off_pct or 0.0) >= 20.0
                else ""
            )
            cell_off_val = float(cell_off_pct or 0.0)
            cell_on_val = round(max(0.0, 100.0 - cell_off_val), 1)
            state_line = (
                f"• Radio & Multicast States: Cellular Radio ON: {cell_on_val}% "
                f"(Cellular Radio OFF / Airplane-SIM off: {cell_off_val}%, {rollup_summary.get('cellular_off_minutes') or 0.0}m) | "
                f"Wi-Fi ON: {wifi_on_pct or 0.0}% (Connected: {wifi_conn_pct or 0.0}%){wifi_off_part}{both_off_part} | "
                f"Wi-Fi Multicast Lock Held: {mcast_pct or 0.0}% ({rollup_summary.get('wifi_multicast_minutes') or 0.0}m)"
            )
            if (cell_off_and_wifi_on_pct or 0.0) >= 20.0:
                state_line += (
                    f" - NOTE: Cellular radio was OFF while Wi-Fi REMAINED ON & CONNECTED for "
                    f"{cell_off_and_wifi_on_pct}% ({rollup_summary.get('cell_off_and_wifi_on_minutes') or 0.0}m); "
                    f"do NOT claim Wi-Fi was off during that overlap!"
                )
            elif (both_radios_off_pct or 0.0) >= 20.0:
                state_line += (
                    f" - NOTE: BOTH Cellular AND Wi-Fi were powered OFF together for {both_radios_off_pct}% "
                    f"({both_radios_off_min}m) of this window (full offline Airplane Mode). Do NOT claim Wi-Fi "
                    f"stayed connected during Airplane Mode; any Wi-Fi wakes listed occurred only during the "
                    f"remaining Wi-Fi ON portion ({wifi_on_pct or 0.0}%)."
                )
            elif (cell_off_pct or 0.0) >= 25.0:
                state_line += " - NOTE: Cellular radio was powered OFF for a large share of this window; do NOT attribute drain shifts solely to background app/setting tweaks or blame cellular standby during OFF periods."
            if (mcast_pct or 0.0) >= 25.0:
                state_line += " - NOTE: Wi-Fi Multicast Lock was held persistently; LAN broadcast/multicast packets can wake the Wi-Fi chip directly."
            out.append(state_line)
        top_wr = rollup_summary.get("top_wake_reasons") or []
        if top_wr:
            out.append("• In-Window Top Kernel Wake Reasons: " + "; ".join(f"{r['reason']} ({r['count']}x)" for r in top_wr[:6]))
        app_act = rollup_summary.get("app_activity") or {}
        if app_act:
            ranked_apps = sorted(
                app_act.values(),
                key=lambda a: (a.get("wakeupap", 0) + a.get("wakelock", 0) + a.get("job", 0) + a.get("sync", 0) + a.get("gps", 0)),
                reverse=True,
            )[:8]
            app_strs = []
            for a in ranked_apps:
                tot = a["wakeupap"] + a["wakelock"] + a["job"] + a["sync"] + a["gps"]
                if tot <= 0:
                    continue
                app_strs.append(
                    f"{a['friendly']} (wakeupap={a['wakeupap']}, wl={a['wakelock']}, job={a['job']}, sync={a['sync']}, gps={a['gps']})"
                )
            if app_strs:
                out.append("• In-Window App Activity: " + "; ".join(app_strs))
        bursts = rollup_summary.get("in_window_bursts") or []
        if bursts:
            out.append(
                "• Periodic wakeupap Bursts in Window: "
                + "; ".join(f"{b['friendly']} {b['count']}x (~{b['median_gap_sec']}s gap, {b['start'][11:16]}-{b['end'][11:16]})" for b in bursts[:4])
            )

    wifi_attr = ((structured_telemetry or {}).get("wakeup_attribution") or {}).get("Wifi") or {}
    if wifi_attr.get("total"):
        tot = wifi_attr["total"]
        unattr = wifi_attr.get("unattributed", 0)
        pct = round((unattr / tot) * 100.0, 1)
        out.append(
            f"• 24h Wi-Fi Wakeup Attribution (CPU wakeup stats): {unattr}/{tot} ({pct}%) unattributed 'Wifi []' (external LAN/router packets)"
        )

    kwls = (structured_telemetry or {}).get("kernel_wakelocks") or []
    if kwls:
        out.append("• Top Kernel Wake Locks (cycle): " + "; ".join(f"{k['name']}={k['duration_str']}({k['count']}x)" for k in kwls[:6]))

    mc_for = (structured_telemetry or {}).get("wifi_multicast_forensics") or {}
    locks_held = mc_for.get("locks_held") or []
    if locks_held:
        holders_str = ", ".join(
            f"{lh.get('friendly', lh.get('package'))} ({lh.get('package')}, tag={lh.get('tag')})"
            for lh in locks_held[:6]
        )
        out.append(f"• Active Wi-Fi Multicast Lock Holders (dumpsys wifi): {holders_str}")
        non_gms_holders = [lh for lh in locks_held if lh.get("package") != "com.google.android.gms"]
        if non_gms_holders and (rollup_summary.get("wifi_multicast_pct") or 0.0) >= 25.0:
            out.append(
                "  (Note: If a multicast lock holder is already restricted in AppOps, RUN_IN_BACKGROUND ignore does not release an already-held WifiManager.MulticastLock; recommend force-stopping the app via Settings or 'adb shell am force-stop <package>' to release the lock, disabling in-app LAN discovery/autostart, or removing the app if unused.)"
            )
        elif not non_gms_holders:
            out.append(
                "  (Note: Active multicast lock is held by Google Play Services for mDNS/Cast/Nearby discovery - NEVER recommend force-stopping com.google.android.gms in Settings UI or via 'adb shell am force-stop', and NEVER AppOps-restrict it; it restarts immediately and disrupts FCM push.)"
            )
    elif (rollup_summary.get("wifi_multicast_pct") or 0.0) >= 5.0:
        out.append(
            "• Active Wi-Fi Multicast Lock Holders (dumpsys wifi): NONE active at capture time "
            f"(even though Wi-Fi multicast lock was held {rollup_summary.get('wifi_multicast_pct', 0.0):.1f}% earlier in the window). "
            "Do NOT guess or invent a lock holder (such as MdnsServiceBrowserImpl) unless verified in raw dumpsys."
        )
    wlan_rx = mc_for.get("wlan_wake_reasons") or {}
    dhd_delta = mc_for.get("dhd_rx_wake_delta") or {}
    if (dhd_delta.get("delta_total") or 0) > 0 or (dhd_delta.get("top_wake_packets") or []):
        delta_line = (
            f"• Recent WLAN RX Wake Delta (kernel driver log): +{dhd_delta.get('delta_total', 0):,} wakes "
            f"(+{dhd_delta.get('delta_unicast', 0):,} unicast [{dhd_delta.get('delta_unicast_pct', 0.0)}%], "
            f"+{dhd_delta.get('delta_broadcast', 0):,} broadcast, +{dhd_delta.get('delta_multicast', 0):,} multicast)"
        )
        top_pkts = dhd_delta.get("top_wake_packets") or []
        if top_pkts:
            local_host_ips: set[str] = set()
            try:
                import adb_service as _adb_svc
                local_host_ips = set(_adb_svc._detect_non_loopback_ipv4s() or [])
            except Exception:
                local_host_ips = set()
            pkt_strs = []
            for p in top_pkts[:3]:
                port_s = f" -> device :{p['dst_port']}" if p.get("dst_port") is not None else " -> device"
                hint_s = f" [{p['service_hint']}]" if p.get("service_hint") else ""
                if (
                    p.get("proto") == "TCP"
                    and p.get("src_ip") in local_host_ips
                    and (p.get("dst_port") or 0) >= 30000
                ):
                    hint_s += " [Battery Oracle host / Wireless ADB capture traffic - do NOT misattribute to NAS SMB/SSDP/media services]"
                pkt_strs.append(f"{p['proto']} src {p['src_ip']}{port_s} ({p['count']}x{hint_s})")
            delta_line += " | Top wake packet sources: " + "; ".join(pkt_strs)
        out.append(delta_line)
        win_wifi_total = rollup_summary.get("wifi_wakeups_total") if rollup_summary else None
        win_wifi_rate = rollup_summary.get("wifi_wakeups_per_hr") if rollup_summary else None
        delta_total = int(dhd_delta.get("delta_total") or 0)
        window_is_wifi_quiet = (
            win_wifi_total is not None
            and win_wifi_rate is not None
            and (
                float(win_wifi_rate) < 50.0
                or (delta_total >= 500 and int(win_wifi_total) < max(250, int(delta_total * 0.15)))
            )
        )
        if window_is_wifi_quiet:
            out.append(
                f"  (NOTE - SCOPE MISMATCH / QUIET WINDOW: The kernel driver log delta above spans wider pre-window/capture hours "
                f"(+{delta_total:,} wakes), whereas THIS active scope recorded only {int(win_wifi_total):,} Wi-Fi wakes "
                f"({float(win_wifi_rate):.1f}/hr). Do NOT claim the decoded unicast source above was actively waking the device "
                "during THIS quiet window; treat it as dormant/resolved in this window and advise keeping it dormant.)"
            )
        elif (
            (dhd_delta.get("delta_total") or 0) >= 50
            and (dhd_delta.get("delta_unicast_pct") or 0.0) >= 80.0
        ):
            mcast_pct = float((rollup_summary or {}).get("wifi_multicast_pct") or 0.0)
            bcast_cum = wlan_rx.get("broadcast_multicast_pct")
            has_active_bcast_storm = (
                mcast_pct >= 50.0
                and bcast_cum is not None
                and float(bcast_cum) >= 70.0
                and (win_wifi_rate is None or float(win_wifi_rate) >= 200.0)
            )
            if has_active_bcast_storm:
                out.append(
                    f"  (NOTE - CAPTURE-TIME UNICAST DELTA vs. SUSTAINED BROADCAST/MULTICAST STORM: The recent kernel driver log delta "
                    f"(+{dhd_delta.get('delta_total', 0):,} wakes, {dhd_delta.get('delta_unicast_pct', 0.0)}% unicast) reflects only the "
                    f"most recent pre-capture window (e.g. an active Wireless ADB or unicast session right before capture), whereas Wi-Fi "
                    f"multicast lock was held {mcast_pct:.1f}% of this window and since-boot RX wakes are {float(bcast_cum):.1f}% "
                    f"broadcast/multicast ({wlan_rx.get('rx_broadcast', 0):,} broadcast, {wlan_rx.get('rx_multicast', 0):,} multicast). "
                    "Do NOT let this recent capture-time unicast sample overshadow the sustained multicast-lock/broadcast storm as the "
                    "primary standby driver; treat the active multicast lock + broadcast flood as primary and the decoded unicast source "
                    "as a secondary or capture-time factor.)"
                )
            else:
                cum_note = (
                    f" (since-boot broadcast/multicast share is only {bcast_cum}%)"
                    if bcast_cum is not None and float(bcast_cum) < 15.0
                    else ""
                )
                out.append(
                    f"  ⚠️ PRIMARY RECENT WAKE DRIVER IS UNICAST (NOT broadcast/multicast): recent wakes were "
                    f"{dhd_delta.get('delta_unicast_pct', 0.0)}% unicast (+{dhd_delta.get('delta_unicast', 0):,} vs only "
                    f"+{dhd_delta.get('delta_broadcast', 0):,} broadcast, +{dhd_delta.get('delta_multicast', 0):,} multicast){cum_note}. "
                    "Do NOT blame LAN/IoT broadcast or multicast noise (even if router notes mention smart plugs) as the primary cause for this window; "
                    "prioritize the decoded top unicast wake source(s) above."
                )
    if (wlan_rx.get("total_rx_data_wake") or 0) > 0:
        out.append(
            f"• WLAN RX Wake Breakdown (since-boot cumulative, dumpsys wifi): {wlan_rx['total_rx_data_wake']:,} total "
            f"({wlan_rx.get('broadcast_multicast_pct', 0.0)}% broadcast/multicast: "
            f"{wlan_rx.get('rx_broadcast', 0):,} broadcast, {wlan_rx.get('rx_multicast', 0):,} multicast, "
            f"{wlan_rx.get('rx_unicast', 0):,} unicast)"
        )

    return "\n".join(out)


def build_single_report_markdown(
    report: Dict[str, Any],
    filter_mode: str,
    kpis: Dict[str, Any],
    diagnosis_text: str,
    gen_timestamp: Optional[str] = None
) -> str:
    """Generate publication-quality Markdown document for a single report."""
    md = []
    md.append(f"# 🔋 Battery Oracle Diagnostic Report: {report.get('custom_name', 'Untitled')}\n")
    md.append(f"- **Captured:** `{report.get('timestamp_str', 'Unknown')}`")
    md.append(f"- **Source File:** `{report.get('filename', 'Unknown')}`")
    md.append(f"- **Device Profile:** `{report.get('device_info', 'Android Device')}`")
    if report.get("description"):
        md.append(f"- **User Notes:** *{report['description']}*")
    md.append(f"- **Analysis Scope:** `{filter_mode.upper()}`")
    if gen_timestamp:
        md.append(f"- **AI Diagnosis Generated:** `{str(gen_timestamp)[:19]}`")
    md.append(f"- **Exported:** `{datetime.now().strftime('%Y-%m-%d %H:%M')}`\n")

    md.append("## 📊 Telemetry & Discharge Metrics")
    md.append("| Metric | Value |")
    md.append("| :--- | :--- |")
    md.append(f"| **Active Window** | {kpis.get('start_time', 'N/A')} -> {kpis.get('end_time', 'N/A')} |")
    md.append(f"| **Battery Level Delta** | {kpis.get('start_level', 0)}% -> {kpis.get('end_level', 0)}% |")
    md.append(f"| **Total Drop** | {kpis.get('drop_pct', 0)}% over {kpis.get('duration_hrs', 0):.1f} hrs |")
    md.append(f"| **Discharge Velocity** | **{kpis.get('rate_per_hr', 0):.2f}% / hour** |")
    md.append(f"| **Standby Health Status** | {kpis.get('status', 'Unknown')} |\n")

    df_c = report.get("chart_data")
    is_standby_scope = filter_mode in ["night", "screen_off"]
    if is_standby_scope:
        standby_df = parser.extract_screen_off_chart_data(report.get("summary_text", ""))
        if standby_df is not None and not standby_df.empty:
            df_c = standby_df

    if df_c is not None and not df_c.empty:
        clean_df = parser.clean_chart_dataframe(df_c, report.get("summary_text", ""))
        sec_title = "## ⚡ Top Standby / Screen-Off Power Consumers (mAh)" if is_standby_scope else "## ⚡ Top Power Consumers (mAh)"
        md.append(sec_title)
        md.append("| App / Component | Energy Consumption (mAh) |")
        md.append("| :--- | :--- |")
        for _, row in clean_df.head(15).iterrows():
            md.append(f"| {row['Component']} | {row['mAh']} mAh |")
        md.append("")

    md.append("## 🔮 AI Diagnostic Evaluation & Action Plan\n")
    md.append(diagnosis_text or "No diagnosis generated.")
    md.append(f"\n---\n*Exported from Battery Oracle on {datetime.now().strftime('%Y-%m-%d %H:%M')}*")
    return "\n".join(md)


def build_comparative_markdown(
    reports: List[Dict[str, Any]],
    filter_mode: str,
    analysis_text: str,
    gen_timestamp: Optional[str] = None
) -> str:
    """Generate Markdown document for comparative multi-report evaluation."""
    md = []
    md.append("# 🔀 Battery Oracle: Multi-Report Comparative Analysis\n")
    if gen_timestamp:
        md.append(f"- **Generated:** `{str(gen_timestamp)[:19]}`")
    md.append(f"- **Comparison Scope:** `{filter_mode.upper()}`")
    md.append(f"- **Sessions Analyzed:** `{len(reports)}`\n")

    md.append("## 📋 Compared Sessions")
    md.append("| # | Custom Name | Timestamp | Device | Notes |")
    md.append("| :--- | :--- | :--- | :--- | :--- |")
    for idx, r in enumerate(reports):
        md.append(f"| {idx + 1} | {r.get('custom_name', 'Report')} | {r.get('timestamp_str', 'N/A')} | {r.get('device_info', 'Android')} | {r.get('description', '')} |")
    md.append("")

    md.append("## 🔮 Comparative AI Synthesis\n")
    md.append(analysis_text or "No comparative synthesis generated.")
    md.append(f"\n---\n*Exported from Battery Oracle on {datetime.now().strftime('%Y-%m-%d %H:%M')}*")
    return "\n".join(md)


def build_compact_summary(
    rep: Dict[str, Any],
    filter_mode: str = "night",
    n_start: int = 23,
    n_end: int = 7,
    custom_start_dt = None,
    custom_end_dt = None
) -> str:
    """Build compact text summary of report telemetry for LLM context."""
    s_dt, e_dt, sl_df = get_effective_telemetry_bounds(
        report=rep,
        scope=filter_mode,
        custom_start_str=custom_start_dt.isoformat() if hasattr(custom_start_dt, "isoformat") else custom_start_dt,
        custom_end_str=custom_end_dt.isoformat() if hasattr(custom_end_dt, "isoformat") else custom_end_dt,
        night_start=n_start,
        night_end=n_end
    )
    if filter_mode == "screen_off":
        kpis = parser.compute_screen_off_kpis(rep.get("history_data"))
    elif filter_mode in ["night", "custom"]:
        kpis = parser.compute_window_kpis(sl_df, window_start=s_dt, window_end=e_dt, full_history_df=rep.get("history_data"))
    else:
        kpis = parser.compute_window_kpis(sl_df, full_history_df=rep.get("history_data"))

    battery_line = (
        f"• Battery Level: Start {kpis['start_level']}% -> End {kpis['end_level']}% "
        f"(Charging occurred inside window; cumulative discharge drop: {kpis['drop_pct']}%)"
        if kpis.get("charging_detected")
        else f"• Battery Level: {kpis['start_level']}% -> {kpis['end_level']}% (Drop: {kpis['drop_pct']}%)"
    )
    lines = [
        f"• Active Time Window: {kpis['start_time']} to {kpis['end_time']}",
        battery_line,
        f"• Duration: {kpis['duration_hrs']:.1f} hours | Discharge Rate: {kpis['rate_per_hr']:.2f}%/hr ({kpis['status']})"
    ]

    structured_tel = rep.get("structured_telemetry") or {}
    df_c = rep.get("chart_data")
    if filter_mode in ["screen_off", "night"]:
        standby_df = parser.extract_screen_off_chart_data(rep.get("summary_text", ""), structured_telemetry=structured_tel)
        if standby_df is not None and not standby_df.empty:
            df_c = standby_df

    if df_c is not None and not df_c.empty:
        clean_df = parser.clean_chart_dataframe(df_c, rep.get("summary_text", ""))
        top_comps = clean_df.head(8)
        c_lines = [f"{r['Component']}: {r['mAh']:.1f} mAh" for _, r in top_comps.iterrows()]
        drain_label = "Top Screen-Off Standby Drainers" if filter_mode in ["screen_off", "night"] else "Top Drainers (Full Timeline)"
        lines.append(f"• {drain_label}: " + ", ".join(c_lines))

    if structured_tel and (structured_tel.get("apps") or structured_tel.get("partial_wakelocks")):
        top_apps = structured_tel.get("apps") or []
        if filter_mode in ["night", "screen_off"]:
            top_apps = sorted(top_apps, key=lambda a: (a.get("screen_off_mah", 0), a.get("total_mah", 0)), reverse=True)
        lines.append("• Top Apps (mAh):")
        for a in top_apps[:8]:
            lines.append(f"    - {a['friendly']} ({a['uid']}): {a['total_mah']} mAh (fgs={a['fgs_mah']}, screen_off={a.get('screen_off_mah', 0)} mAh)")
        wls = structured_tel.get("partial_wakelocks") or []
        if wls:
            lines.append("• Top Partial Wakelocks:")
            for w in wls[:6]:
                lines.append(f"    - {w['friendly']} [{w['tag']}]: {w['duration_str']} ({w['count']} times)")
    else:
        summary_text = rep.get("summary_text", "")
        if summary_text:
            uid_map = parser.extract_uid_mapping_from_text(summary_text)
            text_lines = parser.replace_uids_safely([l for l in summary_text.splitlines() if l.strip()], uid_map)
            lines.append("• Key Telemetry & Wakelock Excerpt:")
            lines.extend([f"    {l}" for l in text_lines[:35]])

    return "\n".join(lines)


def _find_same_cycle_previous_report(report: Dict[str, Any], dev_key: str) -> Optional[Dict[str, Any]]:
    """Return the most recent earlier report sharing the same unreset battery stats cycle."""
    st_curr = report.get("structured_telemetry") or {}
    sc_curr = st_curr.get("stats_cycle") or {}
    clk_curr = str(sc_curr.get("start_clock_time") or "").strip()
    ms_curr = int(sc_curr.get("time_on_battery_ms") or 0)
    curr_id = report.get("id")
    if not clk_curr or ms_curr <= 300_000 or not dev_key:
        return None
    try:
        summaries = db.get_all_reports_summary(device_key=dev_key) or []
    except Exception:
        return None
    checked = 0
    for s in summaries:
        sid = s.get("id")
        if not sid or (curr_id and sid == curr_id):
            continue
        if curr_id and int(sid) > int(curr_id):
            continue
        checked += 1
        if checked > 3:
            break
        try:
            cand = db.get_report_by_id(int(sid))
        except Exception:
            continue
        if not cand:
            continue
        cand_sc = (cand.get("structured_telemetry") or {}).get("stats_cycle") or {}
        if (
            str(cand_sc.get("start_clock_time") or "").strip() == clk_curr
            and 0 < int(cand_sc.get("time_on_battery_ms") or 0) <= ms_curr - 300_000
        ):
            return cand
    return None


def build_executive_digest_for_agent(
    report: Dict[str, Any],
    scope: str = "night",
    custom_start: Optional[str] = None,
    custom_end: Optional[str] = None,
) -> Tuple[str, Dict[str, Any]]:
    """Build a token-economical (~1,200-1,600 token) executive digest for Interactive Agent Progressive Disclosure."""
    s_dt, e_dt, sl_df = get_effective_telemetry_bounds(
        report=report, scope=scope, custom_start_str=custom_start, custom_end_str=custom_end
    )
    df_h = report.get("history_data")
    if scope == "screen_off":
        kpis = parser.compute_screen_off_kpis(df_h)
    elif scope in ["night", "custom"]:
        kpis = parser.compute_window_kpis(sl_df, window_start=s_dt, window_end=e_dt, full_history_df=df_h)
    else:
        kpis = parser.compute_window_kpis(sl_df, full_history_df=df_h)

    st = report.get("structured_telemetry") or {}
    cfg = report.get("config_snapshot") or {}
    tl_events = report.get("timeline_events") or []
    uid_map = parser.extract_uid_mapping_from_text(report.get("summary_text", ""))

    battery_line = (
        f"• Battery: Start {kpis.get('start_level')}% -> End {kpis.get('end_level')}% "
        f"(Charging occurred inside window; cumulative discharge drop: {kpis.get('drop_pct')}% | Rate: {kpis.get('rate_per_hr', 0):.2f}%/hr | {kpis.get('status')} — do NOT describe Start->End as a simple downward drop)"
        if kpis.get("charging_detected")
        else f"• Battery: {kpis.get('start_level')}% -> {kpis.get('end_level')}% | Drop: {kpis.get('drop_pct')}% | Rate: {kpis.get('rate_per_hr', 0):.2f}%/hr | {kpis.get('status')}"
    )

    lines = [
        f"=== EXECUTIVE TELEMETRY DIGEST (Scope: {scope.upper()}) ===",
        f"• Report ID: #{report.get('id')} | Name: {report.get('custom_name')} | Device: {report.get('device_info')}",
        f"• Window: {kpis.get('start_time')} -> {kpis.get('end_time')} ({kpis.get('duration_hrs', 0):.2f}h)",
        battery_line,
    ]
    if kpis.get("charging_detected"):
        lines.append(f"• Charging Detected: YES (Cumulative discharge: {kpis.get('cumulative_discharge_pct')}%)")
    if kpis.get("screen_on_minutes", 0) > 0 and scope in ["night", "custom"]:
        lines.append(f"• Screen-On in Window: {kpis.get('screen_on_minutes')}m | Screen-Off Rate: {kpis.get('screen_off_rate_per_hr')}%/hr ({kpis.get('screen_off_drop_pct')}% battery drop)")

    rollup_summary = parser.summarize_rollups_in_window(
        st.get("timeline_rollups"), s_dt, e_dt, uid_map=uid_map
    )
    stats_coverage = parser.evaluate_stats_coverage(
        st, kpis, s_dt, e_dt, rollup_summary=rollup_summary
    )
    forensics_str = _format_forensics_for_llm(st, rollup_summary, stats_coverage)
    if forensics_str:
        lines.append(forensics_str)

    stats_cycle = st.get("stats_cycle") or {}
    comp_mah_val = float(st.get("computed_drain_mah") or 0.0)
    time_on_bat_ms = int(stats_cycle.get("time_on_battery_ms") or 0)
    is_trivial_post_reset = bool(stats_coverage.get("stats_reset_detected")) and bool(stats_cycle) and (
        (comp_mah_val < 15.0) or (0 < time_on_bat_ms < 300_000)
    )

    if is_trivial_post_reset:
        lines.append(
            f"• Post-Reset Power Tables OMITTED: Android reset batterystats after charging "
            f"({stats_cycle.get('time_on_battery_str', '0s')} on battery, computed={comp_mah_val} mAh). "
            f"Do NOT cite tiny mAh figures or recommend app restrictions from this post-reset fragment."
        )
    else:
        hw = st.get("screen_off_hardware") if scope in ["night", "screen_off"] else st.get("global_hardware")
        if hw:
            hw_top = sorted(hw.items(), key=lambda x: x[1], reverse=True)[:8]
            lines.append("• Hardware (mAh): " + ", ".join(f"{parser.get_friendly_label(k)}={v}" for k, v in hw_top))

        apps = st.get("apps") or []
        if scope in ["night", "screen_off"]:
            apps = sorted(apps, key=lambda a: (a.get("screen_off_mah", 0), a.get("total_mah", 0)), reverse=True)
        if apps:
            lines.append("• Top 10 Apps (mAh):")
            for a in apps[:10]:
                pkg_id = a.get("package") or a.get("uid")
                lines.append(
                    f"  - {a['friendly']} ({pkg_id}): total={a['total_mah']}mAh, fgs={a['fgs_mah']}, screen_off={a.get('screen_off_mah', 0)}"
                )

    wls = st.get("partial_wakelocks") or []
    if wls:
        lines.append("• Top 8 Partial Wakelocks: " + "; ".join(f"{w['friendly']}[{w['tag']}]={w['duration_str']}({w['count']}x)" for w in wls[:8]))

    wrs = st.get("wakeup_reasons") or []
    if wrs:
        lines.append(
            "• Cumulative Cycle Top 6 Wakeup Reasons (since last charge reset - NOT strictly window-clamped): "
            + "; ".join(f"{r['reason']}={r['duration_str']}({r['count']}x)" for r in wrs[:6])
        )

    if tl_events and scope in ["night", "screen_off", "custom"]:
        agg = parser.aggregate_timeline_events_in_window(tl_events, s_dt, e_dt, uid_map)
        tl_str = parser.format_timeline_activity_for_llm(agg, uid_map)
        if tl_str:
            lines.append(tl_str)

    if cfg and cfg.get("source") == "bugreport":
        s_glob = (cfg.get("settings") or {}).get("global") or {}
        s_sec = (cfg.get("settings") or {}).get("secure") or {}
        doze = cfg.get("doze") or {}
        appops = cfg.get("appops") or {}
        lines.append(
            f"• Point-in-Time Config: DozeDeep={doze.get('deep_enabled')}, UserWL={doze.get('whitelist_user_apps')}, "
            f"mobile_data_always_on={s_glob.get('mobile_data_always_on', '?')}, "
            f"wifi_scan={s_glob.get('wifi_scan_always_enabled', '?')}, ble_scan={s_glob.get('ble_scan_always_enabled', '?')}, "
            f"aod={s_sec.get('doze_always_on', '?')}, "
            f"AppOpsIgnoreCount={len(set(appops.get('run_in_background_ignore', []) + appops.get('run_any_in_background_ignore', [])))}"
        )
        try:
            import agent_brain
            dev_key_alert = agent_brain.normalize_device_key(report.get("device_info", ""))
            prot_alert = agent_brain.get_protected_packages(dev_key_alert)
        except Exception:
            prot_alert = []
        for alert_line in _build_config_safety_alerts(cfg, prot_alert):
            lines.append(alert_line)

    routers = db.get_active_wifi_routers()
    if routers:
        r_strs = []
        for r in routers[:2]:
            specs = r.get("specs") or {}
            wifi_std = str(specs.get("wifi_standard") or specs.get("wifi_generation") or "").strip()
            dtim_full = str(specs.get("dtim_support") or specs.get("dtim_period") or specs.get("dtim_default") or "?").strip()
            fw_path = str(specs.get("firmware_path") or "").strip()
            fr_state = str(specs.get("fast_roaming") or "").strip()
            bs_state = str(specs.get("band_steering") or "").strip()
            twt_state = str(specs.get("twt_support") or "").strip()
            parts = []
            if wifi_std:
                parts.append(f"Standard={wifi_std}")
            parts.append(f"DTIM={dtim_full}")
            if fr_state:
                if fr_state.lower() == "disabled":
                    parts.append("FastRoaming=disabled (ALREADY OFF - do not recommend disabling)")
                else:
                    parts.append(f"FastRoaming={fr_state}")
            if bs_state:
                parts.append(f"BandSteering={bs_state}")
            if twt_state:
                parts.append(f"TWT={twt_state}")
            if fw_path:
                parts.append(f"Firmware={fw_path}")
            custom_props = specs.get("custom_properties")
            custom_pairs = []
            if isinstance(custom_props, list):
                for prop in custom_props:
                    if isinstance(prop, dict):
                        k = str(prop.get("key") or "").strip()
                        v = str(prop.get("value") or "").strip()
                        if k:
                            custom_pairs.append(f"{k}={v}")
            elif isinstance(custom_props, dict):
                for k_raw, v_raw in custom_props.items():
                    k = str(k_raw or "").strip()
                    v = str(v_raw or "").strip()
                    if k:
                        custom_pairs.append(f"{k}={v}")
            if custom_pairs:
                parts.append(f"Custom=[{'; '.join(custom_pairs)}]")
            notes_raw = str(r.get("notes") or "").strip()
            if notes_raw:
                notes_collapsed = " | ".join(ln.strip() for ln in notes_raw.splitlines() if ln.strip())
                if len(notes_collapsed) > 600:
                    notes_collapsed = notes_collapsed[:597] + "..."
                parts.append(f"Notes={notes_collapsed}")
            r_strs.append(f"{r['router_name']} ({r['brand']} {r['model']} | {'; '.join(parts)})")
        lines.append("• Active Wi-Fi Routers: " + " || ".join(r_strs))

    if report.get("id"):
        try:
            saved_arts = db.list_report_artifacts(int(report["id"]))
            if saved_arts:
                art_summary = ", ".join(
                    f"{a['scope']} v{a['version']} ({a['mode']})" for a in saved_arts[:6]
                )
                lines.append(
                    f"• Saved AI Reports for #{report['id']}: {art_summary} [use inspect_saved_diagnoses to read]"
                )
        except Exception:
            pass

    # Companion Night / 24h Snapshot + Deterministic Forensic Opportunity Ledger
    comp_scope = "all" if scope == "night" else "night"
    comp_kpis = None
    comp_rollup = None
    try:
        cs_dt, ce_dt, c_sl_df = get_effective_telemetry_bounds(report=report, scope=comp_scope)
        comp_kpis = (
            parser.compute_window_kpis(c_sl_df, window_start=cs_dt, window_end=ce_dt, full_history_df=df_h)
            if comp_scope == "night"
            else parser.compute_window_kpis(c_sl_df, full_history_df=df_h)
        )
        comp_rollup = parser.summarize_rollups_in_window(st.get("timeline_rollups"), cs_dt, ce_dt, uid_map=uid_map)
        comp_label = "24h Full Snapshot" if comp_scope == "all" else "Night Standby Snapshot"
        comp_wifi_hr = comp_rollup.get("wifi_wakeups_per_hr") if comp_rollup else None
        comp_wifi_str = f", wifi_wakes={comp_wifi_hr}/hr" if comp_wifi_hr is not None else ""
        comp_scr_off = comp_kpis.get("screen_off_rate_per_hr")
        comp_scr_str = f", screen_off={comp_scr_off:.2f}%/hr" if comp_scr_off is not None else ""
        lines.append(
            f"• Companion {comp_label}: {comp_kpis.get('start_time')} -> {comp_kpis.get('end_time')} "
            f"({comp_kpis.get('duration_hrs', 0):.1f}h) | Rate: {comp_kpis.get('rate_per_hr', 0):.2f}%/hr"
            f"{comp_scr_str}{comp_wifi_str}"
        )
    except Exception:
        pass

    try:
        import forensic_engine
        import agent_brain
        dev_key_led = agent_brain.normalize_device_key(report.get("device_info", ""))
        prot_led = agent_brain.get_protected_packages(dev_key_led)
        night_k = kpis if scope == "night" else (comp_kpis if comp_scope == "night" else None)
        night_r = rollup_summary if scope == "night" else (comp_rollup if comp_scope == "night" else None)
        same_cycle_prev = _find_same_cycle_previous_report(report, dev_key_led)
        active_mems_led = db.list_agent_memory(device_key=dev_key_led, status="active")
        ledger = forensic_engine.build_actionable_opportunity_ledger(
            report,
            scope=scope,
            custom_start=custom_start,
            custom_end=custom_end,
            protected_packages=prot_led,
            kpis=kpis,
            rollup_summary=rollup_summary,
            night_kpis=night_k,
            night_rollup=night_r,
            window_start=s_dt,
            window_end=e_dt,
            previous_report=same_cycle_prev,
            active_memories=active_mems_led,
        )
        ledger_str = forensic_engine.format_opportunity_ledger_for_llm(ledger)
        if ledger_str:
            lines.append(ledger_str)
    except Exception:
        pass

    return "\n".join(lines), kpis


def run_single_diagnosis(
    report: Dict[str, Any],
    scope: str = "night",
    custom_start: Optional[str] = None,
    custom_end: Optional[str] = None,
    action_type_override: Optional[str] = None,
) -> Tuple[str, str]:
    """Execute LLM diagnosis for report under specific scope."""
    diag_prompt_tmpl = llm_manager.get_prompt_template("single_diagnosis")

    s_dt, e_dt, sl_df = get_effective_telemetry_bounds(
        report=report,
        scope=scope,
        custom_start_str=custom_start,
        custom_end_str=custom_end
    )
    if scope == "screen_off":
        kpis = parser.compute_screen_off_kpis(report.get("history_data"))
    elif scope in ["night", "custom"]:
        kpis = parser.compute_window_kpis(sl_df, window_start=s_dt, window_end=e_dt, full_history_df=report.get("history_data"))
    else:
        kpis = parser.compute_window_kpis(sl_df, full_history_df=report.get("history_data"))

    # Extract timeline activity in window (prefer DB-persisted timeline_events; fallback to disk file)
    timeline_activity_str = ""
    if scope in ["night", "screen_off", "custom"]:
        uid_map = parser.extract_uid_mapping_from_text(report.get("summary_text", ""))
        raw_events = report.get("timeline_events") or []
        if not raw_events:
            fname = report.get("filename")
            if fname and os.path.exists(fname):
                try:
                    rep_ts = report.get("timestamp_str") or ""
                    ym = re.search(r"(\d{4})", rep_ts)
                    fb_year = ym.group(1) if ym else str(datetime.now().year)
                    raw_events = parser.extract_timeline_events(fname, base_year=fb_year, reference_ts=rep_ts)
                except Exception:
                    raw_events = []
        if raw_events:
            try:
                activity_agg = parser.aggregate_timeline_events_in_window(raw_events, s_dt, e_dt, uid_map)
                timeline_activity_str = parser.format_timeline_activity_for_llm(activity_agg, uid_map)
            except Exception:
                pass

    filtered_telemetry = parser.get_filtered_telemetry_for_llm(
        report.get("summary_text", ""),
        scope,
        kpis,
        timeline_activity=timeline_activity_str,
        structured_telemetry=report.get("structured_telemetry"),
    )

    st_single = report.get("structured_telemetry") or {}
    uid_map_single = parser.extract_uid_mapping_from_text(report.get("summary_text", ""))
    rollup_single = parser.summarize_rollups_in_window(
        st_single.get("timeline_rollups"), s_dt, e_dt, uid_map=uid_map_single
    )
    cov_single = parser.evaluate_stats_coverage(
        st_single, kpis, s_dt, e_dt, rollup_summary=rollup_single
    )
    forensics_single = _format_forensics_for_llm(st_single, rollup_single, cov_single)
    if forensics_single:
        filtered_telemetry = f"{forensics_single}\n\n{filtered_telemetry}"

    active_inv_profile = db.get_latest_device_profile()
    profile_summary = parser.format_bugreport_config_for_llm(
        report.get("config_snapshot"),
        fallback_profile=active_inv_profile.get("parsed_data", {}) if active_inv_profile else None,
        report_timestamp=report.get("timestamp_str"),
        fallback_profile_timestamp=active_inv_profile.get("updated_at") if active_inv_profile else None,
    )
    if profile_summary:
        filtered_telemetry = f"{profile_summary}\n\n{filtered_telemetry}"

    active_routers = db.get_active_wifi_routers()
    router_summary = parser.format_router_context_for_llm(active_routers)
    if router_summary:
        filtered_telemetry = f"{router_summary}\n\n{filtered_telemetry}"

    protected_pkgs: List[str] = []
    try:
        import agent_brain
        dev_key = agent_brain.normalize_device_key(report.get("device_info", ""))
        brain_card = agent_brain.get_core_device_card(dev_key)
        protected_pkgs = agent_brain.get_protected_packages(dev_key)
        if brain_card and brain_card.get("card_markdown"):
            protected_note = (
                f"\nSTRICT PROTECTED-APP & GMS SETTINGS RULE: Never recommend restricting background execution, "
                f"changing 'App battery usage' to Restricted/Optimized, or disabling 'Background data' in Android Settings "
                f"or via ADB for any package listed as a pinned [monitoring_rule] ({', '.join(protected_pkgs)}), "
                f"nor for com.google.android.gms (Google Play Services)."
                if protected_pkgs
                else "\nSTRICT GMS SETTINGS RULE: Never recommend restricting background execution or disabling Background data for com.google.android.gms."
            )
            filtered_telemetry = f"{brain_card['card_markdown']}{protected_note}\n\n{filtered_telemetry}"
    except Exception:
        pass

    safety_alerts = _build_config_safety_alerts(report.get("config_snapshot"), protected_pkgs)
    if safety_alerts:
        filtered_telemetry = "\n".join(safety_alerts) + "\n\n" + filtered_telemetry

    try:
        import forensic_engine
        night_k_single = kpis if scope == "night" else None
        night_r_single = rollup_single if scope == "night" else None
        if scope != "night":
            try:
                ns_dt, ne_dt, n_sl_df = get_effective_telemetry_bounds(report=report, scope="night")
                night_k_single = parser.compute_window_kpis(n_sl_df, window_start=ns_dt, window_end=ne_dt, full_history_df=report.get("history_data"))
                night_r_single = parser.summarize_rollups_in_window(st_single.get("timeline_rollups"), ns_dt, ne_dt, uid_map=uid_map_single)
            except Exception:
                pass
        dev_key_single = ""
        try:
            import agent_brain
            dev_key_single = agent_brain.normalize_device_key(report.get("device_info", ""))
        except Exception:
            pass
        same_cycle_prev_single = _find_same_cycle_previous_report(report, dev_key_single)
        active_mems_single = db.list_agent_memory(device_key=dev_key_single, status="active") if dev_key_single else []
        ledger_single = forensic_engine.build_actionable_opportunity_ledger(
            report,
            scope=scope,
            custom_start=custom_start,
            custom_end=custom_end,
            protected_packages=protected_pkgs,
            kpis=kpis,
            rollup_summary=rollup_single,
            night_kpis=night_k_single,
            night_rollup=night_r_single,
            window_start=s_dt,
            window_end=e_dt,
            previous_report=same_cycle_prev_single,
            active_memories=active_mems_single,
        )
        ledger_single_str = forensic_engine.format_opportunity_ledger_for_llm(ledger_single)
        if ledger_single_str:
            filtered_telemetry = f"{ledger_single_str}\n\n{filtered_telemetry}"
    except Exception:
        pass

    timezone = db.get_setting("device_timezone", "UTC")
    formatted_diag_prompt = diag_prompt_tmpl.format(
        report_name=report.get("filename", "Bugreport"),
        timestamp_str=report.get("timestamp_str", "Unknown"),
        device_info=report.get("device_info", "Android Device"),
        timezone_info=timezone,
        telemetry_data=filtered_telemetry
    )

    raw_analysis = llm_manager.call_llm_tracked(
        messages=[{"role": "system", "content": formatted_diag_prompt}],
        report_id=report.get("id"),
        action_type=action_type_override or f"diagnosis_{scope}"
    )
    analysis = parser.sanitize_ai_output(
        raw_analysis,
        report.get("summary_text", ""),
        config_snapshot=report.get("config_snapshot"),
        protected_packages=protected_pkgs,
    )
    trace = f"Analyzed {scope} telemetry for {report.get('custom_name', 'Report')} ({kpis['start_time']} - {kpis['end_time']})."
    return analysis, trace


def run_comparative_analysis(
    reports: List[Dict[str, Any]],
    scope: str = "night"
) -> Tuple[str, str]:
    """Execute LLM comparative evaluation across multiple reports."""
    reports_summary_text = ""
    n_s = int(db.get_setting("night_start_hour", "23"))
    n_e = int(db.get_setting("night_end_hour", "7"))

    for idx, rep in enumerate(reports):
        reports_summary_text += f"\n--- REPORT {idx + 1}: {rep.get('custom_name', 'Report')} (Captured: {rep.get('timestamp_str', 'Unknown')}) ---\n"
        reports_summary_text += f"Device: {rep.get('device_info', 'Unknown')}\n"
        reports_summary_text += f"Notes: {rep.get('description', 'None')}\n"
        reports_summary_text += build_compact_summary(rep, filter_mode=scope, n_start=n_s, n_end=n_e) + "\n"

    active_inv_profile = db.get_latest_device_profile()
    profile_summary = parser.get_inventory_summary_for_llm(active_inv_profile.get("parsed_data", {})) if active_inv_profile else ""
    if profile_summary:
        reports_summary_text = f"{profile_summary}\n\n{reports_summary_text}"

    active_routers = db.get_active_wifi_routers()
    router_summary = parser.format_router_context_for_llm(active_routers)
    if router_summary:
        reports_summary_text = f"{router_summary}\n\n{reports_summary_text}"

    comp_prompt_tmpl = llm_manager.get_prompt_template("comparison")
    timezone = db.get_setting("device_timezone", "UTC")
    formatted_comp_prompt = comp_prompt_tmpl.format(
        report_count=len(reports),
        timezone_info=timezone,
        reports_summary=reports_summary_text
    )

    combined_text = llm_manager.call_llm_tracked(
        messages=[{"role": "system", "content": formatted_comp_prompt}],
        action_type=f"comparative_evaluation_{scope}"
    )
    trace = f"Compared {len(reports)} sessions under scope {scope}."
    return combined_text, trace

