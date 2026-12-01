import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

import db
import parser
import telemetry_service
import agent_brain
import web_search


MAX_TOOL_OUTPUT_CHARS = 1500

TOOL_REGISTRY: Dict[str, Dict[str, Any]] = {
    "inspect_package_details": {
        "id": "inspect_package_details",
        "name": "Inspect Package Config & Power",
        "description": "Look up exact AppOps (RUN_IN_BACKGROUND, RUN_ANY_IN_BACKGROUND, WAKE_LOCK, START_FOREGROUND), Standby Bucket, Doze whitelist, mAh breakdown, and partial wakelocks for a package or UID.",
        "category": "telemetry",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {"package_or_uid": "string"},
    },
    "inspect_system_settings": {
        "id": "inspect_system_settings",
        "name": "Inspect System Settings & Doze",
        "description": "Query point-in-time global/secure/system settings, Doze timers, and NetPolicy from the bugreport snapshot.",
        "category": "telemetry",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {"keys": "optional list of setting names or substring filter"},
    },
    "query_timeline_window": {
        "id": "query_timeline_window",
        "name": "Query Timeline Events",
        "description": "Filter persisted Battery History events (wakeups, wakelocks, jobs, gps, screen) inside the active window by package/tag.",
        "category": "telemetry",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {"filter_text": "optional string", "limit": "optional int (default 15)"},
    },
    "compare_with_previous_reports": {
        "id": "compare_with_previous_reports",
        "name": "Compare With Previous Reports",
        "description": "Diff config snapshots, standby rates, and top drainers against previous reports for this device, including calendar dates and elapsed time gaps.",
        "category": "history",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {"count": "optional int (default 3, max 8)"},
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
        "description": "List or read previously generated One-Shot or Interactive AI diagnostic reports (and their versions) for this report or another report ID.",
        "category": "history",
        "requires_network": False,
        "default_policy": "auto",
        "args_schema": {
            "report_id": "optional int (defaults to current report)",
            "scope": "optional string (all|night|screen_off|custom)",
            "version": "optional int (defaults to latest)",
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
    if session_overrides:
        if session_overrides.get(tool_id) == "session_auto":
            return "auto"
        for k, v in session_overrides.items():
            if k in TOOL_REGISTRY and v in ("auto", "ask", "disabled"):
                policies[k] = v

    base_pol = policies.get(tool_id, TOOL_REGISTRY[tool_id]["default_policy"])
    if base_pol == "disabled":
        return "disabled"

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


def _cap_output(text: str) -> str:
    if len(text) <= MAX_TOOL_OUTPUT_CHARS:
        return text
    return text[: MAX_TOOL_OUTPUT_CHARS - 35] + "\n... [truncated for token economy]"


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

        cfg = report.get("config_snapshot") or {}
        st = report.get("structured_telemetry") or {}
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

        lines = [f"[Package Inspection: '{target}']"]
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
        return _cap_output("\n".join(lines))

    elif tool_id == "inspect_system_settings":
        keys_arg = args.get("keys")
        cfg = report.get("config_snapshot") or {}
        if not cfg:
            return "No bugreport-native config_snapshot extracted for this report."
        settings = cfg.get("settings") or {}
        doze = cfg.get("doze") or {}
        netp = cfg.get("netpolicy") or {}

        filter_terms = []
        if isinstance(keys_arg, list):
            filter_terms = [str(k).lower().strip() for k in keys_arg if k]
        elif isinstance(keys_arg, str) and keys_arg.strip():
            filter_terms = [k.lower().strip() for k in keys_arg.split(",") if k.strip()]

        lines = [f"[System Settings Snapshot (DozeDeep={doze.get('deep_enabled')}, UserWL={doze.get('whitelist_user_apps')}, RestrictBG={netp.get('restrict_background')})]"]
        if doze.get("timers"):
            lines.append(f"Doze Timers: {json.dumps(doze['timers'])}")
        for ns in ("global", "secure", "system"):
            for k, v in sorted((settings.get(ns) or {}).items()):
                if not filter_terms or any(t in k.lower() for t in filter_terms):
                    lines.append(f"{ns}.{k} = {v}")
        return _cap_output("\n".join(lines))

    elif tool_id == "query_timeline_window":
        filter_text = str(args.get("filter_text") or "").lower().strip()
        limit = min(30, max(5, int(args.get("limit", 15))))
        events = report.get("timeline_events") or []
        if not events:
            return "No persisted timeline events available for this report."

        s_dt, e_dt, _ = telemetry_service.get_effective_telemetry_bounds(
            report, scope=scope, custom_start_str=custom_start, custom_end_str=custom_end
        )
        uid_map = parser.extract_uid_mapping_from_text(report.get("summary_text", ""))
        matched = []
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
        lines = [f"[Timeline Events in {scope} matching '{filter_text or 'ALL'}': {len(matched)} total]"]
        lines.extend(matched[:limit])
        return _cap_output("\n".join(lines))

    elif tool_id == "compare_with_previous_reports":
        count = min(8, max(1, int(args.get("count", 3))))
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

        lines = [f"[Comparison vs {len(prev_reports)} Previous Reports for {dev_key}]"]
        for pr in prev_reports:
            pr_ts = agent_brain._parse_report_ts(pr.get("timestamp_str", ""))
            gap_str = ""
            if cur_ts and pr_ts:
                delta_h = round((cur_ts - pr_ts).total_seconds() / 3600.0, 1)
                gap_str = f" ({delta_h}h earlier)"
            payload = telemetry_service.build_telemetry_payload(pr, scope=scope)
            k = payload.get("kpis") or {}
            lines.append(
                f"- R#{pr['id']} {pr.get('custom_name')} [{pr.get('timestamp_str')}{gap_str}]: "
                f"rate={k.get('rate_per_hr', 0):.2f}%/hr, drop={k.get('drop_pct', 0)}%, "
                f"screen_off_rate={k.get('screen_off_rate_per_hr', k.get('rate_per_hr', 0)):.2f}%/hr"
            )
            p_cfg = pr.get("config_snapshot") or {}
            if p_cfg.get("source") == "bugreport":
                mob = ((p_cfg.get("settings") or {}).get("global") or {}).get("mobile_data_always_on", "?")
                wl = (p_cfg.get("doze") or {}).get("whitelist_user_apps") or []
                lines.append(f"    Config: mobile_data_always_on={mob}, doze_user_wl={wl}")
        return _cap_output("\n".join(lines))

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
        return _cap_output("\n".join(lines))

    elif tool_id == "inspect_saved_diagnoses":
        raw_rid = args.get("report_id")
        try:
            target_rid = int(raw_rid) if raw_rid is not None else int(report["id"])
        except Exception:
            return f"Invalid report_id: {raw_rid}"
        req_scope = (args.get("scope") or "").strip().lower() or None
        req_ver = args.get("version")
        if req_ver is not None:
            try:
                req_ver = int(req_ver)
            except Exception:
                return f"Invalid version: {req_ver}"

        if target_rid != report.get("id"):
            target_rep = db.get_report_by_id(target_rid)
            if not target_rep:
                return f"Report #{target_rid} not found."

        artifacts = db.list_report_artifacts(target_rid, scope=req_scope)
        if not artifacts:
            scope_note = f" for scope '{req_scope}'" if req_scope else ""
            return f"No saved AI diagnostic reports found for Report #{target_rid}{scope_note}."

        lines = [f"[Saved AI Reports for Report #{target_rid} ({len(artifacts)} versions)]"]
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
        return _cap_output("\n".join(lines))

    elif tool_id == "web_search":
        query = str(args.get("query") or "").strip()
        if not query:
            return "Error: query argument is required for web_search."
        res = web_search.search_battery_knowledge(query, max_results=4, max_chars=1200)
        return _cap_output(f"[Web Search: '{query}']\n{res['summary']}")

    return f"Unknown tool: {tool_id}"
