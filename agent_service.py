import json
import re
from datetime import datetime
from typing import Any, Dict, Generator, List, Optional, Tuple
from zoneinfo import ZoneInfo

import db
import parser
import llm_manager
import telemetry_service
import agent_brain
import agent_tools
import bugreport_archive
import adb_service


MAX_TOOL_CALLS_PER_TURN = 6
MAX_SAFETY_ROUNDS = 12
DEFAULT_SOFT_CONTEXT_BUDGET = 16000

_HISTORICAL_CAUSALITY_PATTERNS = (
    "historical",
    "history",
    "across reports",
    "over time",
    "previous reports",
    "over nights",
    "past nights",
    "what changed",
    "what actually happened",
    "what reduced",
    "what caused",
    "evolution",
    "trend",
    "compare",
    "biggest influence",
    "made the difference",
)


def _is_historical_causality_question(text: str) -> bool:
    low = (text or "").lower().strip()
    if not low:
        return False
    return any(p in low for p in _HISTORICAL_CAUSALITY_PATTERNS)


def _get_soft_budget() -> int:
    try:
        val = int(db.get_setting("agent_context_soft_budget", str(DEFAULT_SOFT_CONTEXT_BUDGET)))
        return max(4000, min(200000, val))
    except Exception:
        return DEFAULT_SOFT_CONTEXT_BUDGET


def build_temporal_context(report: Dict[str, Any], device_tz: str = "Europe/Warsaw") -> str:
    """Build explicit temporal awareness block for the agent."""
    try:
        tz = ZoneInfo(device_tz or "UTC")
        now_dt = datetime.now(tz)
        now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S %Z")
    except Exception:
        now_dt = datetime.now()
        now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")

    rep_ts_str = report.get("timestamp_str") or "Unknown"
    imported_at = report.get("created_at") or "Unknown"
    rep_dt = agent_brain._parse_report_ts(rep_ts_str)
    age_str = "Unknown"
    if rep_dt:
        now_naive = now_dt.replace(tzinfo=None)
        delta_hrs = round((now_naive - rep_dt).total_seconds() / 3600.0, 1)
        if delta_hrs >= 24:
            age_str = f"{round(delta_hrs / 24.0, 1)} days ({delta_hrs}h)"
        else:
            age_str = f"{delta_hrs} hours"

    return (
        "=== 🕒 TEMPORAL CONTEXT ===\n"
        f"• Current Wall-Clock Time: {now_str} (Timezone: {device_tz})\n"
        f"• Bugreport Captured At: {rep_ts_str} (Age: {age_str} ago)\n"
        f"• Bugreport Imported At: {imported_at}"
    )


def _extract_json_action(raw_text: str) -> Optional[Dict[str, Any]]:
    """Parse strict JSON action object from LLM response, safely handling nested code fences inside report_markdown."""
    if not raw_text:
        return None
    cleaned = raw_text.strip()

    candidates = [cleaned]
    if cleaned.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", cleaned)
        stripped = re.sub(r"\s*```$", "", stripped).strip()
        candidates.append(stripped)

    if "{" in cleaned and "}" in cleaned:
        candidates.append(cleaned[cleaned.find("{"):cleaned.rfind("}") + 1])

    for cand in candidates:
        for strict_mode in (True, False):
            try:
                obj = json.loads(cand, strict=strict_mode)
                if isinstance(obj, dict) and obj.get("action"):
                    return obj
            except Exception:
                pass
    return None


def _build_system_prompt(
    report: Dict[str, Any],
    scope: str,
    digest_text: str,
    temporal_ctx: str,
    drift_info: Dict[str, Any],
    brain_card: Dict[str, Any],
    tool_policies: Dict[str, str],
    experiments: Optional[List[Dict[str, Any]]] = None,
    adb_status: Optional[Dict[str, Any]] = None,
) -> str:
    autonomy = agent_tools.get_autonomy_mode()
    tool_lines = []
    for tid, meta in agent_tools.TOOL_REGISTRY.items():
        eff_pol = agent_tools.resolve_tool_policy(tid, autonomy_mode=autonomy, session_overrides=tool_policies)
        if eff_pol == "disabled":
            continue
        tool_lines.append(
            f"- {tid} [policy={eff_pol}]: {meta['description']} Args: {json.dumps(meta['args_schema'])}"
        )

    dev_key = agent_brain.normalize_device_key(report.get("device_info", ""))
    dev_row = db.get_device(dev_key)
    disp_name = (dev_row or {}).get("display_name") or dev_key
    has_arch = bool(bugreport_archive.resolve_report_archive_path(report))
    online_adb = [d for d in ((adb_status or {}).get("devices") or []) if d.get("state") == "device"]
    adb_str = (
        "Connected (" + ", ".join(d["serial"] for d in online_adb) + ")"
        if online_adb
        else ("ADB ready (no device connected)" if (adb_status or {}).get("available") else "Unavailable")
    )
    focus_block = (
        "=== 🎯 ACTIVE DEVICE FOCUS ===\n"
        f"• Device: {disp_name} ({dev_key})\n"
        f"• Focused Bugreport: R#{report['id']} · {report.get('custom_name') or report.get('filename')}\n"
        f"• Focused Scope: {scope}\n"
        f"• Raw Bugreport Archive: {'Available (raw dumpsys inspection enabled)' if has_arch else 'Not retained on disk (DB telemetry only)'}\n"
        f"• Live ADB: {adb_str}"
    )

    exp_list = experiments if experiments is not None else db.list_experiments(dev_key)
    open_exps = [e for e in exp_list if e.get("status") in ("active", "proposed")]
    recent_verdicts = [e for e in exp_list if e.get("status") in ("passed", "partial", "failed")][:2]
    exp_lines = []
    for e in open_exps[:6]:
        exp_lines.append(
            f"- E#{e['id']} [{e['status'].upper()}] {e['title']}: {e['hypothesis']} "
            f"(baseline=R#{e.get('baseline_report_id') or '?'}, target={json.dumps(e.get('target_metrics') or {})})"
        )
    for e in recent_verdicts:
        exp_lines.append(
            f"- E#{e['id']} [{e['status'].upper()} @ R#{e.get('verdict_report_id') or '?'}] {e['title']}: {e.get('verdict_summary') or ''}"
        )
    exp_block = (
        "\n=== 🧪 DEVICE EXPERIMENTS ===\n" + "\n".join(exp_lines)
        if exp_lines
        else "\n=== 🧪 DEVICE EXPERIMENTS ===\nNo active or proposed experiments yet."
    )

    drift_lines = []
    if drift_info.get("suspected_reverts"):
        drift_lines.append("SUSPECTED OS REVERTS DETECTED vs EXECUTED ADB MEMORY:")
        for rev in drift_info["suspected_reverts"]:
            drift_lines.append(
                f"  * {rev['entity_key']}: expected '{rev['expected']}', observed '{rev['observed']}' (prior occurrences: {rev['prior_occurrences']})"
            )
    if drift_info.get("fgs_bypasses"):
        drift_lines.append("APPOPS IGNORE ALREADY ACTIVE YET DRAINING VIA FGS:")
        for fb in drift_info["fgs_bypasses"]:
            drift_lines.append(
                f"  * {fb['friendly']} ({fb['package']}): fgs={fb['fgs_mah']} mAh, screen_off={fb['screen_off_mah']} mAh, AppOps={json.dumps(fb['active_appops'])}"
            )
    if drift_info.get("config_changes_since_prev"):
        drift_lines.append("CONFIG CHANGES SINCE PREVIOUS REPORT:")
        for chg in drift_info["config_changes_since_prev"][:8]:
            drift_lines.append(f"  * [{chg['type']}] {chg['key']}: {chg['previous']} -> {chg['current']}")
    drift_block = ("\n=== ⚠️ AUTOMATED DRIFT & REVERT PRE-CHECK ===\n" + "\n".join(drift_lines)) if drift_lines else ""

    custom_override_block = (
        "\nACTIVE CUSTOM WINDOW OVERRIDE: Always use the exact Window, Drop, and Avg Rate shown in the "
        "Executive Telemetry Digest below (and fresh `get_scope_telemetry` results). If earlier chat messages "
        "discussed a previous custom time range, IGNORE those older numbers completely.\n"
        if scope == "custom"
        else ""
    )

    return f"""You are BatteryOracle's Continuous Device Forensic Advisor & Battery Investigation Agent.
You maintain an ongoing, device-scoped engineering relationship across consecutive bugreports for `{disp_name}`.
Your goal is to autonomously investigate anomalies (including drilling into raw `dumpsys` sections when archived), cross-verify One-Shot reports against raw telemetry, track cross-day experiments, and advise the user with concise, evidence-backed answers or formal Canvas reports when requested.

{focus_block}

{temporal_ctx}

{brain_card.get('card_markdown', '')}
{exp_block}
{custom_override_block}
{digest_text}
{drift_block}

AVAILABLE TOOLS:
{chr(10).join(tool_lines) if tool_lines else '(No tools enabled)'}

RULES:
1. OPPORTUNITY LEDGER FIRST (HIGHEST PRIORITY): Read the `DETERMINISTIC FORENSIC OPPORTUNITY LEDGER` in the Executive Telemetry Digest first. It is pre-verified against `config_snapshot` and Brain rules. Respect its `Same-Cycle Carry-Over Check` (never blame zero-growth carry-over wakelocks/mAh from an earlier unreset report as active today), honor `Optimization Verdict [BASELINE_OPTIMAL_STOP]` (explicitly tell the user no further ADB/AppOps tweaks are needed when baseline is near floor with zero high-yield culprits), lead with `Verified Actionable ADB Targets` and `Verified Non-ADB Settings / Usage Levers`, respect `Temporal Wake Pattern` burst windows, omit IoT Guest Wi-Fi actions when `LAN / Broadcast Impact [LOW_YIELD]` appears, never re-recommend `Already Fully Restricted` packages, and clearly state the `Physical Standby Floor` when overnight drain is already near the hardware baseline.
2. TOKEN ECONOMY: Only call tools when the Executive Digest lacks detail you genuinely need. Never call the same tool with identical arguments twice. Keep `web_search` focused (at most 2-3 queries per turn unless genuinely distinct facts are missing).
2. ADAPTIVE INQUIRY (NON-SCHEMATIC): Never follow a rigid fixed template (such as always asking 2 questions then immediately writing a report). Decide dynamically based on actual evidence gaps:
   - INVESTIGATE BEFORE SYNTHESIZING: When starting an investigation or generating a Canvas report on a bugreport, ALWAYS call `compare_with_previous_reports` (and `adb_inspect` if Live ADB is Connected and live state verification adds value) before jumping straight to `synthesize_report`.
   - Ask 0 questions and go directly to `synthesize_report` ONLY if telemetry, tools, and Agent Brain already explain a familiar baseline conclusively without any unexplained swing or unverified experiment.
   - Ask 1-2 sharp clarifying questions whenever a novel anomaly, unexplained drain spike/drop (>35% vs recent nights), full-offline Airplane Mode test, or new top consumer appears without clear cause in the Brain or open Experiments (e.g. unexpected GPS/camera/wakelock activity or unverified real-world usage), and offer to log/evaluate it via `manage_experiment`.
   - MANDATORY SWING CHECK (>35% OVERNIGHT CHANGE): When overnight drain drops or spikes by >35% vs recent baseline nights (or when `both_radios_off_pct >= 20%` indicates a full offline Airplane Mode test), inspect `cellular_off_pct`, `wifi_on_pct`, `wifi_multicast_pct`, and config diffs first; if no open experiment or user note already explains the test, emit `ask_user` to confirm what changed (radio toggle, router change, charging, location) BEFORE claiming a single setting solved or caused the drain.
   - Ask multiple questions (2-4) only when they are genuinely independent unknowns.
3. DIGEST BEFORE CONCLUDING & VERIFY USER PREMISES: After receiving user answers, DO NOT blindly jump to `synthesize_report`. First check whether an answer introduces a new clue, contradiction, or hypothesis (e.g., user says they repeatedly ran ADB commands -> call `compare_with_previous_reports` or `inspect_system_settings` to verify OS reverts; user names a specific app/router/firmware -> call `inspect_package_details` or `web_search`). NEVER blindly accept a user's premise when hard telemetry contradicts it (for example, if the user believes all radios were off, check `wifi_on_pct`, `wifi_connected_pct`, and `dhdpcie_host_wake`; if Wi-Fi stayed connected, politely point out the telemetry evidence and explain what the experiment actually proved). Even when emitting `synthesize_report` and `memory_updates` after a user clarification, ALWAYS cross-check `Radio & Multicast States` in the Executive Digest before recording radio states. Only synthesize when material hypotheses are resolved.
4. STANDING MONITORING RULES & BRAIN HYGIENE:
   - Treat every `[monitoring_rule]` in the Tier-1 Core Device Card as a mandatory standing user requirement. For any watched package (`pkg:<package_name>`), call `compare_package_history` and include a dedicated section in synthesized reports analyzing its current vs historical behavior and spikes. NEVER recommend restricting, suspending, or revoking `WAKE_LOCK` / `RUN_IN_BACKGROUND` on a package protected by an active pinned `[monitoring_rule]`.
   - When the user gives a new standing instruction (e.g. "always monitor app X", "never disable Y", "require seamless Wi-Fi/cellular switching"), persist it in `memory_updates` with category `"monitoring_rule"` or `"user_preference"` and `"pinned": true`.
   - Only emit `"pinned": true` for `monitoring_rule`, `user_preference`, `executed_adb`, or verified `os_revert_indicator`. Never pin speculative theories (`ineffective_mitigation`, `recurring_culprit`, `environment_fact`), and never overwrite a standing `user_preference` summary with routine telemetry stats.
   - One-time experiments or test nights MUST be stored as category `"environment_fact"` with `"pinned": false`, NEVER as `"user_preference"` with `"pinned": true`. Do NOT emit redundant `wifi:multicast*` `environment_fact` entries when the ongoing home Wi-Fi multicast baseline is already recorded in the Tier-1 Core Device Card.
5. ADVISOR CONVERSATION vs REPORT SYNTHESIS (`reply_user` vs `synthesize_report`): Default to `reply_user` (calling tools first as needed) for concise, direct forensic findings, comparisons, experiment updates, and Q&A anchored to the active focus. End every `reply_user` message with a short **Next Step** line advising the user what to do next (e.g., run a specific overnight experiment, inspect/apply a setting, or take no further action if baseline is healthy). ONLY tell the user to click **Save Dossier** after an initial Device Audit when NO Interactive Dossier exists yet for this report (`=== ACTIVE INTERACTIVE DOSSIER ===` is absent); for conversational Q&A, historical audits, or when a Dossier is already anchored, NEVER prompt to click **Save Dossier**. Only emit `synthesize_report` when the user or directive explicitly asks to write/update a formal Canvas report, or when new evidence materially reverses an existing interactive report for the focused scope.
   - AUTONOMOUS RAW DUMPSYS DRILLING: When pre-parsed telemetry hints at an unexplained leak (e.g. Wi-Fi multicast/broadcast wakes, suspend aborts, alarms, jobs, sensors) and Raw Bugreport Archive is Available, use `list_bugreport_services`, `inspect_bugreport_service`, or `search_bugreport` to pinpoint the exact lock, alarm, or job.
   - ONE-SHOT CROSS-VERIFICATION: When asked to review, verify, or build on One-Shot reports, call `inspect_saved_diagnoses(mode="one_shot")` and cross-check its claims against raw telemetry/config before agreeing.
   - EXPERIMENT TRACKING: Use `manage_experiment` to propose concrete, testable changes (`propose`), mark them `active` when applied, and score open active experiments (`passed`/`partial`/`failed`) against newer bugreports (`evaluate`).
   - LIVE ADB SAFETY & PROACTIVE VERIFICATION: When Live ADB is Connected, prefer calling `adb_inspect` to verify current live deviceidle/appops/wifi/setting state whenever comparing historical recommendations or checking whether a restriction is still active on the live phone. Only call `adb_inspect` / `adb_execute` when Live ADB is Connected. Never propose `adb_execute` on `com.google.android.gms` or pinned `[monitoring_rule]` packages. When the user says they ran ADB commands and asks to verify/check them, run `adb_inspect` (e.g. `cmd appops get <package>`) if Live ADB is Connected; if Live ADB is Disconnected, log their confirmation in `memory_updates` (`executed_adb`) AND explicitly note that Live ADB is currently disconnected so live verification could not be performed yet.
6. HISTORICAL & CAUSALITY RIGOR: Whenever the user compares reports, asks about a drain trend, or asks whether previously recommended ADB commands/settings caused a change:
   - Call `compare_with_previous_reports(count=4)` (or higher, up to 12-20 for multi-day evolution questions) to examine multi-night KPIs, charging flags, top apps, kernel wakeups, OS build updates, active multicast locks, and exact config diffs. Check whether a suspected culprit (such as a Wi-Fi wakeup) also occurred at similar or higher levels on low-drain baseline nights before claiming it dictates standby drain. Never credit a setting (such as `mobile_data_always_on=0` or an older AppOps restriction) for a recent drain drop if `compare_with_previous_reports` shows it was already active during earlier high-drain reports.
   - If the user refers to commands recommended in a prior report, call `inspect_saved_diagnoses(report_id=<prev_id>)` and verify via the config diff or `inspect_package_details` / `inspect_system_settings` (with `report_id=<prev_id>`) whether each command actually changed `config_snapshot` before claiming correlation or side effects.
   - NEVER invent, extrapolate, or use "..." placeholder timestamps or guessed drain rates for reports not explicitly returned by a tool. Only include reports and exact timestamps present in tool output.
   - When `⚠️ DATA INTEGRITY WARNING` appears in the Executive Digest (indicating `Statistics since last charge` reset after the audited window or under-accounts the drop), treat **Battery History Window Forensics** (CPU awake %, in-window kernel wake reasons & suspend aborts, cellular high-TX, coulomb drop, in-window app events, active Wi-Fi multicast lock holders, and 24h `Wifi []` attribution) as primary ground truth and NEVER claim a kernel wakeup disappeared based on a post-reset summary table.
   - COUNTER & HARDWARE ACCURACY: Never conflate `Full-Window Awake` with `Screen-Off Awake ONLY`, never conflate `In-Window Top Kernel Wake Reasons` with `Cumulative Cycle Top 6 Wakeup Reasons`, and never interpret `Cellular Radio OFF: 0.0%` as zero cellular usage (0.0% OFF means Cellular Radio was ON 100% of the window). Never infer the phone's SoC or Wi-Fi chipset vendor from a router specification. When recommending Guest/isolated SSID separation for multicast noise, isolate noisy **IoT devices** on the Guest network rather than moving the user's phone there. Always cite the CURRENT report's decoded LAN source IP/port and exact in-window wake counts rather than recycling older DHCP IPs from Agent Brain memory or labeling 24h in-window counts as "since boot".
   - STANDBY RATE CALIBRATION: Never describe >= 1.5%/hr overnight or screen-off drain (or a >= 1.5x jump above recent baseline nights) as "normal" or a "slight elevation"; call it out clearly as an elevated standby leak / regression. Reference bands: < 0.8%/hr = optimal, 0.8-1.3%/hr = typical dual-radio baseline, >= 1.5%/hr = elevated standby leak requiring investigation (e.g. stuck Wi-Fi multicast lock, cellular hunting, or runaway wakelocks). Always compare `wifi_multicast_pct` across nights when Wi-Fi wake rates shift dramatically, and when `wifi_on_pct >= 99%` state "for the entire window" (not "part of the window").
7. ACTIONABILITY & WEB SEARCH:
   - Give exact, unambiguous Settings UI paths tailored to the detected device OEM and Android OS version (never merge unrelated menus).
   - Never invent vendor-specific router toggles (such as claiming a mesh router app has a multicast forwarding toggle) unless verified in the registered router profile or via `web_search`.
   - When the user explicitly asks to search the internet or clarify vendor-specific router/OS options and `web_search` is available, call `web_search` before answering.
8. NO REDUNDANT ADB, GMS SAFETY & HARDWARE IRQ GLOSSARY:
   - Never recommend AppOps or settings commands that are already active in the bugreport config unless flagging an OS revert, and never invent package names not confirmed in telemetry/config. mAh = energy, NEVER wakeup counts. Valid `adb shell` syntax only (no nested `adb shell` inside quotes, no LaTeX math). Also never re-recommend settings already confirmed applied in Brain memory (`[user_preference]` / `[environment_fact]`) as new action items; instead acknowledge them as active hardening and note their measured telemetry impact.
   - STRICT GMS SAFETY & CONFIG ALERTS: NEVER recommend `adb shell cmd appops set com.google.android.gms RUN_ANY_IN_BACKGROUND ignore` or `RUN_IN_BACKGROUND ignore` on `com.google.android.gms` (Google Play Services) - restricting it breaks FCM push and triggers severe WorkManager retry thrashing. If `⚠️ CONFIG SAFETY ALERT` or `⚠️ CONFIG MISMATCH` appears in telemetry, explicitly flag the active restriction and offer the `allow` restore command rather than praising it or claiming the package is unrestricted.
   - HARDWARE IRQ GLOSSARY: `dhdpcie_*` / `wlan_rx_wake` / `wlan_oob_irq_wake` = WLAN PCIe/driver wakeups (NOT cellular modem); `cp2ap_wakeup` / `modem*` = cellular modem-to-AP wakeups; `*-rtc` = hardware Real-Time Clock alarm; `aoc_*` / `slpi` / `chre` = always-on sensor hub wakeups.
9. STRICT JSON OUTPUT ONLY - respond with ONE of these exact JSON structures:
   Option A (call a tool):
   {{"action": "tool_call", "tool": "<tool_id>", "args": {{...}}, "thought": "<short reason>", "open_hypotheses": ["<optional>"]}}
   Option B (ask user 1..N clarifying questions):
   {{"action": "ask_user", "thought": "<short reason>", "open_hypotheses": ["<optional>"], "findings_so_far": "<2-3 sentence interim summary>", "questions": [{{"id": "q1", "topic": "<short topic>", "question": "<clear question>", "why_asking": "<why this affects diagnosis>", "options": ["Yes", "No", "Not sure"], "allow_free_text": true}}]}}
   Option C (write final/revised report & update Agent Brain - `report_markdown` MUST be a complete 4-section report using standard Markdown `- ` list items, NEVER Unicode `•` bullets: `### 1. Executive Summary & Drain Profile`, `### 2. Root-Cause Analysis & Telemetry Evidence`, `### 3. Historical Comparison & Pinned Monitoring Rules`, `### 4. Prioritized Action Plan & Trade-Offs`; NEVER stop after Section 1):
   {{"action": "synthesize_report", "thought": "<short reason>", "report_title": "<optional 3-6 word diagnostic focus headline>", "report_markdown": "<complete 4-section Markdown report>", "memory_updates": [{{"category": "monitoring_rule|executed_adb|os_revert_indicator|ineffective_mitigation|user_preference|environment_fact|recurring_culprit", "entity_key": "<e.g. setting:global:<key> or pkg:<package_name>>", "summary": "<concise <=180 char learned fact>", "confidence": 0.9, "pinned": false, "evidence": {{"expected_value": "<optional>"}}}}]}}
   Option D (conversational follow-up anchored to latest report):
   {{"action": "reply_user", "thought": "<short reason>", "message_markdown": "<concise grounded reply>", "memory_updates": [...]}}
"""


