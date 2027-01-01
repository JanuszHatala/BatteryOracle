import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

import db
import parser
import telemetry_service
import agent_brain
import web_search
import bugreport_archive
import adb_service


MAX_TOOL_OUTPUT_CHARS = 1500

TOOL_REGISTRY: Dict[str, Dict[str, Any]] = {
    "inspect_package_details": {
        "id": "inspect_package_details",
        "name": "Inspect Package Config & Power",
        "description": "Look up exact AppOps (RUN_IN_BACKGROUND, RUN_ANY_IN_BACKGROUND, WAKE_LOCK, START_FOREGROUND), Standby Bucket, Doze whitelist, mAh breakdown, and partial wakelocks for a package or UID in the current or a previous report.",
        "category": "telemetry",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {"package_or_uid": "string", "report_id": "optional int (defaults to current report)"},
    },
    "inspect_system_settings": {
        "id": "inspect_system_settings",
        "name": "Inspect System Settings & Doze",
        "description": "Query point-in-time global/secure/system settings, Doze timers, and NetPolicy from the current or a previous bugreport snapshot.",
        "category": "telemetry",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {"keys": "optional list of setting names or substring filter", "report_id": "optional int (defaults to current report)"},
    },
    "query_timeline_window": {
        "id": "query_timeline_window",
        "name": "Query Timeline Events",
        "description": "Filter persisted Battery History events (wakeups, wakelocks, jobs, gps, screen) inside the active or historical window by package/tag.",
        "category": "telemetry",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {
            "filter_text": "optional string",
            "limit": "optional int (default 15)",
            "report_id": "optional int (defaults to current report)",
            "scope": "optional string (all|night|screen_off)",
        },
    },
    "compare_with_previous_reports": {
        "id": "compare_with_previous_reports",
        "name": "Compare With Previous Reports",
        "description": "Compare scoped KPIs, charging flag, top draining apps, top kernel wakeup reasons, and exact config diffs (Doze whitelist, Global/Secure settings, AppOps, Standby Buckets) against previous reports for this device.",
        "category": "history",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {"count": "optional int (default 4, max 15)", "scope": "optional string (all|night|screen_off)"},
    },
    "compare_package_history": {
        "id": "compare_package_history",
        "name": "Compare Package History",
        "description": "Compare a specific app/package's battery drain (total, screen-off, FGS, background mAh), AppOps, and top partial wakelock across the current and previous reports for this device.",
        "category": "history",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {"package_or_uid": "string", "count": "optional int (default 7, max 15)"},
    },
    "get_scope_telemetry": {
        "id": "get_scope_telemetry",
        "name": "Get Scope Telemetry",
        "description": "Inspect KPIs (drain rate, drop %, duration, screen-off rate, charging) and top 5 power consumers for any time scope (all, night, screen_off, custom) on the current or a previous report.",
        "category": "telemetry",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {"scope": "string (all|night|screen_off|custom)", "report_id": "optional int (defaults to current report)"},
    },
    "search_brain": {
        "id": "search_brain",
        "name": "Search Agent Brain (Tier-2)",
        "description": "Search persistent device memory for past executed ADB commands, OS-revert indicators, user preferences, and recurring culprits.",
        "category": "memory",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {"query": "string", "category": "optional string", "include_archived": "optional bool"},
    },
    "inspect_saved_diagnoses": {
        "id": "inspect_saved_diagnoses",
        "name": "Inspect Saved AI Reports",
        "description": "List or read previously generated One-Shot or Interactive AI diagnostic reports (and their versions) for this report or another report ID on the same device.",
        "category": "history",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {
            "report_id": "optional int (defaults to current report)",
            "scope": "optional string (all|night|screen_off|custom)",
            "mode": "optional string (one_shot|interactive|all, default all)",
            "version": "optional int (defaults to latest)",
            "list_recent": "optional bool (list latest reports across recent bugreports for this device)",
        },
    },
    "list_bugreport_services": {
        "id": "list_bugreport_services",
        "name": "List Raw Bugreport Services",
        "description": "List available DUMP OF SERVICE sections inside the raw bugreport archive (when archived on disk) to see what subsystems can be inspected.",
        "category": "forensics",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {"report_id": "optional int (defaults to current report)", "filter_text": "optional string"},
    },
    "inspect_bugreport_service": {
        "id": "inspect_bugreport_service",
        "name": "Inspect Raw Bugreport Service",
        "description": "Stream and filter any raw DUMP OF SERVICE section (e.g. wifi, alarm, jobscheduler, power, deviceidle, location, sensorservice, connectivity) from the archived bugreport.",
        "category": "forensics",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {
            "service_name": "string (e.g. wifi, alarm, jobscheduler, power)",
            "report_id": "optional int (defaults to current report)",
            "filter_regex": "optional regex string",
            "max_lines": "optional int (default 80, max 150)",
            "offset_lines": "optional int (default 0)",
        },
    },
    "search_bugreport": {
        "id": "search_bugreport",
        "name": "Search Raw Bugreport",
        "description": "Grep across the raw bugreport archive for a regex pattern or package/tag name, optionally narrowed to a service section.",
        "category": "forensics",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {
            "pattern": "string regex or literal",
            "report_id": "optional int (defaults to current report)",
            "service_hint": "optional string (e.g. wifi, alarm)",
            "max_matches": "optional int (default 40, max 80)",
        },
    },
    "manage_experiment": {
        "id": "manage_experiment",
        "name": "Manage Cross-Day Experiment",
        "description": "Create, activate, evaluate (PASS/PARTIAL/FAIL), list, or abandon structured battery optimization experiments tracked across bugreports for this device.",
        "category": "experiments",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {
            "operation": "string (list|propose|activate|evaluate|abandon)",
            "experiment_id": "optional int (required for activate/evaluate/abandon)",
            "title": "optional string (required for propose)",
            "hypothesis": "optional string (required for propose)",
            "action_taken": "optional string",
            "target_metrics": "optional object (e.g. {'night_rate_per_hr': '<1.1'})",
            "status": "optional string for evaluate (passed|partial|failed)",
            "verdict_summary": "optional string for evaluate",
        },
    },
    "adb_inspect": {
        "id": "adb_inspect",
        "name": "Live ADB Read-Only Inspect",
        "description": "Run a read-only ADB shell diagnostic command (dumpsys, settings get/list, cmd appops get, cmd wifi status, getprop) on the connected Android device. Note: for Wi-Fi multicast/lock checks, use command='dumpsys wifi' with filter_regex='Multicast|mInIdleMode|StaFrequency' (never 'dumpsys wifi multicast').",
        "category": "adb",
        "requires_network": False,
        "default_policy": "ask",
        "args_schema": {
            "command": "string (e.g. 'dumpsys wifi', 'cmd appops get <pkg>')",
            "filter_regex": "optional regex string",
            "max_lines": "optional int (default 80)",
            "serial": "optional ADB serial",
        },
    },
    "adb_execute": {
        "id": "adb_execute",
        "name": "Live ADB Tuning Action",
        "description": "Execute a safe, reversible ADB shell tuning command (am force-stop, cmd appops set, am set-standby-bucket, cmd deviceidle whitelist, settings put). ALWAYS requires explicit user approval.",
        "category": "adb",
        "requires_network": False,
        "default_policy": "ask",
        "always_require_approval": True,
        "args_schema": {
            "command": "string (e.g. 'am force-stop com.example.app')",
            "serial": "optional ADB serial",
        },
    },
    "web_search": {
        "id": "web_search",
        "name": "Internet Web Search",
        "description": "Search the web (DuckDuckGo) for Android/OEM battery quirks, wakelock internals, package behavior, or safe optimization tricks.",
        "category": "external",
        "requires_network": True,
        "default_policy": "ask",
        "args_schema": {"query": "string"},
    },
}


