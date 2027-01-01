import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

import db
import llm_manager


TIER1_MAX_TOKENS = 450
MAX_ACTIVE_MEMORIES_BEFORE_COMPACT = 40


VALID_CATEGORIES = (
    "monitoring_rule",
    "executed_adb",
    "os_revert_indicator",
    "ineffective_mitigation",
    "user_preference",
    "environment_fact",
    "recurring_culprit",
)

AUTO_PIN_ALLOWED_CATEGORIES = {"monitoring_rule", "user_preference", "executed_adb", "os_revert_indicator"}
PROTECTED_SUMMARY_CATEGORIES = {"monitoring_rule", "user_preference"}
STALE_ANALYTICAL_REPORT_GAP = 5


def normalize_device_key(device_info: str) -> str:
    """Extract a stable, URL-safe device identifier (e.g. 'Manufacturer Model') from device_info."""
    if not device_info:
        return "Android Device"
    head = str(device_info).split("|")[0].strip().replace("/", "-")
    return head or "Android Device"


def parse_device_metadata(device_info: str) -> Dict[str, Any]:
    """Extract structured device metadata from a formatted device_info string."""
    device_key = normalize_device_key(device_info)
    os_build = ""
    capacity_mah: Optional[int] = None
    if device_info:
        parts = [p.strip() for p in str(device_info).split("|") if p.strip()]
        for part in parts[1:]:
            lower = part.lower()
            if lower.startswith("build:"):
                os_build = part[6:].strip()
            elif lower.startswith("capacity:"):
                m = re.search(r"(\d+)", part[9:])
                if m:
                    try:
                        capacity_mah = int(m.group(1))
                    except Exception:
                        capacity_mah = None
    return {
        "device_key": device_key,
        "os_build": os_build,
        "capacity_mah": capacity_mah,
    }