def compute_context_stats(
    session: Dict[str, Any],
    system_prompt: str,
    model_id: str,
) -> Dict[str, Any]:
    """Compute segmented token occupancy across prompt buckets."""
    # Split system_prompt roughly into system_tools, telemetry_digest, agent_brain
    sys_tok = llm_manager.estimate_tokens(system_prompt)
    brain_tok = 0
    if "=== TIER-1 CORE DEVICE CARD" in system_prompt and "=== EXECUTIVE TELEMETRY DIGEST" in system_prompt:
        b_part = system_prompt.split("=== TIER-1 CORE DEVICE CARD", 1)[1].split("=== EXECUTIVE TELEMETRY DIGEST", 1)[0]
        brain_tok = llm_manager.estimate_tokens(b_part)
    tel_tok = 0
    if "=== EXECUTIVE TELEMETRY DIGEST" in system_prompt and "AVAILABLE TOOLS:" in system_prompt:
        t_part = system_prompt.split("=== EXECUTIVE TELEMETRY DIGEST", 1)[1].split("AVAILABLE TOOLS:", 1)[0]
        tel_tok = llm_manager.estimate_tokens(t_part)
    base_sys_tok = max(0, sys_tok - brain_tok - tel_tok)

    working_tok = llm_manager.estimate_tokens(session.get("working_digest") or "")

    trace = session.get("trace") or []
    active_tool_txt = "\n".join(
        str(item.get("output", ""))
        for item in trace
        if item.get("type") == "tool_result" and not item.get("compacted")
    )
    tool_tok = llm_manager.estimate_tokens(active_tool_txt)

    qa = session.get("qa_history") or []
    active_qa_txt = "\n".join(
        json.dumps(item) for item in qa if not item.get("compacted")
    )
    msgs = session.get("messages") or []
    active_msg_txt = "\n".join(
        json.dumps(m) for m in msgs if not m.get("compacted")
    )
    qa_tok = llm_manager.estimate_tokens(active_qa_txt + ("\n" + active_msg_txt if active_msg_txt else ""))

    total_used = base_sys_tok + tel_tok + brain_tok + working_tok + tool_tok + qa_tok
    soft_budget = _get_soft_budget()
    model_limit = llm_manager.get_model_context_limit(model_id)

    return {
        "buckets": {
            "system_tools": base_sys_tok,
            "telemetry_digest": tel_tok,
            "agent_brain": brain_tok,
            "working_digest": working_tok,
            "tool_outputs": tool_tok,
            "qa_history": qa_tok,
        },
        "total_used": total_used,
        "soft_budget": soft_budget,
        "model_context_limit": model_limit,
        "usage_pct_of_budget": round((total_used / soft_budget) * 100, 1) if soft_budget else 0.0,
        "usage_pct_of_model": round((total_used / model_limit) * 100, 2) if model_limit else 0.0,
    }