def get_saved_tool_policies() -> Dict[str, str]:
    raw = db.get_setting("agent_tool_policies", "")
    policies = {tid: meta["default_policy"] for tid, meta in TOOL_REGISTRY.items()}
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                for k, v in parsed.items():
                    if k in TOOL_REGISTRY and v in ("auto", "ask", "disabled"):
                        policies[k] = v
        except Exception:
            pass
    return policies


def get_autonomy_mode() -> str:
    mode = (db.get_setting("agent_autonomy_mode", "balanced") or "balanced").strip().lower()
    return mode if mode in ("supervised", "balanced", "full_auto") else "balanced"


def resolve_tool_policy(
    tool_id: str,
    autonomy_mode: Optional[str] = None,
    saved_policies: Optional[Dict[str, str]] = None,
    session_overrides: Optional[Dict[str, str]] = None,
) -> str:
    """Resolve effective policy ('auto' | 'ask' | 'disabled') for a tool."""
    if tool_id not in TOOL_REGISTRY:
        return "disabled"
    policies = dict(saved_policies or get_saved_tool_policies())
    always_ask = bool(TOOL_REGISTRY[tool_id].get("always_require_approval"))
    if session_overrides and not always_ask:
        if session_overrides.get(tool_id) == "session_auto":
            return "auto"
        for k, v in session_overrides.items():
            if k in TOOL_REGISTRY and v in ("auto", "ask", "disabled"):
                policies[k] = v

    base_pol = policies.get(tool_id, TOOL_REGISTRY[tool_id]["default_policy"])
    if base_pol == "disabled":
        return "disabled"

    if always_ask:
        return "ask"

    mode = autonomy_mode or get_autonomy_mode()
    if mode == "supervised":
        return "ask"
    if mode == "full_auto":
        return "auto"
    return base_pol


def list_tools_with_policies() -> List[Dict[str, Any]]:
    policies = get_saved_tool_policies()
    return [
        {**meta, "policy": policies.get(tid, meta["default_policy"])}
        for tid, meta in TOOL_REGISTRY.items()
    ]


def _cap_output(text: str, limit: int = MAX_TOOL_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 35] + "\n... [truncated for token economy]"


def _resolve_target_report(report: Dict[str, Any], args: Dict[str, Any]):
    raw_rid = args.get("report_id")
    if raw_rid is None or raw_rid == "":
        return report, None
    try:
        target_id = int(raw_rid)
    except Exception:
        return None, f"Invalid report_id: {raw_rid}"
    if target_id == report.get("id"):
        return report, None
    target = db.get_report_by_id(target_id)
    if not target:
        return None, f"Report #{target_id} not found in database."
    cur_dk = agent_brain.normalize_device_key(report.get("device_info", ""))
    tgt_dk = agent_brain.normalize_device_key(target.get("device_info", ""))
    if cur_dk != tgt_dk:
        return None, f"Device isolation: Report #{target_id} belongs to '{tgt_dk}', not '{cur_dk}'."
    return target, None


def _diff_config_snapshots(prev_cfg: Dict[str, Any], cur_cfg: Dict[str, Any]) -> List[str]:
    if not prev_cfg or not cur_cfg:
        return ["Config diff: unavailable (missing snapshot on one report)"]
    lines: List[str] = []

    prev_wl = set((prev_cfg.get("doze") or {}).get("whitelist_user_apps") or [])
    cur_wl = set((cur_cfg.get("doze") or {}).get("whitelist_user_apps") or [])
    added_wl = sorted(cur_wl - prev_wl)
    removed_wl = sorted(prev_wl - cur_wl)
    if added_wl or removed_wl:
        parts = []
        if added_wl:
            parts.append(f"+{added_wl}")
        if removed_wl:
            parts.append(f"-{removed_wl}")
        lines.append("  Doze user WL diff: " + ", ".join(parts))

    setting_diffs: List[str] = []
    for ns in ("global", "secure"):
        ps = (prev_cfg.get("settings") or {}).get(ns) or {}
        cs = (cur_cfg.get("settings") or {}).get(ns) or {}
        for k in sorted(set(ps) | set(cs)):
            if ps.get(k) != cs.get(k):
                setting_diffs.append(f"{ns}.{k}: {ps.get(k)!r} -> {cs.get(k)!r}")
    if setting_diffs:
        lines.append("  Settings diffs: " + "; ".join(setting_diffs[:6]) + (f" (+{len(setting_diffs) - 6} more)" if len(setting_diffs) > 6 else ""))
    else:
        lines.append("  Settings diffs: none")

    p_ops = (prev_cfg.get("appops") or {}).get("packages") or {}
    c_ops = (cur_cfg.get("appops") or {}).get("packages") or {}
    op_diffs: List[str] = []
    for pkg in sorted(set(p_ops) | set(c_ops)):
        if p_ops.get(pkg) != c_ops.get(pkg):
            op_diffs.append(f"{pkg}: {p_ops.get(pkg)} -> {c_ops.get(pkg)}")
    if op_diffs:
        lines.append("  AppOps diffs: " + "; ".join(op_diffs[:8]) + (f" (+{len(op_diffs) - 8} more)" if len(op_diffs) > 8 else ""))
    else:
        lines.append("  AppOps diffs: none")

    p_bkt = prev_cfg.get("standby_buckets") or {}
    c_bkt = cur_cfg.get("standby_buckets") or {}
    bkt_shifts: List[tuple] = []
    for pkg in sorted(set(p_bkt) | set(c_bkt)):
        pl = (p_bkt.get(pkg) or {}).get("label")
        cl = (c_bkt.get(pkg) or {}).get("label")
        if pl != cl:
            prio = 0 if (pl in ("RESTRICTED", "EXEMPTED") or cl in ("RESTRICTED", "EXEMPTED")) else 1
            bkt_shifts.append((prio, f"{pkg}: {pl or '?'} -> {cl or '?'}"))
    if bkt_shifts:
        bkt_shifts.sort(key=lambda x: x[0])
        sample = ", ".join(s for _, s in bkt_shifts[:5])
        lines.append(f"  Standby Bucket shifts ({len(bkt_shifts)}): {sample}" + (f" (+{len(bkt_shifts) - 5} more)" if len(bkt_shifts) > 5 else ""))
    return lines