def _parse_report_ts(ts_str: str) -> Optional[datetime]:
    if not ts_str:
        return None
    s = str(ts_str).strip()
    for fmt in ("%Y %m %d %H %M %S", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except Exception:
            pass
    try:
        return datetime.fromisoformat(s)
    except Exception:
        return None


def rebuild_core_device_card(device_key: str) -> Dict[str, Any]:
    """Build and persist the Tier-1 Core Device Card (strictly <= 450 tokens) from active memories."""
    memories = db.list_agent_memory(device_key=device_key, status="active")
    if not memories:
        card_md = f"No learned memories yet for {device_key}."
        tok = llm_manager.estimate_tokens(card_md)
        db.save_device_brain_card(device_key, card_md, tok, 0)
        return {
            "device_key": device_key,
            "card_markdown": card_md,
            "token_estimate": tok,
            "active_memory_count": 0,
        }

    priority_order = {
        "monitoring_rule": 0,
        "user_preference": 1,
        "os_revert_indicator": 2,
        "executed_adb": 3,
        "ineffective_mitigation": 4,
        "environment_fact": 5,
        "recurring_culprit": 6,
    }

    sorted_mems = sorted(
        memories,
        key=lambda m: (
            0 if m.get("pinned") else 1,
            priority_order.get(m.get("category", "environment_fact"), 9),
            -int(m.get("occurrence_count", 1)),
            -(m.get("last_seen_report_id") or 0),
        ),
    )

    header = f"=== TIER-1 CORE DEVICE CARD ({device_key}) ==="
    lines = [header]
    used_tokens = llm_manager.estimate_tokens(header)

    for m in sorted_mems:
        cat = m.get("category", "fact")
        occ = int(m.get("occurrence_count", 1))
        pin_tag = "[PIN] " if m.get("pinned") else ""
        occ_tag = f" ({occ}x)" if occ > 1 else ""
        raw_dt = str(m.get("updated_at") or m.get("created_at") or "").strip()
        date_tag = raw_dt[:10] if len(raw_dt) >= 10 else ""
        if m.get("last_seen_report_id") and date_tag:
            last_rep = f" [R#{m['last_seen_report_id']} · {date_tag}]"
        elif m.get("last_seen_report_id"):
            last_rep = f" [R#{m['last_seen_report_id']}]"
        elif date_tag:
            last_rep = f" [{date_tag}]"
        else:
            last_rep = ""
        line = f"- {pin_tag}[{cat}] {m['entity_key']}: {m['summary']}{occ_tag}{last_rep}"
        line_tok = llm_manager.estimate_tokens(line)
        if used_tokens + line_tok > TIER1_MAX_TOKENS:
            break
        lines.append(line)
        used_tokens += line_tok

    if len(lines) - 1 < len(sorted_mems):
        omitted = len(sorted_mems) - (len(lines) - 1)
        lines.append(f"(+{omitted} more memories in Tier-2 Brain; use `search_brain` if needed)")

    card_md = "\n".join(lines)
    final_tokens = llm_manager.estimate_tokens(card_md)
    db.save_device_brain_card(device_key, card_md, final_tokens, len(memories))
    return {
        "device_key": device_key,
        "card_markdown": card_md,
        "token_estimate": final_tokens,
        "active_memory_count": len(memories),
    }


def get_core_device_card(device_key: str) -> Dict[str, Any]:
    """Return existing Tier-1 Core Device Card or rebuild it."""
    card = db.get_device_brain_card(device_key)
    if card:
        return card
    return rebuild_core_device_card(device_key)


def get_protected_packages(device_key: str) -> List[str]:
    """Return package names protected by active pinned monitoring_rule entries for this device."""
    if not device_key:
        return []
    rows = db.list_agent_memory(device_key=device_key, category="monitoring_rule", status="active")
    pkgs: List[str] = []
    for r in rows:
        if not r.get("pinned"):
            continue
        ent = str(r.get("entity_key") or "").strip()
        if ent.startswith("pkg:") and len(ent) > 4:
            pkg = ent[4:].strip()
            if pkg and pkg not in pkgs:
                pkgs.append(pkg)
    return pkgs


def upsert_memory(
    device_key: str,
    category: str,
    entity_key: str,
    summary: str,
    evidence: Optional[Dict[str, Any]] = None,
    confidence: float = 0.85,
    report_id: Optional[int] = None,
    pinned: Optional[bool] = None,
    status: str = "active",
    from_llm: bool = False,
) -> Optional[Dict[str, Any]]:
    """Insert or deduplicate-update a Tier-2 memory entry and refresh the Tier-1 Core Device Card."""
    clean_cat = category if category in VALID_CATEGORIES else "environment_fact"
    clean_entity = (entity_key or "general").strip()[:160]
    clean_summary = (summary or "").strip()[:320]
    if any(tok in clean_entity.lower() for tok in ("dossier_saved", "report_saved")):
        return None
    eff_pinned = pinned
    if from_llm:
        if clean_cat == "user_preference" and (
            re.search(r"\b\d+(?:\.\d+)?\s*(?:%/hr|mah)\b", clean_summary, re.I)
            or re.search(r"\b[a-z0-9_]+_wake(?:up|lock)?\b", clean_summary, re.I)
            or clean_entity.lower().startswith(("wifi:", "radio:", "network:", "kernel:"))
        ):
            clean_cat = "environment_fact"
            eff_pinned = False
        elif clean_cat == "monitoring_rule":
            eff_pinned = True
        elif clean_cat not in AUTO_PIN_ALLOWED_CATEGORIES:
            eff_pinned = False

    # Deduplicate near-identical unpinned environment_fact entries from LLM runs
    if from_llm and clean_cat == "environment_fact" and eff_pinned is False:
        def _word_set(txt: str) -> set:
            return {w for w in re.findall(r"[a-z0-9_]+", (txt or "").lower()) if len(w) >= 4}

        new_words = _word_set(clean_summary)
        shared_domain_anchors = {
            "multicast", "broadcast", "unicast", "wifi", "wlan",
            "router", "dtim", "beacon", "roaming", "modem", "cellular", "doze", "wakelock", "wakeups",
        }
        existing_rows = db.list_agent_memory(device_key=device_key, category="environment_fact", status="active")
        for ex in existing_rows:
            if ex.get("pinned"):
                continue
            ex_words = _word_set(ex.get("summary", ""))
            union = new_words | ex_words
            jaccard = (len(new_words & ex_words) / len(union)) if union else 0.0
            same_rep = bool(report_id and ex.get("last_seen_report_id") == report_id)
            shared_anchors = new_words & ex_words & shared_domain_anchors
            shared_wake_tokens = {w for w in (new_words & ex_words) if w.endswith(("_wake", "_wakeup"))}
            if (
                jaccard >= 0.50
                or (same_rep and jaccard >= 0.28)
                or len(shared_anchors) >= 2
                or bool(shared_wake_tokens)
            ):
                clean_entity = ex["entity_key"]
                break

    row = db.upsert_agent_memory_row(
        device_key=device_key,
        category=clean_cat,
        entity_key=clean_entity,
        summary=clean_summary,
        evidence=evidence or {},
        status=status,
        confidence=confidence,
        pinned=eff_pinned,
        report_id=report_id,
        protect_pinned_summary=(from_llm and clean_cat in PROTECTED_SUMMARY_CATEGORIES),
    )
    rebuild_core_device_card(device_key)
    return row


def decay_stale_memories(device_key: str, latest_report_id: Optional[int]) -> int:
    """Resolve unpinned analytical memories (ineffective_mitigation, recurring_culprit) unseen for >5 reports."""
    if not latest_report_id:
        return 0
    memories = db.list_agent_memory(device_key=device_key, status="active")
    resolved = 0
    for m in memories:
        if m.get("pinned"):
            continue
        if m.get("category") not in ("ineffective_mitigation", "recurring_culprit"):
            continue
        last_id = m.get("last_seen_report_id")
        if last_id and (int(latest_report_id) - int(last_id)) > STALE_ANALYTICAL_REPORT_GAP:
            db.update_agent_memory_row(m["id"], status="resolved")
            resolved += 1
    if resolved > 0:
        rebuild_core_device_card(device_key)
    return resolved


def search_brain(
    device_key: str,
    query: str = "",
    category: Optional[str] = None,
    entity_key: Optional[str] = None,
    include_archived: bool = False,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """Query Tier-2 Agent Brain with lightweight keyword/entity relevance scoring."""
    status_filter = "all" if include_archived else "active"
    rows = db.list_agent_memory(device_key=device_key, category=category, status=status_filter)
    if not rows:
        return []

    q_tokens = [t for t in re.split(r"[^a-zA-Z0-9_\.\-]+", (query or "").lower()) if len(t) >= 2]
    ent_low = (entity_key or "").lower().strip()

    scored = []
    for r in rows:
        score = 0.0
        r_ent = (r.get("entity_key") or "").lower()
        r_sum = (r.get("summary") or "").lower()
        r_ev = json.dumps(r.get("evidence") or {}).lower()

        if ent_low:
            if ent_low == r_ent:
                score += 10.0
            elif ent_low in r_ent or ent_low in r_sum:
                score += 5.0

        for tok in q_tokens:
            if tok in r_ent:
                score += 3.0
            if tok in r_sum:
                score += 2.0
            if tok in r_ev:
                score += 0.5

        if not q_tokens and not ent_low:
            score = 1.0

        if score > 0:
            score += min(2.0, int(r.get("occurrence_count", 1)) * 0.25)
            if r.get("pinned"):
                score += 1.0
            scored.append((score, r))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [item[1] for item in scored[:limit]]


def detect_config_drift_and_reverts(
    report: Dict[str, Any],
    previous_reports: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Compare current bugreport config_snapshot against Agent Brain executed_adb expectations and previous reports."""
    device_key = normalize_device_key(report.get("device_info", ""))
    cfg = report.get("config_snapshot") or {}
    suspected_reverts: List[Dict[str, Any]] = []
    fgs_bypasses: List[Dict[str, Any]] = []
    config_changes_since_prev: List[Dict[str, Any]] = []

    if not cfg or cfg.get("source") != "bugreport":
        return {
            "device_key": device_key,
            "has_bugreport_config": False,
            "suspected_reverts": [],
            "fgs_bypasses": [],
            "config_changes_since_prev": [],
        }

    settings_all = cfg.get("settings") or {}
    flat_settings = {}
    for ns in ("global", "secure", "system"):
        for k, v in (settings_all.get(ns) or {}).items():
            flat_settings[f"{ns}:{k}"] = str(v)

    appops_pkgs = (cfg.get("appops") or {}).get("packages") or {}
    doze_wl = set((cfg.get("doze") or {}).get("whitelist_user_apps") or [])

    # 1. Check active executed_adb memories against current bugreport snapshot
    executed_mems = db.list_agent_memory(device_key=device_key, category="executed_adb", status="active")
    for mem in executed_mems:
        ekey = mem.get("entity_key", "")
        ev = mem.get("evidence") or {}
        expected_val = str(ev.get("expected_value", "")).lower().strip()

        if ekey.startswith("setting:"):
            parts = ekey.split(":", 2)
            if len(parts) == 3:
                ns_key = f"{parts[1]}:{parts[2]}"
                observed = flat_settings.get(ns_key)
                if observed is not None and expected_val and observed.lower() != expected_val:
                    suspected_reverts.append({
                        "entity_key": ekey,
                        "expected": expected_val,
                        "observed": observed,
                        "executed_summary": mem.get("summary"),
                        "prior_occurrences": mem.get("occurrence_count", 1),
                    })
        elif ekey.startswith("appops:"):
            parts = ekey.split(":", 2)
            if len(parts) == 3:
                pkg, op = parts[1], parts[2]
                observed = (appops_pkgs.get(pkg) or {}).get(op)
                if observed is not None and expected_val and observed.lower() != expected_val:
                    suspected_reverts.append({
                        "entity_key": ekey,
                        "expected": expected_val,
                        "observed": observed,
                        "executed_summary": mem.get("summary"),
                        "prior_occurrences": mem.get("occurrence_count", 1),
                    })
        elif ekey.startswith("doze_whitelist:"):
            pkg = ekey.split(":", 1)[1]
            if expected_val == "removed" and pkg in doze_wl:
                suspected_reverts.append({
                    "entity_key": ekey,
                    "expected": "removed",
                    "observed": "whitelisted",
                    "executed_summary": mem.get("summary"),
                    "prior_occurrences": mem.get("occurrence_count", 1),
                })

    # 2. Check packages with AppOps=ignore that still drain significantly via FGS
    st = report.get("structured_telemetry") or {}
    for app in (st.get("apps") or [])[:15]:
        pkg = app.get("package")
        if not pkg or pkg not in appops_pkgs:
            continue
        ops = appops_pkgs[pkg]
        if ops.get("RUN_IN_BACKGROUND") == "ignore" or ops.get("RUN_ANY_IN_BACKGROUND") == "ignore":
            if app.get("fgs_mah", 0) >= 5.0 or app.get("screen_off_mah", 0) >= 5.0:
                fgs_bypasses.append({
                    "package": pkg,
                    "friendly": app.get("friendly"),
                    "fgs_mah": app.get("fgs_mah", 0),
                    "screen_off_mah": app.get("screen_off_mah", 0),
                    "active_appops": ops,
                })

    # 3. Diff against immediately preceding report's config_snapshot
    if previous_reports:
        prev = previous_reports[0]
        p_cfg = prev.get("config_snapshot") or {}
        if p_cfg and p_cfg.get("source") == "bugreport":
            p_settings = {}
            for ns in ("global", "secure", "system"):
                for k, v in ((p_cfg.get("settings") or {}).get(ns) or {}).items():
                    p_settings[f"{ns}:{k}"] = str(v)

            for k in sorted(set(flat_settings.keys()) & set(p_settings.keys())):
                if flat_settings[k] != p_settings[k]:
                    config_changes_since_prev.append({
                        "type": "setting",
                        "key": k,
                        "previous": p_settings[k],
                        "current": flat_settings[k],
                    })

            p_wl = set((p_cfg.get("doze") or {}).get("whitelist_user_apps") or [])
            for added in sorted(doze_wl - p_wl):
                config_changes_since_prev.append({"type": "doze_whitelist", "key": added, "previous": "not_whitelisted", "current": "whitelisted"})
            for rem in sorted(p_wl - doze_wl):
                config_changes_since_prev.append({"type": "doze_whitelist", "key": rem, "previous": "whitelisted", "current": "not_whitelisted"})

    return {
        "device_key": device_key,
        "has_bugreport_config": True,
        "suspected_reverts": suspected_reverts,
        "fgs_bypasses": fgs_bypasses,
        "config_changes_since_prev": config_changes_since_prev[:20],
    }


def compact_brain(device_key: str, force: bool = False, latest_report_id: Optional[int] = None) -> Dict[str, Any]:
    """Archive stale unpinned memories, optionally consolidate via Compactor LLM, and rebuild Tier-1 card."""
    memories = db.list_agent_memory(device_key=device_key, status="active")
    before_count = len(memories)
    archived_count = 0

    if latest_report_id is None and memories:
        latest_report_id = max((m.get("last_seen_report_id") or 0) for m in memories)

    archived_count += decay_stale_memories(device_key, latest_report_id)
    memories = db.list_agent_memory(device_key=device_key, status="active")

    # 1. Deterministic staleness archival: unpinned memories unseen for > 30 reports
    for m in memories:
        if m.get("pinned"):
            continue
        last_id = m.get("last_seen_report_id")
        if latest_report_id and last_id and (latest_report_id - last_id) > 30:
            db.update_agent_memory_row(m["id"], status="archived")
            archived_count += 1

    remaining = db.list_agent_memory(device_key=device_key, status="active")

    # 2. If still over threshold or forced, summarize/tighten low-priority summaries with Compactor model
    consolidated = 0
    if (len(remaining) > MAX_ACTIVE_MEMORIES_BEFORE_COMPACT or force) and len(remaining) > 12:
        low_prio = [
            m for m in remaining
            if not m.get("pinned") and m.get("category") in ("environment_fact", "recurring_culprit")
        ]
        if len(low_prio) > 8:
            try:
                items_txt = "\n".join(
                    f"- id={m['id']} | {m['category']} | {m['entity_key']} | occ={m['occurrence_count']}: {m['summary']}"
                    for m in low_prio[:25]
                )
                prompt = (
                    "You are a memory compactor for an Android battery diagnostics agent.\n"
                    "Tighten redundant or verbose memory summaries into <= 120 chars each, and list any obsolete IDs to archive.\n"
                    "Return ONLY valid JSON: {\"archive_ids\": [int], \"tighten\": [{\"id\": int, \"summary\": str}]}\n\n"
                    f"Memories:\n{items_txt}"
                )
                raw = llm_manager.call_llm_tracked(
                    messages=[{"role": "user", "content": prompt}],
                    action_type="agent_brain_compact",
                    role="compactor",
                )
                cleaned = raw.strip()
                if "{" in cleaned:
                    cleaned = cleaned[cleaned.find("{"):cleaned.rfind("}") + 1]
                parsed = json.loads(cleaned)
                for aid in parsed.get("archive_ids", []):
                    db.update_agent_memory_row(int(aid), status="archived")
                    archived_count += 1
                    consolidated += 1
                for t in parsed.get("tighten", []):
                    if isinstance(t, dict) and t.get("id") and t.get("summary"):
                        db.update_agent_memory_row(int(t["id"]), summary=str(t["summary"])[:200])
                        consolidated += 1
            except Exception:
                # Deterministic fallback: archive oldest low-occurrence unpinned items above cap
                excess = len(remaining) - MAX_ACTIVE_MEMORIES_BEFORE_COMPACT
                if excess > 0:
                    candidates = sorted(
                        [m for m in remaining if not m.get("pinned")],
                        key=lambda x: (int(x.get("occurrence_count", 1)), x.get("last_seen_report_id") or 0),
                    )
                    for m in candidates[:excess]:
                        db.update_agent_memory_row(m["id"], status="archived")
                        archived_count += 1

    card = rebuild_core_device_card(device_key)
    return {
        "device_key": device_key,
        "before_count": before_count,
        "after_count": card["active_memory_count"],
        "archived_count": archived_count,
        "consolidated_count": consolidated,
        "card": card,
    }