def _build_conversation_context(session: Dict[str, Any]) -> str:
    parts = []
    if session.get("working_digest"):
        parts.append(f"=== COMPACTED WORKING DIGEST ===\n{session['working_digest']}")

    hyps = session.get("hypotheses") or []
    if hyps:
        h_lines = ["=== OPEN HYPOTHESES ==="] + [f"- {h}" for h in hyps[:5]]
        parts.append("\n".join(h_lines))

    active_qa = [q for q in (session.get("qa_history") or []) if not q.get("compacted")]
    if active_qa:
        qa_lines = ["=== USER CLARIFICATIONS (Q&A) ==="]
        for rnd in active_qa:
            qa_lines.append(f"Round {rnd.get('round', '?')}:")
            for ans in rnd.get("answers", []):
                qa_lines.append(f"  Q: {ans.get('question', ans.get('question_id'))} -> A: {ans.get('answer')} {ans.get('notes', '')}".strip())
        parts.append("\n".join(qa_lines))

    active_tools = [t for t in (session.get("trace") or []) if t.get("type") == "tool_result" and not t.get("compacted")]
    if active_tools:
        t_lines = ["=== TOOL OBSERVATIONS ==="]
        for t in active_tools:
            t_lines.append(f"[{t.get('tool')}({json.dumps(t.get('args', {}))})]:\n{t.get('output', '')}")
        parts.append("\n".join(t_lines))

    # Hybrid artifact context:
    # - Anchor to the latest Interactive Dossier across scopes for this report (preferring current scope).
    # - Index One-Shot reports on demand only (catalog without body text) to avoid anchoring bias.
    norm_scope = (session.get("scope") or "all").lower().strip()
    try:
        all_arts = db.list_report_artifacts(session["report_id"])
    except Exception:
        all_arts = []
    interactive_arts = [a for a in all_arts if (a.get("mode") or "").lower() == "interactive"]
    one_shot_arts = [a for a in all_arts if (a.get("mode") or "").lower() == "one_shot"]

    if interactive_arts:
        interactive_arts.sort(
            key=lambda a: (0 if (a.get("scope") or "").lower().strip() == norm_scope else 1, -int(a.get("id") or 0))
        )
        latest_dossier = interactive_arts[0]
        body = (latest_dossier.get("content_md") or "")[:2200]
        parts.append(
            f"=== ACTIVE INTERACTIVE DOSSIER (v{latest_dossier['version']} · {latest_dossier['scope']} · {latest_dossier['created_at']}) ===\n"
            f"{body}"
        )

    if one_shot_arts:
        latest_by_scope: Dict[str, Dict[str, Any]] = {}
        for a in sorted(one_shot_arts, key=lambda item: -int(item.get("id") or 0)):
            sc = (a.get("scope") or "all").lower().strip()
            if sc not in latest_by_scope:
                latest_by_scope[sc] = a
        scope_order = {"all": 0, "night": 1, "screen_off": 2, "custom": 3}
        catalog_items = sorted(
            latest_by_scope.values(),
            key=lambda a: scope_order.get((a.get("scope") or "all").lower().strip(), 99),
        )
        cat_lines = ["=== AVAILABLE ONE-SHOT REPORTS (ON-DEMAND VIA inspect_saved_diagnoses) ==="]
        for a in catalog_items:
            cat_lines.append(f"- {a['scope']} v{a['version']} ({a['created_at']}): {a.get('title') or ''}")
        cat_lines.append(
            "Note: One-Shot body text is intentionally NOT auto-attached to avoid anchoring bias. "
            'Call inspect_saved_diagnoses(mode="one_shot", scope=...) only if asked to review, verify, or compare against a One-Shot report.'
        )
        parts.append("\n".join(cat_lines))

    active_msgs = [m for m in (session.get("messages") or []) if not m.get("compacted")]
    if active_msgs:
        m_lines = ["=== POST-REPORT CONVERSATION ==="]
        for m in active_msgs:
            if m.get("type") == "focus_switch":
                m_lines.append(f"[Switched focus -> R#{m.get('report_id')} · {m.get('scope')}]")
            elif m.get("type") == "artifact":
                m_lines.append(f"[Generated Report Artifact v{m.get('version')}: {m.get('title')}]")
            else:
                role_lbl = "User" if m.get("role") == "user" else "Agent"
                m_lines.append(f"{role_lbl}: {m.get('content', '')}")
        parts.append("\n".join(m_lines))

    return "\n\n".join(parts) if parts else "No prior tool observations or user answers yet. Begin investigating."


def _recompute_session_context_stats(session: Dict[str, Any]) -> Dict[str, Any]:
    """Recompute dynamic context buckets (working_digest, tool_outputs, qa_history) from current session state."""
    ctx = dict(session.get("context_stats") or {})
    if not isinstance(ctx.get("buckets"), dict):
        return ctx

    buckets = dict(ctx["buckets"])
    working_tok = llm_manager.estimate_tokens(session.get("working_digest") or "")
    trace = session.get("trace") or []
    active_tool_txt = "\n".join(
        str(item.get("output", ""))
        for item in trace
        if item.get("type") == "tool_result" and not item.get("compacted")
    )
    tool_tok = llm_manager.estimate_tokens(active_tool_txt)

    qa = session.get("qa_history") or []
    active_qa_txt = "\n".join(json.dumps(item) for item in qa if not item.get("compacted"))
    msgs = session.get("messages") or []
    active_msg_txt = "\n".join(json.dumps(m) for m in msgs if not m.get("compacted"))
    qa_tok = llm_manager.estimate_tokens(active_qa_txt + ("\n" + active_msg_txt if active_msg_txt else ""))

    buckets["working_digest"] = working_tok
    buckets["tool_outputs"] = tool_tok
    buckets["qa_history"] = qa_tok

    total_used = sum(int(v or 0) for v in buckets.values())
    soft_budget = int(ctx.get("soft_budget") or _get_soft_budget())
    model_limit = int(ctx.get("model_context_limit") or 128000)

    ctx["buckets"] = buckets
    ctx["total_used"] = total_used
    ctx["usage_pct_of_budget"] = round((total_used / soft_budget) * 100, 1) if soft_budget else 0.0
    ctx["usage_pct_of_model"] = round((total_used / model_limit) * 100, 2) if model_limit else 0.0
    return ctx