def _summarize_live_wifi_multicast(
    lines: List[str],
    uid_map: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    """Separate active WifiMulticastLockManager holders from historical ring-buffer log entries."""
    if not any(
        ("WifiMulticastLockManager" in ln or "Multicaster{" in ln or "lockTag=" in ln or "mMulticastEnabled" in ln)
        for ln in lines
    ):
        return None
    uid_lookup = uid_map or {}

    def _annotate_uids(s: str) -> str:
        if not uid_lookup and not parser.STANDARD_COMPONENTS:
            return s

        def _rep(m: re.Match) -> str:
            raw_num = m.group(1)
            resolved = uid_lookup.get(raw_num) or parser.STANDARD_COMPONENTS.get(raw_num)
            if not resolved and raw_num.isdigit():
                uid_int = int(raw_num)
                if uid_int >= 10000:
                    resolved = uid_lookup.get(f"u0a{uid_int - 10000}")
            if resolved:
                return f"uid={raw_num} [Resolved: {resolved}]"
            return m.group(0)

        return re.sub(r"\buid=(\d+)\b", _rep, s)

    status_lines: List[str] = []
    active_lines: List[str] = []
    multicaster_lines: List[str] = []
    history_lines: List[str] = []
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if s.startswith(("mInIdleMode", "mStaFrequency", "mMulticastEnabled", "mMulticastDisabled")):
            status_lines.append(s)
        elif s.startswith(("Active lock owners:", "Inactive lock owners:")):
            active_lines.append(_annotate_uids(s))
        elif "Multicaster{" in s:
            multicaster_lines.append(_annotate_uids(s))
        elif "lockTag=" in s:
            history_lines.append(_annotate_uids(s))
    out: List[str] = []
    if status_lines:
        out.extend(status_lines)
    out.append("CURRENTLY ACTIVE Multicast Locks:")
    if active_lines:
        out.extend(f"  {a}" for a in active_lines)
    if multicaster_lines:
        out.extend(f"  {m}" for m in multicaster_lines)
    else:
        out.append("  NONE (no app currently holds an active WifiManager.MulticastLock)")
    if history_lines:
        out.append("Historical Multicast Lock Log (ALREADY RELEASED - NOT currently active):")
        out.extend(f"  {h}" for h in history_lines[-6:])
    return "\n".join(out)


def execute_tool(
    tool_id: str,
    args: Dict[str, Any],
    report: Dict[str, Any],
    scope: str = "night",
    custom_start: Optional[str] = None,
    custom_end: Optional[str] = None,
) -> str:
    """Execute a registered DB/Web tool and return a compact token-economical string."""
    args = args or {}

    if tool_id == "inspect_package_details":
        target = str(args.get("package_or_uid") or args.get("package") or "").strip().lower()
        if not target:
            return "Error: package_or_uid argument is required."
        target_report, err = _resolve_target_report(report, args)
        if err:
            return err

        cfg = target_report.get("config_snapshot") or {}
        st = target_report.get("structured_telemetry") or {}
        appops_pkgs = (cfg.get("appops") or {}).get("packages") or {}
        buckets = cfg.get("standby_buckets") or {}
        wl_users = set((cfg.get("doze") or {}).get("whitelist_user_apps") or [])

        matched_apps = [
            a for a in (st.get("apps") or [])
            if target in (a.get("package") or "").lower()
            or target in (a.get("uid") or "").lower()
            or target in (a.get("friendly") or "").lower()
        ]
        matched_pkgs = [p for p in appops_pkgs.keys() if target in p.lower()]
        if not matched_pkgs and matched_apps:
            for a in matched_apps:
                if a.get("package") and "." in a["package"]:
                    matched_pkgs.append(a["package"])

        lines = [f"[Package Inspection R#{target_report['id']}: '{target}']"]
        for a in matched_apps[:3]:
            lines.append(
                f"Power: {a['friendly']} ({a['uid']}, pkg={a['package']}) | total={a['total_mah']} mAh "
                f"(fg={a['fg_mah']}, bg={a['bg_mah']}, fgs={a['fgs_mah']}, cached={a['cached_mah']}, screen_off={a['screen_off_mah']} mAh)"
            )
            if a.get("screen_off_breakdown"):
                lines.append(f"  Screen-off breakdown: {json.dumps(a['screen_off_breakdown'])}")

        for p in matched_pkgs[:3]:
            ops = appops_pkgs.get(p, {})
            bkt = buckets.get(p, {})
            lines.append(
                f"Config [{p}]: AppOps={json.dumps(ops)} | StandbyBucket={bkt.get('label', 'UNKNOWN')} | DozeWhitelist={p in wl_users}"
            )

        wls = [
            w for w in (st.get("partial_wakelocks") or [])
            if target in (w.get("package") or "").lower() or target in (w.get("uid") or "").lower() or target in (w.get("tag") or "").lower()
        ]
        if wls:
            lines.append("Partial Wakelocks: " + "; ".join(f"{w['tag']} ({w['duration_str']}, {w['count']}x)" for w in wls[:5]))

        if len(lines) == 1:
            lines.append("No matching package/UID found in this report's telemetry or AppOps.")
        return _cap_output("\n".join(lines), limit=3500)

    elif tool_id == "inspect_system_settings":
        keys_arg = args.get("keys")
        target_report, err = _resolve_target_report(report, args)
        if err:
            return err
        cfg = target_report.get("config_snapshot") or {}
        if not cfg:
            return f"No bugreport-native config_snapshot extracted for R#{target_report['id']}."
        settings = cfg.get("settings") or {}
        doze = cfg.get("doze") or {}
        netp = cfg.get("netpolicy") or {}

        filter_terms = []
        if isinstance(keys_arg, list):
            filter_terms = [str(k).lower().strip() for k in keys_arg if k]
        elif isinstance(keys_arg, str) and keys_arg.strip():
            filter_terms = [k.lower().strip() for k in keys_arg.split(",") if k.strip()]

        lines = [f"[System Settings Snapshot R#{target_report['id']} (DozeDeep={doze.get('deep_enabled')}, UserWL={doze.get('whitelist_user_apps')}, RestrictBG={netp.get('restrict_background')})]"]
        if doze.get("timers"):
            lines.append(f"Doze Timers: {json.dumps(doze['timers'])}")
        for ns in ("global", "secure", "system"):
            for k, v in sorted((settings.get(ns) or {}).items()):
                if not filter_terms or any(t in k.lower() for t in filter_terms):
                    lines.append(f"{ns}.{k} = {v}")
        return _cap_output("\n".join(lines), limit=3500)

    elif tool_id == "query_timeline_window":
        filter_text = str(args.get("filter_text") or "").lower().strip()
        limit = min(30, max(5, int(args.get("limit", 15))))
        target_report, err = _resolve_target_report(report, args)
        if err:
            return err
        events = target_report.get("timeline_events") or []
        if not events:
            return f"No persisted timeline events available for R#{target_report['id']}."

        is_other = target_report.get("id") != report.get("id")
        eff_scope = str(args.get("scope") or scope).strip().lower() or scope
        if is_other and eff_scope == "custom":
            eff_scope = "night"
        s_dt, e_dt, _ = telemetry_service.get_effective_telemetry_bounds(
            target_report,
            scope=eff_scope,
            custom_start_str=None if is_other else custom_start,
            custom_end_str=None if is_other else custom_end,
        )
        uid_map = parser.extract_uid_mapping_from_text(target_report.get("summary_text", ""))
        matched = []
        pkg_stats: Dict[str, Dict[str, int]] = {}
        saw_google_tiktok_worker = False
        tok_uid_re = re.compile(r"(?:wakeupap|\+job|\+wake_lock|\+sync|\+gps)=(u\d+a\d+|\d+)")
        for ev in events:
            t_str = ev.get("time_str", "")
            try:
                ev_dt = datetime.fromisoformat(t_str)
            except Exception:
                continue
            if ev_dt < s_dt or ev_dt > e_dt:
                continue
            tokens = ev.get("tokens") or []
            joined = " ".join(tokens)
            # Expand UIDs in tokens for matching
            expanded = joined
            for uid, pkg in uid_map.items():
                if uid in joined:
                    expanded += f" {pkg}"
            if not filter_text or filter_text in expanded.lower():
                matched.append(f"{t_str[5:19]} L{ev.get('level')}: {', '.join(tokens[:4])}")
                if "#tiktokworker#" in joined.lower():
                    for _, pkg in uid_map.items():
                        if pkg.startswith("com.google.") and pkg in expanded:
                            saw_google_tiktok_worker = True
                            break
                for tok in tokens:
                    tm = tok_uid_re.search(tok)
                    if not tm:
                        continue
                    uid = tm.group(1)
                    pkg = uid_map.get(uid) or uid
                    entry = pkg_stats.setdefault(pkg, {"wakeups": 0, "jobs": 0, "wakelocks": 0, "syncs": 0, "gps": 0, "total": 0})
                    if tok.startswith("wakeupap="):
                        entry["wakeups"] += 1
                    elif tok.startswith("+job="):
                        entry["jobs"] += 1
                    elif tok.startswith("+wake_lock="):
                        entry["wakelocks"] += 1
                    elif tok.startswith("+sync="):
                        entry["syncs"] += 1
                    elif tok.startswith("+gps="):
                        entry["gps"] += 1
                    entry["total"] += 1
        lines = [f"[Timeline Events R#{target_report['id']} in {eff_scope} matching '{filter_text or 'ALL'}': {len(matched)} total]"]
        if pkg_stats:
            top_pkgs = sorted(pkg_stats.items(), key=lambda kv: kv[1]["total"], reverse=True)[:10]
            lines.append(f"[Top Active Packages in Window ({len(matched)} matched events)]")
            for pkg, st in top_pkgs:
                friendly = parser.COMMON_APP_LABELS.get(pkg, pkg)
                label = f"{friendly} ({pkg})" if friendly != pkg else pkg
                parts = []
                if st["wakeups"]:
                    parts.append(f"wakeups={st['wakeups']}")
                if st["jobs"]:
                    parts.append(f"jobs={st['jobs']}")
                if st["wakelocks"]:
                    parts.append(f"wakelocks={st['wakelocks']}")
                if st["syncs"]:
                    parts.append(f"syncs={st['syncs']}")
                if st["gps"]:
                    parts.append(f"gps={st['gps']}")
                lines.append(f"  - {label}: {', '.join(parts)}")
        if saw_google_tiktok_worker:
            lines.append(
                "(Note: '#TikTokWorker#' inside com.google.* packages is Google's internal Android WorkManager framework, NOT the TikTok social media app.)"
            )
        lines.extend(matched[:limit])

        st_tl = target_report.get("structured_telemetry") or {}
        if st_tl.get("timeline_rollups"):
            r_sum = parser.summarize_rollups_in_window(
                st_tl.get("timeline_rollups"), s_dt, e_dt, uid_map=uid_map
            )
            bucket_lines = []
            for b in (r_sum.get("buckets") or []):
                w_reasons = b.get("wake_reasons") or {}
                if filter_text:
                    hits = [f"{r}:{c}x" for r, c in w_reasons.items() if filter_text in r.lower()]
                    if not hits and filter_text not in ("cpu", "awake", "cellular", "wifi", "abort"):
                        continue
                else:
                    hits = [f"{r}:{c}x" for r, c in list(w_reasons.items())[:2]]
                awake_m = round((b.get("cpu_awake_ms") or 0) / 60_000.0, 1)
                bucket_lines.append(
                    f"  {b['bucket_start'][5:]}: awake={awake_m}m, wifi_wakes={b.get('wifi_wake_count', 0)}, "
                    f"aborts={b.get('suspend_abort_count', 0)}, cell_tx={b.get('cell_high_tx_count', 0)}"
                    + (f", cell_off={round((b.get('cellular_off_ms') or 0) / 60_000.0, 1)}m" if (b.get('cellular_off_ms') or 0) > 0 else "")
                    + (f", mcast={round((b.get('wifi_multicast_ms') or 0) / 60_000.0, 1)}m" if (b.get('wifi_multicast_ms') or 0) > 0 else "")
                    + (f" | {'; '.join(hits[:3])}" if hits else "")
                )
            if bucket_lines:
                lines.append(f"[15-min Rollup Buckets ({len(bucket_lines)} matching)]")
                lines.extend(bucket_lines[:15])

        return _cap_output("\n".join(lines), limit=3500)

    elif tool_id == "compare_with_previous_reports":
        count = min(20, max(1, int(args.get("count", 4))))
        eff_scope = str(args.get("scope") or scope).strip().lower() or scope
        scope_label = eff_scope
        if eff_scope == "custom":
            if custom_start and custom_end:
                scope_label = f"custom {custom_start}-{custom_end}"
            else:
                eff_scope = "night"
                scope_label = "night fallback"
        cur_id = report["id"]
        dev_key = agent_brain.normalize_device_key(report.get("device_info", ""))
        summaries = db.get_all_reports_summary()
        prev_ids = [
            s["id"] for s in summaries
            if s["id"] < cur_id and agent_brain.normalize_device_key(s.get("device_info", "")) == dev_key
        ][:count]
        if not prev_ids:
            return "No earlier reports found for this device in the database."

        prev_reports = [db.get_report_by_id(pid) for pid in prev_ids]
        prev_reports = [r for r in prev_reports if r]
        cur_ts = agent_brain._parse_report_ts(report.get("timestamp_str", ""))

        def _fmt_short_ts(ts_str: str) -> str:
            dt = agent_brain._parse_report_ts(ts_str or "")
            if dt:
                return dt.strftime("%Y-%m-%d %H:%M")
            parts = str(ts_str or "").strip().split()
            if len(parts) >= 5:
                return f"{parts[0]}-{parts[1]}-{parts[2]} {parts[3]}:{parts[4]}"
            return str(ts_str or "?")

        def _fmt_short_wakeup(w: Dict[str, Any]) -> str:
            reason = str(w.get("reason") or w.get("name") or "?")
            reason = re.sub(r'^Abort:\s*Pending Wakeup Sources:\s*', '', reason).strip()
            dur = re.sub(r'\s*\d+ms$', '', str(w.get("duration_str") or "?")).strip()
            return f"{reason} ({w.get('count', 0)}x, {dur})"

        def _fmt_summary_line(rep: Dict[str, Any], is_current: bool = False) -> str:
            payload = telemetry_service.build_telemetry_payload(
                rep,
                scope=eff_scope,
                custom_start=custom_start if eff_scope == "custom" else None,
                custom_end=custom_end if eff_scope == "custom" else None,
            )
            k = payload.get("kpis") or {}
            wf = payload.get("window_forensics") or {}
            ts_short = _fmt_short_ts(rep.get("timestamp_str", ""))
            tag = "CURRENT " if is_current else ""
            dur = float(k.get("duration_hrs", 0) or 0)
            chg = "Y" if k.get("charging_detected") else "N"
            st = rep.get("structured_telemetry") or {}
            apps = [a for a in (st.get("apps") or []) if (a.get("total_mah") or 0) > 0][:2]
            top_app_str = ", ".join(
                f"{(a.get('package') or a.get('friendly') or a.get('uid')).split('.')[-1]}({a.get('total_mah', 0):.0f}mAh)"
                for a in apps
            ) or "none"
            wf_wakes = (wf.get("top_wake_reasons") or [])[:1]
            if wf_wakes:
                wake_str = f"{wf_wakes[0]['reason']} ({wf_wakes[0]['count']}x)"
            else:
                wakes = (st.get("wakeup_reasons") or [])[:1]
                wake_str = _fmt_short_wakeup(wakes[0]) if wakes else "none"
            forensic_str = ""
            if wf.get("cpu_awake_pct") is not None:
                forensic_str += f", awake={wf['cpu_awake_pct']}%, wifi_wakes={wf.get('wifi_wakeups_per_hr', 0)}/hr"
                if (wf.get("cellular_off_pct") or 0) > 0:
                    forensic_str += f", cell_off={wf['cellular_off_pct']}%"
                if wf.get("wifi_connected_pct") is not None and ((wf.get("cellular_off_pct") or 0) > 0 or wf.get("wifi_connected_pct", 0) > 0):
                    forensic_str += f", wifi_conn={wf['wifi_connected_pct']}%"
                if (wf.get("wifi_multicast_pct") or 0) > 0:
                    forensic_str += f", mcast={wf['wifi_multicast_pct']}%"
            reset_tag = " [STATS RESET]" if wf.get("stats_reset_detected") else ""
            meta_parts: List[str] = []
            os_build = agent_brain.parse_device_metadata(rep.get("device_info", "")).get("os_build") or ""
            if os_build:
                meta_parts.append(f"build={os_build}")
            cfg = rep.get("config_snapshot") or {}
            if cfg.get("source") == "bugreport":
                mob = ((cfg.get("settings") or {}).get("global") or {}).get("mobile_data_always_on", "?")
                appops = cfg.get("appops") or {}
                ign_cnt = len(
                    set((appops.get("run_in_background_ignore") or []) + (appops.get("run_any_in_background_ignore") or []))
                )
                meta_parts.append(f"mob={mob}, ign={ign_cnt}")
            locks = [
                l.get("package")
                for l in ((st.get("wifi_multicast_forensics") or {}).get("locks_held") or [])
                if l.get("package")
            ]
            if locks:
                meta_parts.append(f"locks={locks}")
            meta_str = (" | " + ", ".join(meta_parts)) if meta_parts else ""
            return (
                f"- {tag}R#{rep['id']} [{ts_short}]{reset_tag}: rate={k.get('rate_per_hr', 0):.2f}%/hr, "
                f"drop={k.get('drop_pct', 0)}% ({dur:.1f}h), screen_off={k.get('screen_off_rate_per_hr', k.get('rate_per_hr', 0)):.2f}%/hr, "
                f"chg={chg}{forensic_str} | top={top_app_str} | wake={wake_str}{meta_str}"
            )

        def _fmt_detail_block(rep: Dict[str, Any], label_prefix: str) -> List[str]:
            payload = telemetry_service.build_telemetry_payload(
                rep,
                scope=eff_scope,
                custom_start=custom_start if eff_scope == "custom" else None,
                custom_end=custom_end if eff_scope == "custom" else None,
            )
            k = payload.get("kpis") or {}
            block = [
                f"{label_prefix}: rate={k.get('rate_per_hr', 0):.2f}%/hr, drop={k.get('drop_pct', 0)}%, "
                f"screen_off={k.get('screen_off_rate_per_hr', k.get('rate_per_hr', 0)):.2f}%/hr, "
                f"charging={bool(k.get('charging_detected'))}"
            ]
            st = rep.get("structured_telemetry") or {}
            apps = [a for a in (st.get("apps") or []) if (a.get("total_mah") or 0) > 0][:4]
            if apps:
                app_strs = []
                for a in apps:
                    nm = a.get("package") or a.get("friendly") or a.get("uid")
                    extra = f", fgs={a.get('fgs_mah'):.1f}" if (a.get("fgs_mah") or 0) >= 5 else ""
                    app_strs.append(f"{nm} ({a.get('total_mah', 0):.1f}mAh{extra})")
                block.append("    Top apps: " + ", ".join(app_strs))
            wakes = (st.get("wakeup_reasons") or [])[:3]
            if wakes:
                block.append("    Top wakeups: " + "; ".join(_fmt_short_wakeup(w) for w in wakes))
            cfg = rep.get("config_snapshot") or {}
            if cfg.get("source") == "bugreport":
                mob = ((cfg.get("settings") or {}).get("global") or {}).get("mobile_data_always_on", "?")
                wl = (cfg.get("doze") or {}).get("whitelist_user_apps") or []
                run_any = (cfg.get("appops") or {}).get("run_any_in_background_ignore") or []
                block.append(f"    Config: mobile_data_always_on={mob}, doze_user_wl={wl}, appops_run_any_ignore={len(run_any)}")
            return block

        # Tier 1: Compact 1-line summary for ALL requested reports first (never truncated)
        lines = [f"[Comparison vs {len(prev_reports)} Previous Reports for {dev_key} ({scope_label})]"]
        lines.append(_fmt_summary_line(report, is_current=True))
        for pr in prev_reports:
            lines.append(_fmt_summary_line(pr, is_current=False))

        # Tier 2: Config diff + inter-report WLAN RX delta + detailed breakdown for CURRENT and up to 3 previous reports
        if prev_reports:
            cur_wlan = (((report.get("structured_telemetry") or {}).get("wifi_multicast_forensics") or {}).get("wlan_wake_reasons") or {})
            prev_wlan = (((prev_reports[0].get("structured_telemetry") or {}).get("wifi_multicast_forensics") or {}).get("wlan_wake_reasons") or {})
            if cur_wlan and prev_wlan:
                du = int(cur_wlan.get("rx_unicast", 0)) - int(prev_wlan.get("rx_unicast", 0))
                dm = int(cur_wlan.get("rx_multicast", 0)) - int(prev_wlan.get("rx_multicast", 0))
                db_cnt = int(cur_wlan.get("rx_broadcast", 0)) - int(prev_wlan.get("rx_broadcast", 0))
                dtot = du + dm + db_cnt
                if du >= 0 and dm >= 0 and db_cnt >= 0 and dtot > 0:
                    upct = round((du / dtot) * 100.0, 1)
                    lines.append(
                        f"\n[Inter-Report WLAN RX Wake Delta (R#{prev_reports[0]['id']} -> R#{cur_id}, since-boot counters): "
                        f"+{dtot:,} total (+{du:,} unicast [{upct}%], +{db_cnt:,} broadcast, +{dm:,} multicast)]"
                    )
            lines.append(f"\n[Config Diff R#{prev_reports[0]['id']} -> R#{cur_id}]")
            lines.extend(_diff_config_snapshots(prev_reports[0].get("config_snapshot") or {}, report.get("config_snapshot") or {}))

            if len(prev_reports) >= 2:
                chrono_reps = list(reversed(prev_reports)) + [report]
                transitions: List[str] = []

                def _cfg_state(r_item: Dict[str, Any]) -> Dict[str, Any]:
                    c = r_item.get("config_snapshot") or {}
                    sg = (c.get("settings") or {}).get("global") or {}
                    ss = (c.get("settings") or {}).get("secure") or {}
                    ao = c.get("appops") or {}
                    ign_set = set((ao.get("run_in_background_ignore") or []) + (ao.get("run_any_in_background_ignore") or []))
                    return {
                        "has_cfg": c.get("source") == "bugreport",
                        "build": agent_brain.parse_device_metadata(r_item.get("device_info", "")).get("os_build") or "",
                        "mob": sg.get("mobile_data_always_on"),
                        "aod": ss.get("doze_always_on"),
                        "wscan": sg.get("wifi_scan_always_enabled"),
                        "bscan": sg.get("ble_scan_always_enabled"),
                        "ign": ign_set,
                    }

                prev_s = _cfg_state(chrono_reps[0])
                for nxt in chrono_reps[1:]:
                    cur_s = _cfg_state(nxt)
                    prev_rid = chrono_reps[chrono_reps.index(nxt) - 1]["id"]
                    diffs: List[str] = []
                    if prev_s["build"] and cur_s["build"] and prev_s["build"] != cur_s["build"]:
                        diffs.append(f"build {prev_s['build']} -> {cur_s['build']}")
                    if prev_s["has_cfg"] and cur_s["has_cfg"]:
                        for fld, lbl in (
                            ("mob", "mobile_data_always_on"),
                            ("aod", "doze_always_on"),
                            ("wscan", "wifi_scan_always_enabled"),
                            ("bscan", "ble_scan_always_enabled"),
                        ):
                            if prev_s[fld] is not None and cur_s[fld] is not None and prev_s[fld] != cur_s[fld]:
                                diffs.append(f"{lbl}: {prev_s[fld]} -> {cur_s[fld]}")
                        added_ign = sorted(cur_s["ign"] - prev_s["ign"])
                        removed_ign = sorted(prev_s["ign"] - cur_s["ign"])
                        if added_ign:
                            diffs.append(f"AppOps +[{', '.join(added_ign[:6])}{'...' if len(added_ign) > 6 else ''}]")
                        if removed_ign:
                            diffs.append(f"AppOps -[{', '.join(removed_ign[:6])}{'...' if len(removed_ign) > 6 else ''}]")
                    if diffs:
                        transitions.append(f"- R#{prev_rid} -> R#{nxt['id']}: " + "; ".join(diffs))
                    prev_s = cur_s

                lines.append("\n[Historical Config & Build Transitions]")
                if transitions:
                    lines.extend(transitions)
                else:
                    lines.append(
                        f"No changes in OS build, mobile_data_always_on, AOD, scan toggles, or AppOps across R#{chrono_reps[0]['id']}..R#{cur_id} "
                        f"(these settings were already active before R#{chrono_reps[0]['id']})."
                    )

        lines.append("\n[Detailed Breakdown (Recent Reports)]")
        lines.extend(_fmt_detail_block(report, f"- CURRENT R#{cur_id} [{_fmt_short_ts(report.get('timestamp_str', ''))}]"))
        for pr in prev_reports[:3]:
            pr_ts = agent_brain._parse_report_ts(pr.get("timestamp_str", ""))
            gap_str = ""
            if cur_ts and pr_ts:
                delta_h = round((cur_ts - pr_ts).total_seconds() / 3600.0, 1)
                gap_str = f" ({delta_h}h earlier)"
            lines.extend(_fmt_detail_block(pr, f"- R#{pr['id']} [{_fmt_short_ts(pr.get('timestamp_str', ''))}{gap_str}]"))

        return _cap_output("\n".join(lines), limit=5200)

    elif tool_id == "compare_package_history":
        target = str(args.get("package_or_uid") or args.get("package") or "").strip().lower()
        if not target:
            return "Error: package_or_uid argument is required."
        count = min(15, max(1, int(args.get("count", 7))))
        cur_id = report["id"]
        dev_key = agent_brain.normalize_device_key(report.get("device_info", ""))
        summaries = db.get_all_reports_summary()
        prev_ids = [
            s["id"] for s in summaries
            if s["id"] < cur_id and agent_brain.normalize_device_key(s.get("device_info", "")) == dev_key
        ][:count]
        reps = [report] + [r for r in (db.get_report_by_id(pid) for pid in prev_ids) if r]

        lines = [f"[Package History '{target}' across {len(reps)} reports for {dev_key}]"]
        for idx_r, rep in enumerate(reps):
            dt = agent_brain._parse_report_ts(rep.get("timestamp_str", ""))
            ts_short = dt.strftime("%Y-%m-%d %H:%M") if dt else str(rep.get("timestamp_str") or "?")
            st = rep.get("structured_telemetry") or {}
            cfg = rep.get("config_snapshot") or {}
            appops_pkgs = (cfg.get("appops") or {}).get("packages") or {}
            wl_users = set((cfg.get("doze") or {}).get("whitelist_user_apps") or [])
            matched_apps = [
                a for a in (st.get("apps") or [])
                if target in (a.get("package") or "").lower()
                or target in (a.get("uid") or "").lower()
                or target in (a.get("friendly") or "").lower()
            ]
            matched_pkgs = [p for p in appops_pkgs.keys() if target in p.lower()]
            tag = "CURRENT " if idx_r == 0 else ""

            # In-window Battery History rollup check for this package
            eff_sc = scope if (idx_r == 0 and scope != "custom") else ("night" if scope == "custom" else scope)
            s_dt, e_dt, _ = telemetry_service.get_effective_telemetry_bounds(
                rep, scope=eff_sc,
                custom_start_str=custom_start if idx_r == 0 else None,
                custom_end_str=custom_end if idx_r == 0 else None,
            )
            uid_map_r = parser.extract_uid_mapping_from_text(rep.get("summary_text", ""))
            r_sum = parser.summarize_rollups_in_window(st.get("timeline_rollups"), s_dt, e_dt, uid_map=uid_map_r)
            cov_r = parser.evaluate_stats_coverage(st, {}, s_dt, e_dt, rollup_summary=r_sum)
            reset_note = " [post-reset cycle]" if cov_r.get("stats_reset_detected") else ""
            hist_act_str = ""
            for uid_k, act in (r_sum.get("app_activity") or {}).items():
                if target in (act.get("package") or "").lower() or target in uid_k.lower() or target in (act.get("friendly") or "").lower():
                    hist_act_str = (
                        f" | {eff_sc}_hist(wakeupap={act['wakeupap']}, wl={act['wakelock']}, "
                        f"job={act['job']}, sync={act['sync']}, gps={act['gps']}, span={act['first_bucket'][11:]}..{act['last_bucket'][11:]})"
                    )
                    break
            if not hist_act_str and r_sum:
                hist_act_str = f" | {eff_sc}_hist(0 events)"

            if matched_apps:
                a = matched_apps[0]
                pkg_name = a.get("package") or (matched_pkgs[0] if matched_pkgs else "")
                ops = appops_pkgs.get(pkg_name, {}) if pkg_name else {}
                wl_flag = pkg_name in wl_users if pkg_name else False
                wls = [
                    w for w in (st.get("partial_wakelocks") or [])
                    if target in (w.get("package") or "").lower()
                    or target in (w.get("uid") or "").lower()
                    or target in (w.get("tag") or "").lower()
                ]
                wl_str = f" | wl={wls[0]['tag']} ({wls[0]['duration_str']})" if wls else ""
                lines.append(
                    f"- {tag}R#{rep['id']} [{ts_short}]{reset_note}: total={a.get('total_mah', 0):.2f}mAh "
                    f"(screen_off={a.get('screen_off_mah', 0):.2f}, fgs={a.get('fgs_mah', 0):.2f}, bg={a.get('bg_mah', 0):.2f}) "
                    f"| DozeWL={wl_flag} | AppOps={json.dumps(ops)}{wl_str}{hist_act_str}"
                )
            else:
                lines.append(f"- {tag}R#{rep['id']} [{ts_short}]{reset_note}: no significant drain recorded{hist_act_str}")
        return _cap_output("\n".join(lines), limit=3200)

    elif tool_id == "get_scope_telemetry":
        eff_scope = str(args.get("scope") or scope).strip().lower()
        if eff_scope not in ("all", "night", "screen_off", "custom"):
            eff_scope = "night"
        target_report, err = _resolve_target_report(report, args)
        if err:
            return err
        is_other = target_report.get("id") != report.get("id")
        if is_other and eff_scope == "custom":
            eff_scope = "night"
        payload = telemetry_service.build_telemetry_payload(
            target_report,
            scope=eff_scope,
            custom_start=None if is_other else custom_start,
            custom_end=None if is_other else custom_end,
        )
        k = payload.get("kpis") or {}
        lines = [
            f"[Scope Telemetry R#{target_report['id']} ({eff_scope})]",
            f"Window: {k.get('start_time')} -> {k.get('end_time')} ({k.get('duration_hrs')}h)",
            f"Drain: {k.get('rate_per_hr', 0):.2f}%/hr | Drop: {k.get('drop_pct', 0)}% ({k.get('start_level')}%->{k.get('end_level')}%) | "
            f"Screen-off: {k.get('screen_off_rate_per_hr', 0):.2f}%/hr | Screen-on: {k.get('screen_on_minutes', 0)}m | Charging: {bool(k.get('charging_detected'))}",
        ]
        top_consumers = (payload.get("top_consumers") or [])[:5]
        if top_consumers:
            lines.append("Top Consumers: " + ", ".join(f"{c.get('Component')} ({float(c.get('mAh', 0)):.1f} mAh)" for c in top_consumers))
        return _cap_output("\n".join(lines), limit=1500)

    elif tool_id == "search_brain":
        dev_key = agent_brain.normalize_device_key(report.get("device_info", ""))
        query = str(args.get("query") or "")
        cat = args.get("category")
        inc_arch = bool(args.get("include_archived", False))
        hits = agent_brain.search_brain(dev_key, query=query, category=cat, include_archived=inc_arch, limit=8)
        if not hits:
            return f"No Tier-2 Brain memories matched '{query}' for {dev_key}."
        lines = [f"[Tier-2 Brain Search '{query}' ({len(hits)} hits)]"]
        for h in hits:
            lines.append(
                f"- [{h['category']}] {h['entity_key']}: {h['summary']} "
                f"(occ={h['occurrence_count']}, status={h['status']}, last=R#{h.get('last_seen_report_id')})"
            )
        return _cap_output("\n".join(lines), limit=3500)

    elif tool_id == "inspect_saved_diagnoses":
        dev_key = agent_brain.normalize_device_key(report.get("device_info", ""))
        if args.get("list_recent"):
            summaries = db.get_all_reports_summary(device_key=dev_key)[:5]
            lines = [f"[Recent Saved AI Reports for {dev_key}]"]
            for s in summaries:
                arts = db.list_report_artifacts(s["id"])
                if not arts:
                    lines.append(f"- R#{s['id']} ({s.get('custom_name')}): no saved AI reports")
                else:
                    brief = ", ".join(f"{a['scope']} v{a['version']} ({a['mode']})" for a in arts[:6])
                    lines.append(f"- R#{s['id']} ({s.get('custom_name')}): {brief}")
            return _cap_output("\n".join(lines), limit=2500)

        target_rep, err = _resolve_target_report(report, args)
        if err:
            return err
        target_rid = int(target_rep["id"])
        req_scope = (args.get("scope") or "").strip().lower() or None
        req_mode = (args.get("mode") or "all").strip().lower()
        if req_mode not in ("all", "one_shot", "interactive"):
            req_mode = "all"
        req_ver = args.get("version")
        if req_ver is not None:
            try:
                req_ver = int(req_ver)
            except Exception:
                return f"Invalid version: {req_ver}"

        artifacts = db.list_report_artifacts(target_rid, scope=req_scope)
        if req_mode != "all":
            artifacts = [a for a in artifacts if (a.get("mode") or "").lower() == req_mode]
        if not artifacts:
            scope_note = f" for scope '{req_scope}'" if req_scope else ""
            mode_note = f" ({req_mode})" if req_mode != "all" else ""
            return f"No saved AI diagnostic reports{mode_note} found for Report #{target_rid}{scope_note}."

        lines = [f"[Saved AI Reports for Report #{target_rid} ({len(artifacts)} matching versions)]"]
        for a in artifacts[:10]:
            lines.append(
                f"- {a['scope']} v{a['version']} ({a['mode']}, {a['created_at']}): {a['title']}"
            )

        selected = None
        if req_ver is not None:
            selected = next((a for a in artifacts if a["version"] == req_ver), None)
            if not selected:
                lines.append(f"\nRequested version v{req_ver} not found; showing latest available.")
        if not selected:
            selected = artifacts[0]

        lines.append(
            f"\n--- Content of {selected['scope']} v{selected['version']} ({selected['mode']}) ---\n"
            f"{selected.get('content_md', '')}"
        )
        return _cap_output("\n".join(lines), limit=3500)

    elif tool_id == "list_bugreport_services":
        target_rep, err = _resolve_target_report(report, args)
        if err:
            return err
        arch_path = bugreport_archive.resolve_report_archive_path(target_rep)
        if not arch_path:
            return f"Raw bugreport archive is not retained on disk for R#{target_rep['id']}. Use DB telemetry tools instead."
        svcs = bugreport_archive.list_services(arch_path, filter_text=args.get("filter_text"))
        if not svcs:
            return f"No matching services found in R#{target_rep['id']}."
        lines = [f"[Raw Bugreport Services in R#{target_rep['id']} ({len(svcs)} matched)]"]
        for s in svcs[:60]:
            lines.append(f"- {s['service']} (~{s.get('line_count', 0)} lines)")
        if len(svcs) > 60:
            lines.append(f"... (+{len(svcs) - 60} more; pass filter_text to narrow)")
        return _cap_output("\n".join(lines), limit=2200)

    elif tool_id == "inspect_bugreport_service":
        target_rep, err = _resolve_target_report(report, args)
        if err:
            return err
        arch_path = bugreport_archive.resolve_report_archive_path(target_rep)
        if not arch_path:
            return f"Raw bugreport archive is not retained on disk for R#{target_rep['id']}. Use DB telemetry tools instead."
        svc_name = str(args.get("service_name") or "").strip()
        if not svc_name:
            return "Error: service_name is required."
        res = bugreport_archive.inspect_service(
            arch_path,
            service_name=svc_name,
            filter_regex=args.get("filter_regex"),
            max_lines=int(args.get("max_lines") or 80),
            offset_lines=int(args.get("offset_lines") or 0),
        )
        if res.get("error"):
            sugg = res.get("suggestions") or []
            sugg_str = f" Suggestions: {', '.join(sugg)}" if sugg else ""
            return f"{res['error']}{sugg_str}"
        hdr = (
            f"[Service '{res['service']}' in R#{target_rep['id']} | "
            f"lines={res['returned_lines']}/{res['matched_lines']} matched (total {res['total_lines']}, offset={res['offset_lines']})]"
        )
        body = "\n".join(res.get("lines") or []) or "(0 matching lines)"
        return _cap_output(f"{hdr}\n{body}", limit=4000)

    elif tool_id == "search_bugreport":
        target_rep, err = _resolve_target_report(report, args)
        if err:
            return err
        arch_path = bugreport_archive.resolve_report_archive_path(target_rep)
        if not arch_path:
            return f"Raw bugreport archive is not retained on disk for R#{target_rep['id']}. Use DB telemetry tools instead."
        pat = str(args.get("pattern") or "").strip()
        if not pat:
            return "Error: pattern is required."
        res = bugreport_archive.search_bugreport(
            arch_path,
            pattern=pat,
            service_hint=args.get("service_hint"),
            max_matches=int(args.get("max_matches") or 40),
        )
        if res.get("error"):
            return res["error"]
        matches = res.get("matches") or []
        if not matches:
            return f"No matches for '{pat}' in R#{target_rep['id']}."
        lines = [f"[Raw Bugreport Search '{pat}' in R#{target_rep['id']} ({len(matches)} matches)]"]
        for m in matches:
            lines.append(f"[{m['service']}:{m['line_no']}] {m['text']}")
        return _cap_output("\n".join(lines), limit=3800)

    elif tool_id == "manage_experiment":
        dev_key = agent_brain.normalize_device_key(report.get("device_info", ""))
        op = str(args.get("operation") or "list").strip().lower()
        if op == "list":
            exps = db.list_experiments(dev_key)
            if not exps:
                return f"No experiments tracked yet for {dev_key}."
            lines = [f"[Experiments for {dev_key} ({len(exps)})]"]
            for e in exps[:15]:
                verdict = f" | Verdict: {e['verdict_summary']}" if e.get("verdict_summary") else ""
                lines.append(
                    f"- E#{e['id']} [{e['status'].upper()}] {e['title']}: {e['hypothesis']}"
                    f" (baseline=R#{e.get('baseline_report_id') or '?'}{verdict})"
                )
            return _cap_output("\n".join(lines), limit=2800)
        if op == "propose":
            title = str(args.get("title") or "").strip()
            hyp = str(args.get("hypothesis") or "").strip()
            if not title or not hyp:
                return "Error: title and hypothesis are required to propose an experiment."
            exp = db.create_experiment(
                device_key=dev_key,
                title=title,
                hypothesis=hyp,
                action_taken=str(args.get("action_taken") or ""),
                target_metrics=args.get("target_metrics") if isinstance(args.get("target_metrics"), dict) else {},
                baseline_report_id=report.get("id"),
                status="proposed",
            )
            return f"Created proposed experiment E#{exp['id']}: {exp['title']} (baseline R#{report.get('id')})."
        if op == "activate":
            eid = args.get("experiment_id")
            if not eid:
                return "Error: experiment_id is required."
            exp = db.get_experiment(int(eid))
            if not exp or exp.get("device_key") != dev_key:
                return f"Experiment E#{eid} not found for {dev_key}."
            upd = db.update_experiment(int(eid), status="active", action_taken=args.get("action_taken"))
            return f"Activated experiment E#{upd['id']}: {upd['title']}."
        if op == "evaluate":
            eid = args.get("experiment_id")
            if not eid:
                return "Error: experiment_id is required."
            exp = db.get_experiment(int(eid))
            if not exp or exp.get("device_key") != dev_key:
                return f"Experiment E#{eid} not found for {dev_key}."
            verdict_st = str(args.get("status") or "partial").strip().lower()
            if verdict_st not in ("passed", "partial", "failed"):
                verdict_st = "partial"
            upd = db.update_experiment(
                int(eid),
                status=verdict_st,
                verdict_report_id=report.get("id"),
                verdict_summary=str(args.get("verdict_summary") or "").strip(),
            )
            return f"Evaluated E#{upd['id']} as {upd['status'].upper()} on R#{report.get('id')}: {upd.get('verdict_summary')}"
        if op == "abandon":
            eid = args.get("experiment_id")
            if not eid:
                return "Error: experiment_id is required."
            exp = db.get_experiment(int(eid))
            if not exp or exp.get("device_key") != dev_key:
                return f"Experiment E#{eid} not found for {dev_key}."
            upd = db.update_experiment(int(eid), status="abandoned", verdict_summary=str(args.get("verdict_summary") or "Abandoned by user/advisor."))
            return f"Abandoned experiment E#{upd['id']}: {upd['title']}."
        return f"Unsupported manage_experiment operation: {op}"

    elif tool_id == "adb_inspect":
        dev_key = agent_brain.normalize_device_key(report.get("device_info", ""))
        cmd = str(args.get("command") or "").strip()
        filter_rx = args.get("filter_regex")
        norm_cmd_lower = re.sub(r"\s+", " ", cmd.lower())
        is_wifi_mcast_query = (
            norm_cmd_lower == "dumpsys wifi multicast"
            or (norm_cmd_lower == "dumpsys wifi" and filter_rx and "multicast" in str(filter_rx).lower())
        )
        if norm_cmd_lower == "dumpsys wifi multicast":
            cmd = "dumpsys wifi"
        if is_wifi_mcast_query:
            filter_rx = (
                "mInIdleMode|mStaFrequency|Dump of WifiMulticastLockManager|mMulticastEnabled|"
                "mMulticastDisabled|Active lock owners|Inactive lock owners|Multicaster\\{|"
                "Multicast Locks held|lockTag="
            )
        try:
            res = adb_service.run_inspect(
                cmd,
                device_key=dev_key,
                serial=args.get("serial"),
                filter_regex=filter_rx,
                max_lines=int(args.get("max_lines") or 80),
            )
        except ValueError as ve:
            return f"ADB inspect rejected: {ve}"
        if not res.get("success"):
            return f"ADB inspect failed: {res.get('error') or res.get('stderr') or 'Unknown error'}"
        raw_lines = res.get("lines") or []
        hdr = f"[ADB Inspect ({res['serial']}): `{res['command']}` | {len(raw_lines)}/{res['total_matched_lines']} lines]"
        uid_map = parser.extract_uid_mapping_from_text(report.get("summary_text", "")) if is_wifi_mcast_query else {}
        structured = _summarize_live_wifi_multicast(raw_lines, uid_map=uid_map) if is_wifi_mcast_query else None
        body = structured or ("\n".join(raw_lines) or "(empty output)")
        return _cap_output(f"{hdr}\n{body}", limit=3800)

    elif tool_id == "adb_execute":
        dev_key = agent_brain.normalize_device_key(report.get("device_info", ""))
        cmd = str(args.get("command") or "").strip()
        prot = agent_brain.get_protected_packages(dev_key)
        try:
            res = adb_service.run_execute(
                cmd,
                device_key=dev_key,
                serial=args.get("serial"),
                protected_packages=prot,
            )
        except ValueError as ve:
            return f"ADB execute rejected: {ve}"
        if not res.get("success"):
            return f"ADB execute failed: {res.get('error') or res.get('output') or 'Unknown error'}"
        return _cap_output(f"[ADB Executed ({res['serial']}): `{res['command']}`]\n{res.get('output', '')}", limit=1500)

    elif tool_id == "web_search":
        query = str(args.get("query") or "").strip()
        if not query:
            return "Error: query argument is required for web_search."
        res = web_search.search_battery_knowledge(query, max_results=4, max_chars=1200)
        return _cap_output(f"[Web Search: '{query}']\n{res['summary']}")

    return f"Unknown tool: {tool_id}"