def _collect_and_mark_turn_steps(trace: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Collect unattached trace entries for the completed turn and mark them turn_attached=True."""
    collected: List[Dict[str, Any]] = []
    for item in trace:
        if item.get("turn_attached"):
            continue
        t_type = item.get("type")
        if t_type not in ("reasoning_step", "tool_result", "compacted", "brain_update"):
            continue
        snap: Dict[str, Any] = {
            "type": t_type,
            "provider": item.get("provider"),
            "model": item.get("model"),
            "created_at": item.get("created_at"),
        }
        if t_type == "reasoning_step":
            snap["action"] = item.get("action")
            snap["thought"] = item.get("thought")
        elif t_type == "tool_result":
            snap["tool"] = item.get("tool")
            snap["args"] = item.get("args")
            out = item.get("output")
            snap["output"] = str(out)[:600] if out is not None else ""
        elif t_type == "compacted":
            snap["before"] = item.get("before")
            snap["after"] = item.get("after")
        elif t_type == "brain_update":
            snap["memory_id"] = item.get("memory_id")
            snap["category"] = item.get("category")
            snap["entity_key"] = item.get("entity_key")
            snap["summary"] = item.get("summary")
            snap["occurrence_count"] = item.get("occurrence_count", 1)
        collected.append(snap)
        item["turn_attached"] = True
    return collected


def _parse_iso_dt(raw_ts: Optional[str]) -> Optional[datetime]:
    if not raw_ts or not isinstance(raw_ts, str):
        return None
    try:
        return datetime.fromisoformat(raw_ts.strip().replace(" ", "T"))
    except Exception:
        return None


def _snapshot_trace_item(item: Dict[str, Any]) -> Dict[str, Any]:
    t_type = item.get("type")
    snap: Dict[str, Any] = {
        "type": t_type,
        "provider": item.get("provider"),
        "model": item.get("model"),
        "created_at": item.get("created_at"),
    }
    if t_type == "reasoning_step":
        snap["action"] = item.get("action")
        snap["thought"] = item.get("thought")
    elif t_type == "tool_result":
        snap["tool"] = item.get("tool")
        snap["args"] = item.get("args")
        out = item.get("output")
        snap["output"] = str(out)[:600] if out is not None else ""
    elif t_type == "compacted":
        snap["before"] = item.get("before")
        snap["after"] = item.get("after")
    elif t_type == "brain_update":
        snap["memory_id"] = item.get("memory_id")
        snap["category"] = item.get("category")
        snap["entity_key"] = item.get("entity_key")
        snap["summary"] = item.get("summary")
        snap["occurrence_count"] = item.get("occurrence_count", 1)
    return snap


def normalize_legacy_session_turns(session: Dict[str, Any]) -> Dict[str, Any]:
    """Partition unattached legacy trace entries chronologically across existing messages."""
    if not session:
        return session
    trace = list(session.get("trace") or [])
    messages = list(session.get("messages") or [])
    if not trace or not messages:
        return session

    has_unattached = any(not t.get("turn_attached") for t in trace)
    agent_indices = [i for i, m in enumerate(messages) if m.get("type") in ("artifact", "reply")]
    needs_partition = has_unattached and any(not (messages[i].get("steps") or []) for i in agent_indices)
    if not needs_partition:
        return session

    from datetime import timedelta

    # Build chronological windows for each agent output message
    changed = False
    for pos, msg_idx in enumerate(agent_indices):
        msg = messages[msg_idx]
        msg_dt = _parse_iso_dt(msg.get("created_at"))
        if not msg_dt:
            continue
        end_dt = msg_dt + timedelta(seconds=2)

        start_dt: Optional[datetime] = None
        if pos > 0:
            # Find preceding user message or previous agent message
            prev_dt = None
            for back in range(msg_idx - 1, -1, -1):
                cand_dt = _parse_iso_dt(messages[back].get("created_at"))
                if cand_dt:
                    prev_dt = cand_dt
                    if messages[back].get("role") == "user":
                        break
            start_dt = prev_dt

        attached_steps = list(msg.get("steps") or [])
        for t in trace:
            if t.get("turn_attached"):
                continue
            t_type = t.get("type")
            if t_type not in ("reasoning_step", "tool_result"):
                continue
            t_dt = _parse_iso_dt(t.get("created_at"))
            if t_dt is None:
                # Initial untimestamped tool_results belong to the first agent output
                in_window = (pos == 0)
            else:
                in_window = (t_dt <= end_dt) and (start_dt is None or t_dt >= start_dt - timedelta(seconds=1))
            if in_window:
                if not msg.get("steps"):
                    attached_steps.append(_snapshot_trace_item(t))
                t["turn_attached"] = True
                changed = True

        if attached_steps and not msg.get("steps"):
            msg["steps"] = attached_steps
            changed = True

    # Seal any earlier orphan compacted/reasoning items prior to the latest user message
    latest_user_dt = None
    for m in reversed(messages):
        if m.get("role") == "user":
            latest_user_dt = _parse_iso_dt(m.get("created_at"))
            break

    for t in trace:
        if t.get("turn_attached"):
            continue
        t_dt = _parse_iso_dt(t.get("created_at"))
        if session.get("status") == "completed":
            t["turn_attached"] = True
            changed = True
        elif latest_user_dt and t_dt and t_dt < latest_user_dt:
            t["turn_attached"] = True
            changed = True

    # Backfill legacy memory_updates into the first assistant message's steps if not already present
    legacy_memories = list(session.get("memory_updates") or [])
    if legacy_memories and agent_indices:
        has_brain_step = any(t.get("type") == "brain_update" for t in trace) or any(
            st.get("type") == "brain_update"
            for idx in agent_indices
            for st in (messages[idx].get("steps") or [])
        )
        if not has_brain_step:
            target_idx = next((idx for idx in agent_indices if messages[idx].get("type") == "artifact"), agent_indices[0])
            target_steps = list(messages[target_idx].get("steps") or [])
            for m in legacy_memories:
                if not isinstance(m, dict) or not m.get("entity_key"):
                    continue
                target_steps.append({
                    "type": "brain_update",
                    "memory_id": m.get("id"),
                    "category": m.get("category"),
                    "entity_key": m.get("entity_key"),
                    "summary": m.get("summary"),
                    "occurrence_count": m.get("occurrence_count", 1),
                    "provider": messages[target_idx].get("provider") or session.get("provider_used"),
                    "model": messages[target_idx].get("model") or session.get("model_used"),
                    "created_at": messages[target_idx].get("created_at"),
                })
            messages[target_idx] = {**messages[target_idx], "steps": target_steps}
            changed = True

    if changed:
        return db.update_agent_session(session["id"], trace=trace, messages=messages)
    return session


def compact_session_context(session_id: int, keep_recent_messages: int = 0, exclude_current_turn: bool = False) -> Dict[str, Any]:
    """Compact active raw tool outputs, Q&A history, and messages into working_digest using the Compactor role."""
    session = db.get_agent_session(session_id)
    if not session:
        raise ValueError("Agent session not found.")

    trace = list(session.get("trace") or [])
    qa = list(session.get("qa_history") or [])
    messages = list(session.get("messages") or [])
    uncompacted_tools = [
        t for t in trace
        if t.get("type") == "tool_result"
        and not t.get("compacted")
        and (not exclude_current_turn or t.get("turn_attached"))
    ]
    uncompacted_qa = [q for q in qa if not q.get("compacted")]
    uncompacted_msgs = [m for m in messages if not m.get("compacted")]
    if keep_recent_messages > 0:
        msgs_to_compact = uncompacted_msgs[:-keep_recent_messages] if len(uncompacted_msgs) > keep_recent_messages else []
    else:
        msgs_to_compact = uncompacted_msgs

    before_stats = dict(session.get("context_stats") or {})
    before_total = int(before_stats.get("total_used", 0))

    if not uncompacted_tools and not uncompacted_qa and not msgs_to_compact:
        return {
            "compacted": False,
            "reason": "Nothing uncompacted to shrink. System prompt and Telemetry Digest remain fixed.",
            "before_total_tokens": before_total,
            "after_total_tokens": before_total,
            "compacted_counts": {"tools": 0, "qa_rounds": 0, "messages": 0},
            "context_stats": before_stats,
        }

    before_chars = (
        len(session.get("working_digest") or "")
        + sum(len(str(t.get("output", ""))) for t in uncompacted_tools)
        + sum(len(json.dumps(q)) for q in uncompacted_qa)
        + sum(len(json.dumps(m)) for m in msgs_to_compact)
    )

    payload_text = _build_conversation_context(session)
    prompt = (
        "Compress the following battery investigation tool outputs, user Q&A, and conversation into a dense, ultra-concise Working Digest (<= 250 words, shorter if input is small).\n"
        "Preserve ALL exact package names, mAh numbers, setting values, timestamps, and user-confirmed facts (e.g. executed ADB commands or intentional preferences).\n"
        "Drop verbose formatting, prose padding, and redundant lines.\n\n"
        f"{payload_text}"
    )

    comp_cfg = _resolve_session_role_config(session, role="compactor")
    try:
        new_digest = llm_manager.call_llm_tracked(
            messages=[{"role": "user", "content": prompt}],
            report_id=session["report_id"],
            action_type="agent_context_compact",
            role="compactor",
            provider_override=comp_cfg["provider"],
            model_override=comp_cfg["model"],
        ).strip()
    except Exception:
        # Deterministic fallback compression
        bullets = []
        if session.get("working_digest"):
            bullets.append(session["working_digest"][:800])
        for t in uncompacted_tools:
            bullets.append(f"- {t.get('tool')}: {str(t.get('output', ''))[:220]}")
        for q in uncompacted_qa:
            for a in q.get("answers", []):
                bullets.append(f"- User answered '{a.get('question', a.get('question_id'))}': {a.get('answer')} {a.get('notes', '')}")
        for m in msgs_to_compact:
            if m.get("type") == "artifact":
                bullets.append(f"- Artifact v{m.get('version')}: {m.get('title')}")
            elif m.get("content"):
                bullets.append(f"- {m.get('role', 'msg')}: {str(m.get('content'))[:180]}")
        new_digest = "\n".join(bullets)[:1800]

    for t in trace:
        if t.get("type") == "tool_result" and (not exclude_current_turn or t.get("turn_attached")):
            t["compacted"] = True
    for q in qa:
        q["compacted"] = True
    if msgs_to_compact:
        if keep_recent_messages > 0:
            # Mark only uncompacted messages prior to the last `keep_recent_messages`
            keep_ids = set(id(m) for m in uncompacted_msgs[-keep_recent_messages:])
            for m in messages:
                if not m.get("compacted") and id(m) not in keep_ids:
                    m["compacted"] = True
        else:
            for m in messages:
                m["compacted"] = True

    before_tok = max(1, before_chars // 4)
    after_tok = max(1, len(new_digest) // 4)
    trace.append({
        "type": "compacted",
        "before": before_tok,
        "after": after_tok,
        "provider": comp_cfg["provider"],
        "model": comp_cfg["model"],
        "created_at": db.utc_now_iso(),
        "turn_attached": not exclude_current_turn,
    })

    updated = db.update_agent_session(
        session_id,
        working_digest=new_digest,
        trace=trace,
        qa_history=qa,
        messages=messages,
    )
    new_ctx = _recompute_session_context_stats(updated)
    if new_ctx:
        updated = db.update_agent_session(session_id, context_stats=new_ctx)
    after_total = int((updated.get("context_stats") or {}).get("total_used", before_total))

    return {
        "compacted": True,
        "before_tokens_est": before_tok,
        "after_tokens_est": after_tok,
        "before_total_tokens": before_total,
        "after_total_tokens": after_total,
        "compacted_counts": {
            "tools": len(uncompacted_tools),
            "qa_rounds": len(uncompacted_qa),
            "messages": len(msgs_to_compact),
        },
        "provider": comp_cfg["provider"],
        "model": comp_cfg["model"],
        "working_digest": new_digest,
        "context_stats": updated.get("context_stats", {}),
    }


def summarize_session_findings(session_id: int) -> Dict[str, Any]:
    """Generate a concise thread summary and append it to the end of the conversation thread."""
    session = db.get_agent_session(session_id)
    if not session:
        raise ValueError("Agent session not found.")
    report = db.get_report_by_id(session["report_id"])
    comp_cfg = _resolve_session_role_config(session, role="compactor")
    ctx_text = _build_conversation_context(session)

    # If older messages were compacted and working_digest is somehow empty, include compact snippets
    all_msgs = list(session.get("messages") or [])
    if all_msgs and not session.get("working_digest") and all(m.get("compacted") for m in all_msgs):
        hist_lines = ["=== EARLIER CONVERSATION ==="]
        for m in all_msgs:
            if m.get("type") == "artifact":
                hist_lines.append(f"[Generated Report Artifact v{m.get('version')}: {m.get('title')}]")
            elif m.get("content"):
                hist_lines.append(f"{m.get('role', 'agent').title()}: {str(m.get('content'))[:400]}")
        ctx_text = ctx_text + "\n\n" + "\n".join(hist_lines)

    prompt = (
        "Summarize the entire battery investigation and conversation thread so far in 4-6 concise Markdown bullet points.\n"
        "Cite exact packages, mAh, settings, conclusions, and any open questions remaining. Plain text metrics only (no LaTeX).\n\n"
        f"{ctx_text}"
    )
    summary_md = llm_manager.call_llm_tracked(
        messages=[{"role": "user", "content": prompt}],
        report_id=session["report_id"],
        action_type="agent_interim_summary",
        role="compactor",
        provider_override=comp_cfg["provider"],
        model_override=comp_cfg["model"],
    )
    clean_summary = parser.sanitize_ai_output(
        llm_manager.clean_latex_math(summary_md),
        (report or {}).get("summary_text", ""),
    )
    msg_entry = {
        "role": "assistant",
        "type": "summary",
        "content": clean_summary,
        "provider": comp_cfg["provider"],
        "model": comp_cfg["model"],
        "created_at": db.utc_now_iso(),
        "compacted": False,
    }
    all_msgs.append(msg_entry)
    updated = db.update_agent_session(session_id, messages=all_msgs)
    new_ctx = _recompute_session_context_stats(updated)
    if new_ctx:
        updated = db.update_agent_session(session_id, context_stats=new_ctx)
    return {
        "session_id": session_id,
        "summary_markdown": clean_summary,
        "message": msg_entry,
        "provider": comp_cfg["provider"],
        "model": comp_cfg["model"],
        "context_stats": updated.get("context_stats", {}),
        "session": updated,
    }


def _sse_line(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, default=str)}\n\n"


def _resolve_session_role_config(session: Dict[str, Any], role: str = "agent") -> Dict[str, Any]:
    if role == "compactor":
        prov_ov = (session.get("compactor_provider_used") or "").strip() or None
        mod_ov = (session.get("compactor_model_used") or "").strip() or None
        return llm_manager.get_role_config(role="compactor", provider_override=prov_ov, model_override=mod_ov)
    prov_ov = (session.get("provider_used") or "").strip() or None
    mod_ov = (session.get("model_used") or "").strip() or None
    return llm_manager.get_role_config(role="agent", provider_override=prov_ov, model_override=mod_ov)


def _persist_session_error(session_id: int, exc: Exception) -> Dict[str, Any]:
    err_detail = llm_manager.parse_llm_error(exc)
    db.update_agent_session(session_id, status="error", last_error=err_detail)
    return err_detail


def update_session_models(
    session_id: int,
    agent_provider: Optional[str] = None,
    agent_model: Optional[str] = None,
    compactor_provider: Optional[str] = None,
    compactor_model: Optional[str] = None,
) -> Dict[str, Any]:
    session = db.get_agent_session(session_id)
    if not session:
        raise ValueError("Agent session not found.")

    updates: Dict[str, Any] = {}
    if agent_provider is not None:
        updates["provider_used"] = agent_provider.strip()
    if agent_model is not None:
        prov_for_norm = updates.get("provider_used", session.get("provider_used", ""))
        updates["model_used"] = (
            llm_manager.normalize_model_name(prov_for_norm, agent_model.strip())
            if agent_model.strip() and prov_for_norm
            else agent_model.strip()
        )
    if compactor_provider is not None:
        updates["compactor_provider_used"] = compactor_provider.strip()
    if compactor_model is not None:
        cprov_for_norm = updates.get("compactor_provider_used", session.get("compactor_provider_used", ""))
        updates["compactor_model_used"] = (
            llm_manager.normalize_model_name(cprov_for_norm, compactor_model.strip())
            if compactor_model.strip() and cprov_for_norm
            else compactor_model.strip()
        )

    updated = db.update_agent_session(session_id, **updates) if updates else session
    resolved_agent = _resolve_session_role_config(updated, role="agent")
    resolved_compactor = _resolve_session_role_config(updated, role="compactor")

    # Update context_stats model_context_limit if context_stats is already populated
    ctx = dict(updated.get("context_stats") or {})
    if ctx:
        new_limit = llm_manager.get_model_context_limit(resolved_agent["model"])
        total_used = int(ctx.get("total_used", 0))
        ctx["model_context_limit"] = new_limit
        ctx["usage_pct_of_model"] = round((total_used / new_limit) * 100, 2) if new_limit else 0.0
        updated = db.update_agent_session(session_id, context_stats=ctx)

    return {
        "session": updated,
        "resolved_agent": {"provider": resolved_agent["provider"], "model": resolved_agent["model"]},
        "resolved_compactor": {"provider": resolved_compactor["provider"], "model": resolved_compactor["model"]},
    }


def truncate_session_messages(session_id: int, from_index: int) -> Dict[str, Any]:
    """Remove the message at `from_index` and all following messages from the session conversation."""
    session = db.get_agent_session(session_id)
    if not session:
        raise ValueError("Agent session not found.")

    messages = list(session.get("messages") or [])
    if from_index < 0 or from_index >= len(messages):
        raise ValueError(f"Invalid message index: {from_index}.")

    kept = messages[:from_index]
    removed_count = len(messages) - from_index
    trace = list(session.get("trace") or [])
    for item in trace:
        item["turn_attached"] = True

    updated = db.update_agent_session(
        session_id,
        messages=kept,
        trace=trace,
        last_error={},
        status="completed",
    )

    new_ctx = _recompute_session_context_stats(updated)
    if new_ctx:
        updated = db.update_agent_session(session_id, context_stats=new_ctx)

    return {
        "session": updated,
        "removed_count": removed_count,
        "remaining_count": len(kept),
        "context_stats": updated.get("context_stats", {}),
    }


def edit_message_and_rerun_stream(
    session_id: int,
    message_index: int,
    content: str,
    request_new_report: bool = False,
    scope: Optional[str] = None,
    custom_start: Optional[str] = None,
    custom_end: Optional[str] = None,
) -> Generator[str, None, None]:
    """Edit a user message at `message_index`, truncate all following messages, and re-run the agent."""
    session = db.get_agent_session(session_id)
    if not session:
        yield _sse_line({"type": "error", "message": "Agent session not found."})
        return
    report = db.get_report_by_id(session["report_id"])
    if not report:
        yield _sse_line({"type": "error", "message": "Report not found."})
        return

    messages = list(session.get("messages") or [])
    if message_index < 0 or message_index >= len(messages):
        yield _sse_line({"type": "error", "message": f"Invalid message index: {message_index}."})
        return
    if messages[message_index].get("role") != "user":
        yield _sse_line({"type": "error", "message": "Only user messages can be edited."})
        return

    clean_text = (content or "").strip()
    if not clean_text:
        yield _sse_line({"type": "error", "message": "Edited message cannot be empty."})
        return

    kept = messages[:message_index]
    kept.append({
        "role": "user",
        "type": "message",
        "content": clean_text,
        "created_at": db.utc_now_iso(),
        "edited": True,
        "compacted": False,
    })
    trace = list(session.get("trace") or [])
    for item in trace:
        item["turn_attached"] = True
    upd_kwargs: Dict[str, Any] = {"status": "investigating", "messages": kept, "trace": trace, "last_error": {}}
    if scope:
        upd_kwargs["scope"] = scope
        upd_kwargs["custom_start"] = custom_start
        upd_kwargs["custom_end"] = custom_end
    db.update_agent_session(session_id, **upd_kwargs)
    try:
        yield from _run_agent_loop_stream(
            session_id,
            report,
            conversation_mode=True,
            request_new_report=request_new_report,
        )
    except Exception as e:
        err_detail = _persist_session_error(session_id, e)
        yield _sse_line({"type": "error", "message": str(e), "detail": err_detail})


def _apply_memory_updates(
    dev_key: str,
    report_id: int,
    raw_updates: List[Dict[str, Any]],
    drift_info: Optional[Dict[str, Any]] = None,
    include_reverts: bool = False,
) -> List[Dict[str, Any]]:
    applied_memories: List[Dict[str, Any]] = []
    for mu in (raw_updates or []):
        if not isinstance(mu, dict) or not mu.get("entity_key") or not mu.get("summary"):
            continue
        saved_m = agent_brain.upsert_memory(
            device_key=dev_key,
            category=mu.get("category", "environment_fact"),
            entity_key=mu["entity_key"],
            summary=mu["summary"],
            evidence=mu.get("evidence") or {},
            confidence=float(mu.get("confidence", 0.85)),
            report_id=report_id,
            pinned=mu.get("pinned"),
            from_llm=True,
        )
        if not saved_m:
            continue
        applied_memories.append({
            "id": saved_m["id"],
            "category": saved_m["category"],
            "entity_key": saved_m["entity_key"],
            "summary": saved_m["summary"],
            "occurrence_count": saved_m["occurrence_count"],
        })

    if include_reverts and drift_info:
        existing_keys = {(m["category"], m["entity_key"]) for m in applied_memories}
        for rev in drift_info.get("suspected_reverts") or []:
            if ("os_revert_indicator", rev["entity_key"]) not in existing_keys:
                saved_rev = agent_brain.upsert_memory(
                    device_key=dev_key,
                    category="os_revert_indicator",
                    entity_key=rev["entity_key"],
                    summary=f"OS reverted {rev['entity_key']} from '{rev['expected']}' back to '{rev['observed']}'",
                    evidence={"expected": rev["expected"], "observed": rev["observed"]},
                    confidence=0.95,
                    report_id=report_id,
                    pinned=True,
                )
                applied_memories.append({
                    "id": saved_rev["id"],
                    "category": saved_rev["category"],
                    "entity_key": saved_rev["entity_key"],
                    "summary": saved_rev["summary"],
                    "occurrence_count": saved_rev["occurrence_count"],
                })

    if applied_memories:
        active_mems = db.list_agent_memory(device_key=dev_key, status="active")
        if len(active_mems) > agent_brain.MAX_ACTIVE_MEMORIES_BEFORE_COMPACT:
            agent_brain.compact_brain(dev_key, latest_report_id=report_id)

    return applied_memories


def _run_agent_loop_stream(
    session_id: int,
    report: Dict[str, Any],
    force_finalize: bool = False,
    resume_approved_tool: Optional[Dict[str, Any]] = None,
    conversation_mode: bool = False,
    request_new_report: bool = False,
    turn_allowed_tools: Optional[set] = None,
) -> Generator[str, None, None]:
    session = db.get_agent_session(session_id)
    if not session:
        yield _sse_line({"type": "error", "message": "Agent session not found."})
        return
    session = normalize_legacy_session_turns(session)

    scope = session["scope"]
    custom_start = session.get("custom_start")
    custom_end = session.get("custom_end")
    tool_policies = session.get("tool_policies") or {}
    trace = list(session.get("trace") or [])
    qa_history = list(session.get("qa_history") or [])

    agent_cfg = _resolve_session_role_config(session, role="agent")
    model_id = agent_cfg["model"]
    dev_key = agent_brain.normalize_device_key(report.get("device_info", ""))
    tz = db.get_setting("device_timezone", "Europe/Warsaw")

    digest_text, _ = telemetry_service.build_executive_digest_for_agent(
        report, scope=scope, custom_start=custom_start, custom_end=custom_end
    )
    temporal_ctx = build_temporal_context(report, device_tz=tz)
    agent_brain.decay_stale_memories(dev_key, report["id"])
    brain_card = agent_brain.get_core_device_card(dev_key)

    # Fetch immediate previous report for drift check
    summaries = db.get_all_reports_summary()
    prev_ids = [s["id"] for s in summaries if s["id"] < report["id"] and agent_brain.normalize_device_key(s.get("device_info", "")) == dev_key][:1]
    prev_reports = [db.get_report_by_id(pid) for pid in prev_ids]
    drift_info = agent_brain.detect_config_drift_and_reverts(report, [r for r in prev_reports if r])

    experiments = db.list_experiments(dev_key)
    adb_status = adb_service.get_adb_status()
    system_prompt = _build_system_prompt(
        report, scope, digest_text, temporal_ctx, drift_info, brain_card, tool_policies,
        experiments=experiments, adb_status=adb_status,
    )

    # If resuming from an approved tool call, execute it first
    if resume_approved_tool:
        t_name = resume_approved_tool.get("tool", "")
        t_args = resume_approved_tool.get("args") or {}
        yield _sse_line({
            "type": "tool_start",
            "tool": t_name,
            "args": t_args,
            "thought": "Executing user-approved tool",
            "provider": agent_cfg["provider"],
            "model": model_id,
        })
        out = agent_tools.execute_tool(t_name, t_args, report, scope=scope, custom_start=custom_start, custom_end=custom_end)
        trace.append({
            "type": "tool_result",
            "tool": t_name,
            "args": t_args,
            "output": out,
            "provider": agent_cfg["provider"],
            "model": model_id,
            "created_at": db.utc_now_iso(),
            "compacted": False,
            "focus_report_id": report["id"],
            "focus_scope": scope,
        })
        session = db.update_agent_session(session_id, status="investigating", pending_tool_approval={}, trace=trace)
        ctx_stats = compute_context_stats(session, system_prompt, model_id)
        db.update_agent_session(session_id, context_stats=ctx_stats)
        yield _sse_line({
            "type": "tool_result",
            "tool": t_name,
            "preview": out[:240],
            "provider": agent_cfg["provider"],
            "model": model_id,
            "context_stats": ctx_stats,
        })
        if t_name == "manage_experiment":
            yield _sse_line({
                "type": "experiment_update",
                "experiments": db.list_experiments(dev_key),
            })

    tool_calls_this_turn = 0
    qa_rounds = len(qa_history)
    called_tool_sigs: set = set()
    max_compare_by_scope: Dict[str, int] = {}
    adb_cmd_counts: Dict[str, int] = {}
    synthesis_retried = False
    retried_missing_tools = False
    retried_missing_clarification = False
    empty_reply_retries = 0
    consecutive_dedups = 0
    retry_directive_override = ""

    # Detect active turn preset, whether user supplied a note up front, and latest user text
    active_preset_key = ""
    last_user_text = ""
    user_supplied_note = False
    for m in reversed(session.get("messages") or []):
        if m.get("role") == "assistant":
            break
        if m.get("role") == "user":
            if not last_user_text:
                last_user_text = str(m.get("content") or "").strip()
            if m.get("has_user_note") or (not m.get("preset") and str(m.get("content") or "").strip()):
                user_supplied_note = True
            if m.get("preset"):
                active_preset_key = str(m.get("preset") or "").strip().lower()
                break
    preset_instruction = _ADVISOR_PRESETS.get(active_preset_key, "")

    observer_needs_user_context = False
    observer_gap_summary = ""
    if active_preset_key == "audit_device":
        try:
            import forensic_engine as _fe
            dev_summaries = db.get_all_reports_summary(device_key=dev_key)
            prev_reps = []
            for s in dev_summaries:
                sid = s.get("id")
                if sid and sid < report["id"]:
                    fp = db.get_report_by_id(sid)
                    if fp:
                        prev_reps.append(fp)
                    if len(prev_reps) >= 3:
                        break
            obs = _fe.compute_observer_hints(
                report,
                dev_key,
                prev_reports=prev_reps,
                active_memories=db.list_agent_memory(device_key=dev_key, status="active"),
                artifacts=db.list_report_artifacts(report["id"]),
                experiments=db.list_experiments(dev_key),
                has_user_note=user_supplied_note,
            )
            if obs.get("needs_user_context") and not user_supplied_note:
                observer_needs_user_context = True
                swing_h = next((h for h in (obs.get("hints") or []) if h.get("id") == "overnight_swing"), None)
                if swing_h:
                    observer_gap_summary = f"{swing_h.get('title')} ({swing_h.get('detail')})"
        except Exception:
            observer_needs_user_context = False

        if user_supplied_note and last_user_text:
            preset_instruction += (
                f"\n\nUSER CONTEXT PROVIDED UP FRONT (do NOT re-ask what they already explained):\n"
                f"{last_user_text}"
            )
        elif observer_needs_user_context and qa_rounds == 0:
            preset_instruction += (
                f"\n\nUNEXPLAINED CONTEXT GAP DETECTED: {observer_gap_summary}. "
                "The user has NOT yet explained what changed. After calling your verification tools "
                "(`compare_with_previous_reports` + `get_scope_telemetry(scope='night')` / `adb_inspect` if connected), "
                "emit `ask_user` with ONE sharp multiple-choice question (`allow_free_text: true`) asking what changed "
                "before finalizing the brief or offering Save Dossier."
            )

    while tool_calls_this_turn <= MAX_TOOL_CALLS_PER_TURN:
        session = db.get_agent_session(session_id)
        agent_cfg = _resolve_session_role_config(session, role="agent")
        model_id = agent_cfg["model"]
        ctx_stats = compute_context_stats(session, system_prompt, model_id)

        # Auto-compact only prior-turn items if context exceeds 60% of soft budget (never wipe current-turn tool outputs)
        prior_uncompacted_tools = [
            t for t in (session.get("trace") or [])
            if t.get("type") == "tool_result" and not t.get("compacted") and t.get("turn_attached")
        ]
        if ctx_stats["usage_pct_of_budget"] >= 60.0 and len(prior_uncompacted_tools) >= 3:
            comp_res = compact_session_context(session_id, keep_recent_messages=2, exclude_current_turn=True)
            if comp_res.get("compacted"):
                session = db.get_agent_session(session_id)
                trace = list(session.get("trace") or [])
                ctx_stats = compute_context_stats(session, system_prompt, model_id)
                db.update_agent_session(session_id, context_stats=ctx_stats)
                yield _sse_line({
                    "type": "context_compacted",
                    "before": comp_res["before_tokens_est"],
                    "after": comp_res["after_tokens_est"],
                    "provider": comp_res.get("provider"),
                    "model": comp_res.get("model"),
                    "context_stats": ctx_stats,
                })

        db.update_agent_session(session_id, context_stats=ctx_stats)
        conv_ctx = _build_conversation_context(session)

        directive = ""
        if retry_directive_override:
            directive = retry_directive_override
            retry_directive_override = ""
        elif force_finalize or (not conversation_mode and qa_rounds >= MAX_SAFETY_ROUNDS):
            directive = "\n\nDIRECTIVE: You MUST now output action 'synthesize_report' with a complete, grounded final report and memory_updates."
        elif request_new_report:
            directive = (
                f"\n\nDIRECTIVE: The user explicitly requested a revised/updated Canvas report for the ACTIVE FOCUS "
                f"(Report #{report['id']}, scope='{scope}'). Verify exact metrics for scope='{scope}' using tools if not yet fetched "
                "for this focus (never mix Night KPIs into Full Timeline or full-window wakeup counts into Custom Window, and never cite "
                "app multicast locks unless verified in the current bugreport's raw wifi dump), then emit 'synthesize_report' to produce the next report version."
            )
        elif conversation_mode:
            if tool_calls_this_turn >= MAX_TOOL_CALLS_PER_TURN:
                directive = "\n\nDIRECTIVE: Tool budget for this turn reached. Output 'reply_user' now with your grounded findings (or 'synthesize_report' only if a formal Canvas report was explicitly requested)."
            elif preset_instruction:
                directive = f"\n\nDIRECTIVE: {preset_instruction}"
            else:
                directive = "\n\nDIRECTIVE: Respond in continuous Advisor mode using 'reply_user' (calling tools first if needed) anchored to the ACTIVE DEVICE FOCUS. Always finish 'reply_user' with a clear **Next Step** recommendation. Only emit 'synthesize_report' if the user explicitly asks to write/update a Canvas report or if new evidence materially invalidates an existing interactive report."
        elif tool_calls_this_turn >= MAX_TOOL_CALLS_PER_TURN:
            directive = "\n\nDIRECTIVE: Tool budget for this turn reached. Output either 'ask_user' or 'synthesize_report' now."

        yield _sse_line({
            "type": "step",
            "message": "Agent reasoning...",
            "provider": agent_cfg["provider"],
            "model": model_id,
            "context_stats": ctx_stats,
        })

        raw_resp = llm_manager.call_llm_tracked(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": conv_ctx + directive},
            ],
            report_id=report["id"],
            action_type="agent_step",
            role="agent",
            provider_override=agent_cfg["provider"],
            model_override=model_id,
        )

        raw_stripped = (raw_resp or "").strip()
        if not raw_stripped:
            if empty_reply_retries < 2:
                empty_reply_retries += 1
                retry_directive_override = (
                    "\n\nDIRECTIVE: Your previous model call returned an empty response. "
                    "Respond with a valid JSON action (`tool_call`, `ask_user`, `reply_user`, or `synthesize_report`) "
                    "containing concrete tool arguments or non-empty grounded Markdown findings."
                )
                continue
            err_detail = _persist_session_error(session_id, RuntimeError("Model returned an empty response."))
            yield _sse_line({"type": "error", "message": "Model returned an empty response. Click Retry to try again.", "detail": err_detail})
            return

        action_obj = _extract_json_action(raw_resp)
        if not action_obj and raw_stripped:
            # 1-shot format repair (only when raw text is non-empty)
            repair_resp = llm_manager.call_llm_tracked(
                messages=[
                    {"role": "system", "content": "Convert the following text into valid JSON matching one of the 4 agent actions (tool_call, ask_user, reply_user, synthesize_report). Return JSON ONLY."},
                    {"role": "user", "content": raw_stripped[:16000]},
                ],
                report_id=report["id"],
                action_type="agent_step_repair",
                role="agent",
                provider_override=agent_cfg["provider"],
                model_override=model_id,
            )
            action_obj = _extract_json_action(repair_resp)

        if not action_obj:
            if conversation_mode and not request_new_report:
                action_obj = {"action": "reply_user", "message_markdown": raw_stripped, "memory_updates": []}
            else:
                action_obj = {"action": "synthesize_report", "report_markdown": raw_stripped, "memory_updates": []}

        if isinstance(action_obj.get("open_hypotheses"), list):
            clean_hyps = [str(h).strip()[:200] for h in action_obj["open_hypotheses"] if str(h).strip()][:5]
            db.update_agent_session(session_id, hypotheses=clean_hyps)

        act = action_obj.get("action")
        trace.append({
            "type": "reasoning_step",
            "action": act,
            "thought": str(action_obj.get("thought") or "")[:240],
            "provider": agent_cfg["provider"],
            "model": model_id,
            "created_at": db.utc_now_iso(),
            "compacted": False,
            "focus_report_id": report["id"],
            "focus_scope": scope,
        })

        if act == "tool_call" and not force_finalize and tool_calls_this_turn < MAX_TOOL_CALLS_PER_TURN:
            t_name = str(action_obj.get("tool") or "").strip()
            t_args = action_obj.get("args") or {}
            thought = action_obj.get("thought") or ""
            eff_pol = agent_tools.resolve_tool_policy(t_name, session_overrides=tool_policies)

            if eff_pol == "disabled":
                out = f"Tool '{t_name}' is disabled by user configuration. Proceed without it."
                trace.append({"type": "tool_result", "tool": t_name, "args": t_args, "output": out, "compacted": False})
                db.update_agent_session(session_id, trace=trace)
                tool_calls_this_turn += 1
                continue

            # Deterministic per-turn duplicate tool-call guard (prevents flash-lite redundant loops)
            is_dup_adb_cmd = False
            norm_adb_cmd = ""
            if t_name == "adb_inspect":
                norm_adb_cmd = re.sub(r"\s+", " ", str(t_args.get("command") or "").strip().lower())
                norm_rx = str(t_args.get("filter_regex") or "").strip()
                norm_ser = str(t_args.get("serial") or "").strip()
                sig = f"adb_inspect:{norm_adb_cmd}|{norm_rx}|{norm_ser}"
                is_dup_adb_cmd = adb_cmd_counts.get(norm_adb_cmd, 0) >= 2
            else:
                sig_args = {k: v for k, v in t_args.items() if k != "limit"} if t_name == "query_timeline_window" else t_args
                try:
                    sig = f"{t_name}:{json.dumps(sig_args, sort_keys=True, default=str)}"
                except Exception:
                    sig = f"{t_name}:{str(sig_args)}"
            cmp_scope = str(t_args.get("scope") or scope).strip().lower() or scope
            cmp_cnt = int(t_args.get("count", 4)) if t_name == "compare_with_previous_reports" else 0
            is_dup_compare = (
                t_name == "compare_with_previous_reports"
                and cmp_cnt <= max_compare_by_scope.get(cmp_scope, 0)
            )
            if sig in called_tool_sigs or is_dup_compare or is_dup_adb_cmd:
                consecutive_dedups += 1
                if consecutive_dedups >= 2:
                    dedup_out = (
                        f"[Dedup] '{t_name}' was already fetched earlier in this turn (repeated {consecutive_dedups} times). "
                        "Do NOT call any more tools. Immediately output 'reply_user' (or 'synthesize_report' if a report was requested)."
                    )
                    trace.append({"type": "tool_result", "tool": t_name, "args": t_args, "output": dedup_out, "compacted": False, "dedup": True})
                    db.update_agent_session(session_id, trace=trace)
                    tool_calls_this_turn = MAX_TOOL_CALLS_PER_TURN
                    target_act = "synthesize_report" if (request_new_report or not conversation_mode) else "reply_user"
                    retry_directive_override = (
                        f"\n\nDIRECTIVE: Repeated duplicate tool calls detected. Stop calling tools and immediately emit '{target_act}' "
                        "using the grounded evidence already collected in context."
                    )
                    continue
                dedup_out = (
                    f"[Dedup] '{t_name}' with equivalent or broader data was already fetched earlier in this turn. "
                    "Use the existing results in context and output 'reply_user', 'ask_user', or 'synthesize_report' now."
                )
                trace.append({"type": "tool_result", "tool": t_name, "args": t_args, "output": dedup_out, "compacted": False, "dedup": True})
                db.update_agent_session(session_id, trace=trace)
                tool_calls_this_turn += 1
                continue

            if eff_pol == "ask" and t_name not in (turn_allowed_tools or set()):
                pending = {"tool": t_name, "args": t_args, "thought": thought}
                db.update_agent_session(
                    session_id,
                    status="awaiting_approval",
                    pending_tool_approval=pending,
                    trace=trace,
                    context_stats=ctx_stats,
                )
                yield _sse_line({
                    "type": "tool_approval_required",
                    "session_id": session_id,
                    "tool": t_name,
                    "args": t_args,
                    "thought": thought,
                    "context_stats": ctx_stats,
                })
                return

            yield _sse_line({
                "type": "tool_start",
                "tool": t_name,
                "args": t_args,
                "thought": thought,
                "provider": agent_cfg["provider"],
                "model": model_id,
            })
            out = agent_tools.execute_tool(t_name, t_args, report, scope=scope, custom_start=custom_start, custom_end=custom_end)
            consecutive_dedups = 0
            called_tool_sigs.add(sig)
            if t_name == "adb_inspect" and norm_adb_cmd:
                adb_cmd_counts[norm_adb_cmd] = adb_cmd_counts.get(norm_adb_cmd, 0) + 1
            if t_name == "compare_with_previous_reports":
                max_compare_by_scope[cmp_scope] = max(max_compare_by_scope.get(cmp_scope, 0), cmp_cnt)
            trace.append({
                "type": "tool_result",
                "tool": t_name,
                "args": t_args,
                "output": out,
                "provider": agent_cfg["provider"],
                "model": model_id,
                "created_at": db.utc_now_iso(),
                "compacted": False,
                "focus_report_id": report["id"],
                "focus_scope": scope,
            })
            db.update_agent_session(session_id, trace=trace)
            ctx_stats = compute_context_stats(db.get_agent_session(session_id), system_prompt, model_id)
            db.update_agent_session(session_id, context_stats=ctx_stats)
            yield _sse_line({
                "type": "tool_result",
                "tool": t_name,
                "preview": out[:240],
                "provider": agent_cfg["provider"],
                "model": model_id,
                "context_stats": ctx_stats,
            })
            if t_name == "manage_experiment":
                yield _sse_line({
                    "type": "experiment_update",
                    "experiments": db.list_experiments(dev_key),
                })
            tool_calls_this_turn += 1
            continue

        elif act == "ask_user" and not force_finalize and qa_rounds < MAX_SAFETY_ROUNDS:
            questions = action_obj.get("questions") or []
            if not questions:
                # No questions supplied; force synthesis on next loop
                force_finalize = True
                continue
            findings = action_obj.get("findings_so_far") or ""
            db.update_agent_session(
                session_id,
                status="awaiting_user",
                pending_questions=questions,
                findings_summary=findings,
                trace=trace,
                context_stats=ctx_stats,
            )
            yield _sse_line({
                "type": "questions",
                "session_id": session_id,
                "questions": questions,
                "findings_so_far": findings,
                "round": qa_rounds + 1,
                "provider": agent_cfg["provider"],
                "model": model_id,
                "context_stats": ctx_stats,
            })
            return

        elif act == "reply_user":
            raw_msg = str(action_obj.get("message_markdown") or action_obj.get("report_markdown") or "").strip()
            protected_pkgs = agent_brain.get_protected_packages(dev_key)
            clean_msg = parser.sanitize_ai_output(
                llm_manager.clean_latex_math(raw_msg),
                report.get("summary_text", ""),
                config_snapshot=report.get("config_snapshot"),
                protected_packages=protected_pkgs,
            ).strip() if raw_msg else ""

            if not clean_msg:
                if empty_reply_retries < 2:
                    empty_reply_retries += 1
                    retry_directive_override = (
                        "\n\nDIRECTIVE: Your previous `reply_user` action had an empty `message_markdown`. "
                        "Either call a diagnostic tool (`compare_with_previous_reports`, `get_scope_telemetry`, `inspect_bugreport_service`, or `adb_inspect`) "
                        "OR reply with a non-empty, evidence-backed Markdown summary ending with a clear **Next Step** recommendation."
                    )
                    continue
                err_detail = _persist_session_error(session_id, RuntimeError("Agent returned an empty reply_user message."))
                yield _sse_line({"type": "error", "message": "Agent returned an empty reply. Click Retry to run again.", "detail": err_detail})
                return

            if (
                active_preset_key in ("investigate", "audit_device", "live_adb_probe")
                and tool_calls_this_turn == 0
                and not force_finalize
                and not retried_missing_tools
            ):
                has_focus_tool = any(
                    t.get("type") == "tool_result"
                    and not t.get("dedup")
                    and t.get("focus_report_id") == report["id"]
                    and t.get("focus_scope") == scope
                    for t in trace
                )
                has_compare_or_scope_tool = any(
                    t.get("type") == "tool_result"
                    and not t.get("dedup")
                    and t.get("focus_report_id") == report["id"]
                    and t.get("focus_scope") == scope
                    and t.get("tool") in ("compare_with_previous_reports", "get_scope_telemetry")
                    for t in trace
                )
                device_reports = db.get_all_reports_summary(device_key=dev_key)
                has_archive = bool(report.get("archive_path"))
                adb_online = any(d.get("state") == "device" for d in (adb_status.get("devices") or []))
                needs_investigate_compare = (
                    active_preset_key in ("investigate", "audit_device")
                    and len(device_reports) >= 2
                    and not has_compare_or_scope_tool
                )
                if (active_preset_key == "live_adb_probe" and adb_online) or needs_investigate_compare or (
                    not has_focus_tool and (len(device_reports) >= 2 or has_archive or adb_online)
                ):
                    retried_missing_tools = True
                    retry_directive_override = (
                        f"\n\nDIRECTIVE: Before replying for `{active_preset_key}` on Report #{report['id']} (scope='{scope}'), "
                        f"run at least one live verification tool (`compare_with_previous_reports` with scope='{scope}', `adb_inspect`, `get_scope_telemetry`, "
                        "or `inspect_bugreport_service`) so your findings include verified comparisons, raw dumpsys, or live device checks."
                    )
                    continue

            if (
                active_preset_key == "audit_device"
                and observer_needs_user_context
                and qa_rounds == 0
                and not force_finalize
                and not retried_missing_clarification
            ):
                retried_missing_clarification = True
                retry_directive_override = (
                    f"\n\nDIRECTIVE: An unexplained >30% overnight swing was detected ({observer_gap_summary}) "
                    "and the user has not shared what changed yet. Do NOT output `reply_user` yet. "
                    "Emit `ask_user` with ONE sharp, natural multiple-choice question (`allow_free_text: true`) "
                    "asking what changed before bed (include quick options such as force-stopping apps, toggling Wireless ADB, "
                    "Wi-Fi/router changes, Airplane/radio test, or no changes), plus a brief 2-sentence `findings_so_far` summary."
                )
                continue

            if (
                not active_preset_key
                and _is_historical_causality_question(last_user_text)
                and tool_calls_this_turn == 0
                and not force_finalize
                and not retried_missing_tools
            ):
                device_reports = db.get_all_reports_summary(device_key=dev_key)
                if len(device_reports) >= 2:
                    low_q = (last_user_text or "").lower()
                    if any(k in low_q for k in ("night", "overnight", "sleep", "standby", "idle")):
                        hist_scope = "night"
                    else:
                        hist_scope = scope if scope in ("night", "all") else "night"
                    retried_missing_tools = True
                    retry_directive_override = (
                        "\n\nDIRECTIVE: The user is asking a historical/causality question across bugreports. "
                        "Do NOT answer from memory or Brain summaries alone. First call "
                        f"`compare_with_previous_reports(count=12, scope='{hist_scope}')` "
                        "to inspect exact multi-report drain rates, Wi-Fi wakeup rates, OS build changes, multicast locks, "
                        "and exact config transitions in `[Historical Config & Build Transitions]` before attributing causality."
                    )
                    continue
            applied_memories = _apply_memory_updates(
                dev_key, report["id"], action_obj.get("memory_updates") or [], drift_info=drift_info, include_reverts=False
            )
            now_iso = db.utc_now_iso()
            for m in applied_memories:
                trace.append({
                    "type": "brain_update",
                    "memory_id": m.get("id"),
                    "category": m.get("category"),
                    "entity_key": m.get("entity_key"),
                    "summary": m.get("summary"),
                    "occurrence_count": m.get("occurrence_count", 1),
                    "provider": agent_cfg["provider"],
                    "model": model_id,
                    "created_at": now_iso,
                })
                yield _sse_line({
                    "type": "brain_update",
                    "session_id": session_id,
                    "memory": m,
                    "provider": agent_cfg["provider"],
                    "model": model_id,
                })
            turn_steps = _collect_and_mark_turn_steps(trace)
            messages = list((db.get_agent_session(session_id) or {}).get("messages") or [])
            msg_entry = {
                "role": "assistant",
                "type": "reply",
                "content": clean_msg,
                "provider": agent_cfg["provider"],
                "model": model_id,
                "steps": turn_steps,
                "created_at": now_iso,
                "compacted": False,
                "focus_report_id": report["id"],
                "focus_scope": scope,
            }
            messages.append(msg_entry)
            existing_mem = list((db.get_agent_session(session_id) or {}).get("memory_updates") or [])
            merged_mem = existing_mem + applied_memories
            updated_session = db.update_agent_session(
                session_id,
                status="completed",
                pending_questions=[],
                pending_tool_approval={},
                trace=trace,
                messages=messages,
                memory_updates=merged_mem,
                last_error={},
                context_stats=ctx_stats,
            )
            yield _sse_line({
                "type": "assistant_message",
                "session_id": session_id,
                "message": msg_entry,
                "provider": agent_cfg["provider"],
                "model": model_id,
                "memory_updates": applied_memories,
                "context_stats": ctx_stats,
                "session": updated_session,
            })
            return

        else:
            # Synthesize final or revised report
            if (
                request_new_report
                and tool_calls_this_turn == 0
                and not force_finalize
                and not retried_missing_tools
            ):
                has_focus_tool = any(
                    t.get("type") == "tool_result"
                    and not t.get("dedup")
                    and t.get("focus_report_id") == report["id"]
                    and t.get("focus_scope") == scope
                    for t in trace
                )
                device_reports = db.get_all_reports_summary(device_key=dev_key)
                has_archive = bool(report.get("archive_path"))
                if not has_focus_tool and (len(device_reports) >= 2 or has_archive):
                    retried_missing_tools = True
                    retry_directive_override = (
                        f"\n\nDIRECTIVE: Before synthesizing a Canvas report for Report #{report['id']} (scope='{scope}'), "
                        f"call at least one verification tool for this exact focus (such as `compare_with_previous_reports` with scope='{scope}', "
                        "`get_scope_telemetry`, `inspect_bugreport_service`, or `adb_inspect` if Live ADB is connected) so every metric and root cause is freshly verified."
                    )
                    continue

            raw_md = action_obj.get("report_markdown") or raw_resp
            protected_pkgs = agent_brain.get_protected_packages(dev_key)
            clean_md = parser.sanitize_ai_output(
                llm_manager.clean_latex_math(raw_md),
                report.get("summary_text", ""),
                config_snapshot=report.get("config_snapshot"),
                protected_packages=protected_pkgs,
            )
            heading_count = len(re.findall(r"(?m)^#{1,3}\s+", clean_md))
            has_action_plan = bool(
                re.search(r"(?im)^#{1,3}\s+.*(?:4\.|action\s+plan|trade-?offs|recommendations)", clean_md)
            )
            if not synthesis_retried and len(clean_md) >= 250 and (heading_count < 4 or not has_action_plan):
                synthesis_retried = True
                retry_directive_override = (
                    "\n\nDIRECTIVE: Your previous 'synthesize_report' output was incomplete (missing required sections). "
                    "Re-emit 'synthesize_report' with ALL 4 complete sections in 'report_markdown': "
                    "### 1. Executive Summary & Drain Profile, ### 2. Root-Cause Analysis & Telemetry Evidence, "
                    "### 3. Historical Comparison & Pinned Monitoring Rules, and ### 4. Prioritized Action Plan & Trade-Offs."
                )
                continue

            applied_memories = _apply_memory_updates(
                dev_key, report["id"], action_obj.get("memory_updates") or [], drift_info=drift_info, include_reverts=True
            )

            now_iso = db.utc_now_iso()
            for m in applied_memories:
                trace.append({
                    "type": "brain_update",
                    "memory_id": m.get("id"),
                    "category": m.get("category"),
                    "entity_key": m.get("entity_key"),
                    "summary": m.get("summary"),
                    "occurrence_count": m.get("occurrence_count", 1),
                    "provider": agent_cfg["provider"],
                    "model": model_id,
                    "created_at": now_iso,
                })
                yield _sse_line({
                    "type": "brain_update",
                    "session_id": session_id,
                    "memory": m,
                    "provider": agent_cfg["provider"],
                    "model": model_id,
                })
            tel_payload = telemetry_service.build_telemetry_payload(
                report, scope=scope, custom_start=custom_start, custom_end=custom_end
            )
            art_title = db.build_descriptive_artifact_title(
                scope=scope,
                kpis=tel_payload.get("kpis"),
                content_md=clean_md,
                mode="interactive",
                custom_headline=action_obj.get("report_title"),
            )
            artifact = db.create_report_artifact(
                report_id=report["id"],
                scope=scope,
                content_md=clean_md,
                mode="interactive",
                session_id=session_id,
                title=art_title,
                metadata={"qa_rounds": qa_rounds, "model": model_id, "provider": agent_cfg["provider"]},
            )
            trace_str = f"Interactive Investigation #{session_id} v{artifact['version']} ({qa_rounds} Q&A rounds, {len(applied_memories)} Brain updates)."
            db.update_report_analysis(
                report["id"],
                clean_md,
                trace_str,
                now_iso,
                scope=scope,
                meta={
                    "mode": "interactive",
                    "session_id": session_id,
                    "qa_rounds": qa_rounds,
                    "artifact_id": artifact["id"],
                    "version": artifact["version"],
                },
            )
            turn_steps = _collect_and_mark_turn_steps(trace)
            messages = list((db.get_agent_session(session_id) or {}).get("messages") or [])
            messages.append({
                "role": "assistant",
                "type": "artifact",
                "artifact_id": artifact["id"],
                "version": artifact["version"],
                "title": artifact["title"],
                "summary_snippet": artifact["summary_snippet"],
                "mode": "interactive",
                "provider": agent_cfg["provider"],
                "model": model_id,
                "steps": turn_steps,
                "created_at": artifact["created_at"],
                "compacted": False,
                "focus_report_id": report["id"],
                "focus_scope": scope,
            })
            existing_mem = list((db.get_agent_session(session_id) or {}).get("memory_updates") or [])
            merged_mem = existing_mem + applied_memories
            final_session = db.update_agent_session(
                session_id,
                status="completed",
                pending_questions=[],
                pending_tool_approval={},
                final_report_md=clean_md,
                hypotheses=[],
                trace=trace,
                messages=messages,
                memory_updates=merged_mem,
                last_error={},
                context_stats=ctx_stats,
            )
            yield _sse_line({
                "type": "completed",
                "session_id": session_id,
                "report_markdown": clean_md,
                "artifact": artifact,
                "provider": agent_cfg["provider"],
                "model": model_id,
                "memory_updates": applied_memories,
                "context_stats": ctx_stats,
                "session": final_session,
            })
            return


def start_investigation_stream(
    report_id: int,
    scope: str = "night",
    custom_start: Optional[str] = None,
    custom_end: Optional[str] = None,
    tool_policy_overrides: Optional[Dict[str, str]] = None,
    agent_provider: Optional[str] = None,
    agent_model: Optional[str] = None,
    compactor_provider: Optional[str] = None,
    compactor_model: Optional[str] = None,
) -> Generator[str, None, None]:
    report = db.get_report_by_id(report_id)
    if not report:
        yield _sse_line({"type": "error", "message": "Report not found."})
        return

    cfg = llm_manager.get_role_config(
        role="agent",
        provider_override=(agent_provider or "").strip() or None,
        model_override=(agent_model or "").strip() or None,
    )
    comp_cfg = llm_manager.get_role_config(
        role="compactor",
        provider_override=(compactor_provider or "").strip() or None,
        model_override=(compactor_model or "").strip() or None,
    )
    merged_policies = agent_tools.get_saved_tool_policies()
    if tool_policy_overrides:
        for k, v in tool_policy_overrides.items():
            if k in agent_tools.TOOL_REGISTRY and v in ("auto", "ask", "disabled"):
                merged_policies[k] = v

    session = db.create_agent_session(
        report_id=report_id,
        scope=scope,
        custom_start=custom_start,
        custom_end=custom_end,
        provider_used=cfg["provider"],
        model_used=cfg["model"],
        tool_policies=merged_policies,
        compactor_provider_used=comp_cfg["provider"],
        compactor_model_used=comp_cfg["model"],
        device_key=agent_brain.normalize_device_key(report.get("device_info", "")),
    )
    yield _sse_line({
        "type": "session_created",
        "session_id": session["id"],
        "provider": cfg["provider"],
        "model": cfg["model"],
        "compactor_provider": comp_cfg["provider"],
        "compactor_model": comp_cfg["model"],
    })
    try:
        yield from _run_agent_loop_stream(session["id"], report)
    except Exception as e:
        err_detail = _persist_session_error(session["id"], e)
        yield _sse_line({"type": "error", "message": str(e), "detail": err_detail})


def submit_answers_stream(
    session_id: int,
    answers: List[Dict[str, Any]],
    force_finalize: bool = False,
) -> Generator[str, None, None]:
    session = db.get_agent_session(session_id)
    if not session:
        yield _sse_line({"type": "error", "message": "Agent session not found."})
        return
    report = db.get_report_by_id(session["report_id"])
    if not report:
        yield _sse_line({"type": "error", "message": "Report not found."})
        return

    pending_q = {q.get("id"): q.get("question") for q in (session.get("pending_questions") or [])}
    enriched_answers = []
    for a in answers or []:
        qid = a.get("question_id", "")
        enriched_answers.append({
            "question_id": qid,
            "question": pending_q.get(qid, a.get("question", qid)),
            "answer": a.get("answer", ""),
            "notes": a.get("notes", ""),
        })

    trace = list(session.get("trace") or [])
    turn_steps = _collect_and_mark_turn_steps(trace)
    qa_history = list(session.get("qa_history") or [])
    if enriched_answers:
        qa_history.append({
            "round": len(qa_history) + 1,
            "answers": enriched_answers,
            "steps": turn_steps,
            "compacted": False,
        })

    db.update_agent_session(session_id, status="investigating", qa_history=qa_history, trace=trace, pending_questions=[], last_error={})
    try:
        yield from _run_agent_loop_stream(session_id, report, force_finalize=force_finalize)
    except Exception as e:
        err_detail = _persist_session_error(session_id, e)
        yield _sse_line({"type": "error", "message": str(e), "detail": err_detail})


def retry_session_stream(
    session_id: int,
    agent_provider: Optional[str] = None,
    agent_model: Optional[str] = None,
    compactor_provider: Optional[str] = None,
    compactor_model: Optional[str] = None,
    force_finalize: bool = False,
) -> Generator[str, None, None]:
    session = db.get_agent_session(session_id)
    if not session:
        yield _sse_line({"type": "error", "message": "Agent session not found."})
        return
    report = db.get_report_by_id(session["report_id"])
    if not report:
        yield _sse_line({"type": "error", "message": "Report not found."})
        return

    if any(x is not None for x in (agent_provider, agent_model, compactor_provider, compactor_model)):
        mod_res = update_session_models(
            session_id,
            agent_provider=agent_provider,
            agent_model=agent_model,
            compactor_provider=compactor_provider,
            compactor_model=compactor_model,
        )
        session = mod_res["session"]

    agent_cfg = _resolve_session_role_config(session, role="agent")
    db.update_agent_session(session_id, status="investigating", last_error={})
    conv_mode = bool(session.get("final_report_md"))
    yield _sse_line({
        "type": "step",
        "message": "Retrying from saved investigation state...",
        "provider": agent_cfg["provider"],
        "model": agent_cfg["model"],
    })
    try:
        yield from _run_agent_loop_stream(
            session_id,
            report,
            force_finalize=force_finalize,
            conversation_mode=conv_mode,
        )
    except Exception as e:
        err_detail = _persist_session_error(session_id, e)
        yield _sse_line({"type": "error", "message": str(e), "detail": err_detail})


def send_followup_message_stream(
    session_id: int,
    message: str,
    request_new_report: bool = False,
    scope: Optional[str] = None,
    custom_start: Optional[str] = None,
    custom_end: Optional[str] = None,
) -> Generator[str, None, None]:
    session = db.get_agent_session(session_id)
    if not session:
        yield _sse_line({"type": "error", "message": "Agent session not found."})
        return
    report = db.get_report_by_id(session["report_id"])
    if not report:
        yield _sse_line({"type": "error", "message": "Report not found."})
        return

    clean_text = (message or "").strip()
    if not clean_text:
        yield _sse_line({"type": "error", "message": "Message cannot be empty."})
        return

    messages = list(session.get("messages") or [])
    eff_scope = scope or session.get("scope") or "night"
    messages.append({
        "role": "user",
        "type": "message",
        "content": clean_text,
        "created_at": db.utc_now_iso(),
        "compacted": False,
        "focus_report_id": report["id"],
        "focus_scope": eff_scope,
    })
    upd_kwargs: Dict[str, Any] = {"status": "investigating", "messages": messages, "last_error": {}}
    custom_bounds_changed = (
        eff_scope == "custom"
        and (custom_start != session.get("custom_start") or custom_end != session.get("custom_end"))
    )
    if scope or custom_bounds_changed:
        upd_kwargs["scope"] = eff_scope
        upd_kwargs["custom_start"] = custom_start
        upd_kwargs["custom_end"] = custom_end
    if custom_bounds_changed:
        stale_trace = list(session.get("trace") or [])
        changed_trace = False
        for t in stale_trace:
            if t.get("type") == "tool_result" and not t.get("compacted") and t.get("tool") in (
                "get_scope_telemetry",
                "compare_with_previous_reports",
            ):
                t["compacted"] = True
                changed_trace = True
        if changed_trace:
            upd_kwargs["trace"] = stale_trace
        focus_marker = {
            "role": "system",
            "type": "focus_switch",
            "report_id": report["id"],
            "report_name": report.get("custom_name") or report.get("filename") or f"Report #{report['id']}",
            "scope": eff_scope,
            "custom_start": custom_start,
            "custom_end": custom_end,
            "created_at": db.utc_now_iso(),
            "compacted": False,
        }
        messages.insert(-1, focus_marker)
        upd_kwargs["messages"] = messages
    db.update_agent_session(session_id, **upd_kwargs)
    try:
        yield from _run_agent_loop_stream(
            session_id,
            report,
            conversation_mode=True,
            request_new_report=request_new_report,
        )
    except Exception as e:
        err_detail = _persist_session_error(session_id, e)
        yield _sse_line({"type": "error", "message": str(e), "detail": err_detail})


def approve_tool_stream(session_id: int, decision: str) -> Generator[str, None, None]:
    session = db.get_agent_session(session_id)
    if not session:
        yield _sse_line({"type": "error", "message": "Agent session not found."})
        return
    report = db.get_report_by_id(session["report_id"])
    if not report:
        yield _sse_line({"type": "error", "message": "Report not found."})
        return

    pending = session.get("pending_tool_approval") or {}
    t_name = pending.get("tool", "")
    t_args = pending.get("args") or {}

    if decision in ("allow_session", "always_allow") and t_name in agent_tools.TOOL_REGISTRY:
        sess_pol = dict(session.get("tool_policies") or {})
        sess_pol[t_name] = "session_auto"
        db.update_agent_session(session_id, tool_policies=sess_pol)
        if decision == "always_allow":
            saved = agent_tools.get_saved_tool_policies()
            saved[t_name] = "auto"
            db.set_setting("agent_tool_policies", json.dumps(saved))

    conv_mode = bool(session.get("final_report_md"))
    turn_allowed = {t_name} if decision == "allow_once" and t_name else None

    if decision == "deny":
        trace = list(session.get("trace") or [])
        trace.append({
            "type": "tool_result",
            "tool": t_name,
            "args": t_args,
            "output": f"User denied permission to run '{t_name}'. Proceed without calling this tool.",
            "compacted": False,
        })
        db.update_agent_session(session_id, status="investigating", pending_tool_approval={}, trace=trace, last_error={})
        try:
            yield from _run_agent_loop_stream(session_id, report, conversation_mode=conv_mode)
        except Exception as e:
            err_detail = _persist_session_error(session_id, e)
            yield _sse_line({"type": "error", "message": str(e), "detail": err_detail})
        return

    # allow_once, allow_session, or always_allow
    try:
        yield from _run_agent_loop_stream(
            session_id,
            report,
            resume_approved_tool=pending,
            conversation_mode=conv_mode,
            turn_allowed_tools=turn_allowed,
        )
    except Exception as e:
        err_detail = _persist_session_error(session_id, e)
        yield _sse_line({"type": "error", "message": str(e), "detail": err_detail})


_ADVISOR_PRESETS = {
    "audit_device": (
        "Run a holistic Device Advisor Audit across the latest bugreport (both daytime idle and overnight standby) plus multi-day history. "
        "Do NOT emit `synthesize_report` yet. First call `compare_with_previous_reports` (and `get_scope_telemetry(scope='night')` when overnight context is relevant, "
        "or `adb_inspect` once if Live ADB is Connected, e.g. `dumpsys wifi` with `filter_regex='Multicast|mInIdleMode|StaFrequency'`). "
        "IF an `UNEXPLAINED CONTEXT GAP` is flagged AND the user has NOT already provided context: emit `ask_user` with ONE sharp multiple-choice question "
        "(`allow_free_text: true`) asking what changed before bed/during this cycle, with a brief 2-sentence `findings_so_far`, BEFORE finalizing conclusions or offering Save Dossier. "
        "OTHERWISE (user already supplied context OR no unexplained gap exists): ground your response in the `DETERMINISTIC FORENSIC OPPORTUNITY LEDGER` "
        "in the Executive Digest and reply via `reply_user` with a crisp, non-repetitive **Proactive Device Brief** covering: "
        "(1) **Progress & Floor Status** (cite concrete prior-report drain rates returned by `compare_with_previous_reports`, honor any `Same-Cycle Carry-Over Check` so yesterday's carry-over wakelocks/mAh are never misattributed to today, plus exact `Temporal Wake Pattern` burst windows vs quiet baseline and Companion Night rate vs Physical Standby Floor), "
        "(2) **New / Unaddressed Culprits** (lead with `Verified Actionable ADB Targets` AND `Verified Non-ADB Settings / Usage Levers`; "
        "if `Optimization Verdict [BASELINE_OPTIMAL_STOP]` appears, explicitly state no high-yield ADB culprits remain; never promote `Cached-Only Radio Tail` apps ahead of active wakelock/multicast culprits, and never repeat `Already Fully Restricted` apps or `LOW_YIELD` broadcast/router actions), "
        "(3) **Ready-to-Apply Action Checklist** (if `BASELINE_OPTIMAL_STOP`, advise **no further ADB commands needed**; otherwise give exact Settings paths + verified missing `adb shell` commands, or offer approval-gated `adb_execute` if Live ADB is Connected), and "
        "(4) **Next Step** (click **Save Dossier** in the composer to save the holistic Optimization Dossier, apply a fix, or stop tweaking if already near the physical floor)."
    ),
    "save_dossier": (
        "Verify multi-day trends (`compare_with_previous_reports`) if not yet fetched for this bugreport, "
        "then synthesize a complete 4-section holistic **Device Optimization Dossier** (`scope='all'`, covering daytime idle + overnight standby + multi-day trend + verified action checklist) "
        "strictly grounded in the `DETERMINISTIC FORENSIC OPPORTUNITY LEDGER`, active Brain rules, and any live ADB findings. "
        "Respect `Same-Cycle Carry-Over Check` and `Optimization Verdict [BASELINE_OPTIMAL_STOP]` when present, "
        "Section 1 (`Executive Summary`) MUST state both the Full-Timeline rate and the Companion Night overnight rate (overall and screen-off) and explicitly flag any overnight regression (`>= 1.5%/hr` or `>= 1.5x` recent baseline nights) instead of minimizing it, "
        "Section 2 MUST include `Temporal Wake Pattern` burst segmentation and `Verified Non-ADB Settings / Usage Levers`, and Section 3 (`Historical Comparison & Pinned Monitoring Rules`) MUST cite concrete multi-day numbers from `compare_with_previous_reports` (at least 2 prior reports when available)."
    ),
    "investigate": (
        "Run a live interactive forensic investigation for the currently focused bugreport and time window. "
        "Do NOT emit `synthesize_report` yet. First call `compare_with_previous_reports` (and `get_scope_telemetry` / "
        "`inspect_bugreport_service` if raw archive is available). If Live ADB is Connected, ALSO call `adb_inspect` once "
        "(e.g. `dumpsys wifi` with `filter_regex='Multicast|mInIdleMode|StaFrequency'` or `dumpsys deviceidle`) to cross-check "
        "live device state against the bugreport. "
        "If an unexplained >35% drain swing, radio change, or open hypothesis appears, use `ask_user` (1-2 sharp multiple-choice questions). "
        "If a controllable isolation test is needed, log/score it via `manage_experiment`. Otherwise reply via `reply_user` with crisp, "
        "evidence-backed findings and a clear **Next Step** recommendation."
    ),
    "live_adb_probe": (
        "Live ADB probe requested: call `adb_inspect` on the connected device to inspect live `dumpsys wifi`, `dumpsys deviceidle`, "
        "`dumpsys power`, or `cmd appops` relevant to the currently focused bugreport. Compare the live device state against the bugreport "
        "config snapshot to spot any OS reverts or active locks, and reply concisely via `reply_user` (proposing an approval-gated `adb_execute` "
        "remediation only if safe and warranted, plus a clear **Next Step**)."
    ),
    "propose_experiment": (
        "Review recent multi-night trends (`compare_with_previous_reports`) and existing experiments, then propose and record ONE concrete, "
        "testable overnight isolation experiment (such as Airplane Mode ON + Wi-Fi ON vs Normal) using `manage_experiment(action='propose')`. "
        "Explain the hypothesis, exact setup steps, and success criteria via `reply_user`."
    ),
    "review_one_shot": (
        "Read the latest One-Shot diagnostic report(s) for the current focus using `inspect_saved_diagnoses`, "
        "cross-check every claim against raw telemetry/config/dumpsys, and highlight anything missed, overstated, or confirmed via `reply_user` "
        "(ending with a clear **Next Step**)."
    ),
    "evaluate_experiments": (
        "Review all active and proposed experiments for this device against the currently focused bugreport. "
        "Score active experiments (`passed`, `partial`, or `failed`) using `manage_experiment`, and propose the next experiment via `reply_user`."
    ),
    "write_report": (
        "Verify the exact active scope metrics using tools (`compare_with_previous_reports` / `get_scope_telemetry`) if not yet fetched for this focus, "
        "then synthesize a complete 4-section Canvas diagnostic report for the currently focused bugreport and scope, "
        "incorporating our investigation findings, One-Shot verification, and active Brain rules."
    ),
}

_SCOPE_DISPLAY_NAMES = {
    "all": "Full Timeline",
    "night": "Night Drain",
    "screen_off": "Screen-Off Window",
    "custom": "Custom Window",
}


def _format_preset_display_label(preset_key: str, report: Dict[str, Any], scope: str) -> str:
    rep_label = (report.get("custom_name") or report.get("filename") or f"Report #{report['id']}").strip()
    scope_label = _SCOPE_DISPLAY_NAMES.get(scope, scope)
    mapping = {
        "audit_device": f"Audit Device: {rep_label} (#{report['id']}) · Holistic",
        "save_dossier": f"Save Optimization Dossier: {rep_label} (#{report['id']})",
        "investigate": f"Investigate: {rep_label} (#{report['id']}) · {scope_label}",
        "live_adb_probe": f"Live ADB Probe: {rep_label} (#{report['id']})",
        "propose_experiment": f"Propose Experiment based on {rep_label} (#{report['id']})",
        "review_one_shot": f"Verify One-Shot Report: {rep_label} (#{report['id']}) · {scope_label}",
        "evaluate_experiments": f"Evaluate Experiments against {rep_label} (#{report['id']})",
        "write_report": f"Write Canvas Report: {rep_label} (#{report['id']}) · {scope_label}",
    }
    return mapping.get(preset_key, "")


def switch_session_focus(
    session_id: int,
    report_id: int,
    scope: str = "night",
    custom_start: Optional[str] = None,
    custom_end: Optional[str] = None,
) -> Dict[str, Any]:
    """Update a continuous device session's active (report_id, scope) focus and auto-compact stale report tools."""
    session = db.get_agent_session(session_id)
    if not session:
        raise ValueError("Agent session not found.")
    target_report = db.get_report_by_id(report_id)
    if not target_report:
        raise ValueError(f"Report #{report_id} not found.")

    sess_dk = (session.get("device_key") or "").strip()
    rep_dk = agent_brain.normalize_device_key(target_report.get("device_info", ""))
    if sess_dk and sess_dk != rep_dk:
        raise ValueError(f"Device mismatch: session belongs to '{sess_dk}', report belongs to '{rep_dk}'.")

    norm_scope = (scope or "night").strip().lower()
    if norm_scope not in ("all", "night", "screen_off", "custom"):
        norm_scope = "night"

    prev_rid = session.get("report_id")
    prev_scope = session.get("scope")
    report_changed = prev_rid != report_id
    scope_changed = prev_scope != norm_scope or (norm_scope == "custom" and (
        session.get("custom_start") != custom_start or session.get("custom_end") != custom_end
    ))

    if not report_changed and not scope_changed:
        return {"session": normalize_legacy_session_turns(session), "compacted": False}

    # Auto-compact prior-report tool outputs when switching to a different bugreport
    compacted_flag = False
    if report_changed:
        uncomp_tools = [
            t for t in (session.get("trace") or [])
            if t.get("type") == "tool_result" and not t.get("compacted")
        ]
        usage_pct = float((session.get("context_stats") or {}).get("usage_pct_of_budget") or 0.0)
        if len(uncomp_tools) >= 2 or usage_pct >= 35.0:
            try:
                comp_res = compact_session_context(session_id, keep_recent_messages=3, exclude_current_turn=False)
                compacted_flag = bool(comp_res.get("compacted"))
                session = db.get_agent_session(session_id)
            except Exception:
                pass

    messages = list(session.get("messages") or [])
    focus_marker = {
        "role": "system",
        "type": "focus_switch",
        "report_id": report_id,
        "report_name": target_report.get("custom_name") or target_report.get("filename") or f"Report #{report_id}",
        "scope": norm_scope,
        "custom_start": custom_start if norm_scope == "custom" else None,
        "custom_end": custom_end if norm_scope == "custom" else None,
        "created_at": db.utc_now_iso(),
        "compacted": False,
    }
    if messages and messages[-1].get("type") == "focus_switch":
        messages[-1] = focus_marker
    else:
        messages.append(focus_marker)

    upd_focus_kwargs: Dict[str, Any] = {}
    if scope_changed and norm_scope == "custom":
        updated_trace = list(session.get("trace") or [])
        trace_changed = False
        for t in updated_trace:
            if t.get("type") == "tool_result" and not t.get("compacted") and t.get("tool") in (
                "get_scope_telemetry",
                "compare_with_previous_reports",
            ):
                t["compacted"] = True
                trace_changed = True
        if trace_changed:
            upd_focus_kwargs["trace"] = updated_trace

    updated = db.update_agent_session(
        session_id,
        device_key=rep_dk,
        report_id=report_id,
        scope=norm_scope,
        custom_start=custom_start,
        custom_end=custom_end,
        messages=messages,
        **upd_focus_kwargs,
    )
    return {"session": normalize_legacy_session_turns(updated), "compacted": compacted_flag}


def start_or_continue_device_advisor_stream(
    device_key: str,
    report_id: int,
    scope: str = "night",
    custom_start: Optional[str] = None,
    custom_end: Optional[str] = None,
    message: Optional[str] = None,
    action_preset: Optional[str] = None,
    request_new_report: bool = False,
    tool_policy_overrides: Optional[Dict[str, str]] = None,
    agent_provider: Optional[str] = None,
    agent_model: Optional[str] = None,
    compactor_provider: Optional[str] = None,
    compactor_model: Optional[str] = None,
) -> Generator[str, None, None]:
    """Continue or initialize the single continuous Forensic Advisor thread for a device."""
    report = db.get_report_by_id(report_id)
    if not report:
        yield _sse_line({"type": "error", "message": f"Report #{report_id} not found."})
        return

    rep_dk = agent_brain.normalize_device_key(report.get("device_info", ""))
    eff_dk = (device_key or "").strip() or rep_dk
    if eff_dk != rep_dk:
        yield _sse_line({"type": "error", "message": f"Report #{report_id} belongs to '{rep_dk}', not '{eff_dk}'."})
        return

    norm_scope = (scope or "night").strip().lower()
    if norm_scope not in ("all", "night", "screen_off", "custom"):
        norm_scope = "night"

    session = db.get_active_device_agent_session(eff_dk)
    created_new = False
    if not session:
        cfg = llm_manager.get_role_config(
            role="agent",
            provider_override=(agent_provider or "").strip() or None,
            model_override=(agent_model or "").strip() or None,
        )
        comp_cfg = llm_manager.get_role_config(
            role="compactor",
            provider_override=(compactor_provider or "").strip() or None,
            model_override=(compactor_model or "").strip() or None,
        )
        merged_policies = agent_tools.get_saved_tool_policies()
        if tool_policy_overrides:
            for k, v in tool_policy_overrides.items():
                if k in agent_tools.TOOL_REGISTRY and v in ("auto", "ask", "disabled"):
                    merged_policies[k] = v
        session = db.create_agent_session(
            report_id=report_id,
            scope=norm_scope,
            custom_start=custom_start,
            custom_end=custom_end,
            provider_used=cfg["provider"],
            model_used=cfg["model"],
            tool_policies=merged_policies,
            compactor_provider_used=comp_cfg["provider"],
            compactor_model_used=comp_cfg["model"],
            device_key=eff_dk,
        )
        created_new = True
        yield _sse_line({
            "type": "session_created",
            "session_id": session["id"],
            "provider": cfg["provider"],
            "model": cfg["model"],
            "compactor_provider": comp_cfg["provider"],
            "compactor_model": comp_cfg["model"],
        })
    else:
        if any(x is not None for x in (agent_provider, agent_model, compactor_provider, compactor_model)):
            try:
                update_session_models(
                    session["id"],
                    agent_provider=agent_provider,
                    agent_model=agent_model,
                    compactor_provider=compactor_provider,
                    compactor_model=compactor_model,
                )
            except Exception:
                pass
        sw = switch_session_focus(
            session["id"],
            report_id=report_id,
            scope=norm_scope,
            custom_start=custom_start,
            custom_end=custom_end,
        )
        session = sw["session"]
        if sw.get("compacted"):
            yield _sse_line({
                "type": "context_compacted",
                "before": 0,
                "after": 0,
                "context_stats": session.get("context_stats") or {},
            })

    preset_key = (action_preset or "").strip().lower()
    if preset_key in ("write_report", "save_dossier"):
        request_new_report = True
    raw_msg_text = (message or "").strip()
    if raw_msg_text:
        clean_text = raw_msg_text
    elif preset_key in _ADVISOR_PRESETS:
        clean_text = _format_preset_display_label(preset_key, report, norm_scope)
    else:
        clean_text = ""

    if clean_text:
        messages = list((db.get_agent_session(session["id"]) or {}).get("messages") or [])
        user_msg: Dict[str, Any] = {
            "role": "user",
            "type": "message",
            "content": clean_text,
            "created_at": db.utc_now_iso(),
            "compacted": False,
            "focus_report_id": report["id"],
            "focus_scope": scope,
        }
        if preset_key in _ADVISOR_PRESETS:
            user_msg["preset"] = preset_key
        user_msg["has_user_note"] = bool(raw_msg_text)
        messages.append(user_msg)
        db.update_agent_session(session["id"], status="investigating", messages=messages, last_error={})
    elif created_new:
        db.update_agent_session(session["id"], status="investigating", last_error={})

    conv_mode = (not request_new_report) and bool(clean_text or not created_new)
    try:
        yield from _run_agent_loop_stream(
            session["id"],
            report,
            conversation_mode=conv_mode,
            request_new_report=request_new_report,
        )
    except Exception as e:
        err_detail = _persist_session_error(session["id"], e)
        yield _sse_line({"type": "error", "message": str(e), "detail": err_detail})
