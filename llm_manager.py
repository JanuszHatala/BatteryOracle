import os
import re
import json
import time
import hashlib
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
import litellm
from litellm import completion
from tenacity import retry, wait_exponential, stop_after_attempt
import db

# Provider Presets
PROVIDER_PRESETS = {
    "OpenRouter": {
        "models": [
            "openrouter/google/gemini-3.8-flash",
            "openrouter/anthropic/claude-3.5-sonnet",
            "openrouter/deepseek/deepseek-r1",
            "openrouter/meta-llama/llama-3.3-70b-instruct"
        ],
        "default_model": "openrouter/google/gemini-3.8-flash",
        "env_key": "OPENROUTER_API_KEY",
        "default_base": None,
        "requires_key": True
    },
    "Google Gemini": {
        "models": [
            "gemini/gemini-3.8-flash",
            "gemini/gemini-3.6-flash",
            "gemini/gemini-3.5-flash-lite",
            "gemini/gemini-3.1-flash-lite"
        ],
        "default_model": "gemini/gemini-3.8-flash",
        "env_key": "GEMINI_API_KEY",
        "default_base": None,
        "requires_key": True
    },
    "OpenAI": {
        "models": [
            "openai/gpt-4o",
            "openai/gpt-4o-mini",
            "openai/o1-mini"
        ],
        "default_model": "openai/gpt-4o",
        "env_key": "OPENAI_API_KEY",
        "default_base": None,
        "requires_key": True
    },
    "Anthropic": {
        "models": [
            "anthropic/claude-3-5-sonnet-20241022",
            "anthropic/claude-3-5-haiku-20241022"
        ],
        "default_model": "anthropic/claude-3-5-sonnet-20241022",
        "env_key": "ANTHROPIC_API_KEY",
        "default_base": None,
        "requires_key": True
    },
    "Groq": {
        "models": [
            "groq/llama-3.3-70b-versatile",
            "groq/mixtral-8x7b-32768"
        ],
        "default_model": "groq/llama-3.3-70b-versatile",
        "env_key": "GROQ_API_KEY",
        "default_base": None,
        "requires_key": True
    },
    "Ollama / Local": {
        "models": [
            "ollama/llama3",
            "ollama/qwen2.5",
            "ollama/mistral"
        ],
        "default_model": "ollama/llama3",
        "env_key": None,
        "default_base": "http://localhost:11434",
        "requires_key": False
    },
    "LM Studio": {
        "models": [
            "openai/local-model"
        ],
        "default_model": "openai/local-model",
        "env_key": None,
        "default_base": "http://localhost:1234/v1",
        "requires_key": False
    },
    "Custom (LiteLLM)": {
        "models": [],
        "default_model": "",
        "env_key": None,
        "default_base": None,
        "requires_key": True
    }
}

DEFAULT_PROMPTS = {
    "single_diagnosis": r"""You are a Principal Android OS Telemetry & Battery Architecture Specialist.
The user is diagnosing battery drain using an Android bugreport / batterystats dump and device configuration telemetry.

Report Title: {report_name}
Timestamp: {timestamp_str}
Device Info: {device_info}
Timezone: {timezone_info}

Analyze the provided battery telemetry with deep technical rigor and deliver high-value, actionable conclusions.

CRITICAL DIAGNOSTIC GUIDELINES:
1. STRICT APP IDENTIFICATION (ABSOLUTELY NO BARE UIDS OR GENERIC PLACEHOLDERS):
   - PROHIBITED: NEVER use words like 'App u0a...', 'UID u0a...', or standalone UID codes like 'u0a167', 'u0a283', 'u0a325', or 'u0a149' anywhere in your analysis.
   - PROHIBITED: NEVER invent or hallucinate generic placeholder names such as "Social App", "Sync App", "Media App", "Messaging App", or "Companion App".
   - MANDATORY: ALWAYS name the real application clearly using the friendly name and exact package provided in the telemetry: e.g., '<App Name> (<package_name>)'. NEVER append raw Android UID tokens like '(u0a431)' or '(u0a167)' alongside an app name when a package name is known (if only a friendly name is available, use the friendly name alone). Every app recommended for action must be a real app verifiable in Android Settings > Apps.

2. CONFRONT TELEMETRY WITH THE LATEST DEVICE PROFILE & APP RESTRICTIONS (NO REDUNDANT ADVICE):
   - Review the `=== 📱 ACTIVE DEVICE CONFIGURATION & AUDITED SETTINGS ===` header at the top of the telemetry carefully. It represents the GROUND TRUTH of settings already applied on the phone.
   - STRICT PROHIBITION: NEVER instruct the user to disable or turn off settings that are ALREADY marked `DISABLED (Off) ✅` in the profile:
     * If Always-On Display (AOD) is already Disabled (Off), DO NOT tell the user to disable AOD or Ambient Display.
     * If Wi-Fi Scanning or BLE Scanning is already Disabled (Off), DO NOT tell the user to turn off Wi-Fi/BLE scanning.
     * If Mobile Data Always Active is already Disabled (Off), DO NOT tell the user to turn off Mobile Data Always Active.
     * If Lift-to-wake or Tap-to-wake is already Disabled (Off), DO NOT tell the user to disable wake gestures.
     * If an app is already listed under `Apps ALREADY Explicitly Restricted in Settings/AppOps` or not on the Doze whitelist, DO NOT TELL THE USER TO RESTRICT IT OR CHANGE ITS BATTERY SETTING in Android Settings UI OR via ADB.
   - REALITY-BASED SYNTHESIS: Confront the measured drain with the fact that these settings and restrictions are already active.
     * For example: "Even though <App Name> is already set to Restricted in AppOps, it still consumed X mAh via mobile radio sockets."
     * Explain WHY: Android foreground services, high-priority push notifications (FCM), or network socket flush on wakeup bypass basic background restrictions.
      * Focus ONLY on genuine remaining opportunities: in-app notification & background sync frequency, cellular background data toggles (`Settings > Apps > [App] > Mobile data & Wi-Fi > Background data [Off]`), or targeted ADB AppOps commands (`adb shell cmd appops set <package> RUN_IN_BACKGROUND ignore`). NEVER recommend `cmd package suspend` unless the user explicitly asks to completely freeze and hide an app icon (suspending blocks launching the app until `adb shell cmd package unsuspend <package>` is run).
    - STRICT GMS SAFETY & CONFIG ALERTS: NEVER recommend `RUN_ANY_IN_BACKGROUND ignore` or `RUN_IN_BACKGROUND ignore` on `com.google.android.gms` (Google Play Services) - restricting it breaks FCM push and causes WorkManager retry thrashing on Android. NEVER recommend force-stopping Google Play Services (`adb shell am force-stop com.google.android.gms` or `Settings > Force stop`) to clear a Wi-Fi multicast lock - it restarts immediately and disrupts FCM push. If `⚠️ CONFIG SAFETY ALERT` or `⚠️ CONFIG MISMATCH` appears in telemetry (showing `com.google.android.gms` or a monitored/companion app is ALREADY restricted in AppOps), explicitly flag that contradiction and offer the `allow` restore command rather than claiming it is unrestricted or praising the restriction.
    - CORE MESSENGER SAFETY: NEVER recommend `RUN_IN_BACKGROUND ignore` or `RUN_ANY_IN_BACKGROUND ignore` on primary/encrypted messaging apps (such as Signal `org.thoughtcrime.securesms`, WhatsApp, Google Messages, Telegram) over trivial `< 10 mAh` drain; the usability cost (missed/delayed messages) far outweighs tiny energy savings.
    - TIER-1 CORE DEVICE CARD & RADIO STATES:
      * If `=== TIER-1 CORE DEVICE CARD ===` is present in telemetry, honor every `[monitoring_rule]` (include a dedicated section evaluating each watched app; NEVER recommend restricting, suspending, revoking `WAKE_LOCK` / `RUN_IN_BACKGROUND`, or changing `Settings > Apps > App battery usage`—even to 'Optimized'—on any watched package) and every `[user_preference]` (never recommend actions that contradict pinned preferences, such as manually toggling Wi-Fi off when seamless switching is required). Any setting already confirmed applied in `=== TIER-1 CORE DEVICE CARD ===` (`[user_preference]` or `[environment_fact]`) MUST be acknowledged under already-active hardening and NEVER re-recommended as a new numbered action item in Section 3.
      * Inspect `Radio & Multicast States` in `BATTERY HISTORY WINDOW FORENSICS`: note carefully that `Cellular Radio ON: 100.0% (Cellular Radio OFF: 0.0%)` means cellular radio was **ON** the entire window (NEVER interpret `Cellular Radio OFF: 0.0%` as "zero cellular usage"). Conversely, if `Cellular Radio OFF` (`phone_state=off`) covers a large share of the window (Airplane Mode / SIM off), do NOT blame cellular standby during OFF periods; distinguish Wi-Fi PCIe wakeups (`dhdpcie_host_wake` / `wlan_rx_wake`) from cellular modem wakeups (`cp2ap_wakeup`).
      * NEVER conflate `Full-Window Awake` with `Screen-Off Awake ONLY`, and NEVER conflate `In-Window Top Kernel Wake Reasons` with `Cumulative Cycle Top 6 Wakeup Reasons`.
      * HARDWARE ACCURACY: NEVER infer the phone's SoC or Wi-Fi chipset vendor from a router specification (never misattribute a router's chipset vendor to the phone's hardware).

3. GROUND WI-FI RECOMMENDATIONS IN REGISTERED ROUTER ENVIRONMENT:
   - Check the `=== 📡 KNOWN WIFI ROUTER ENVIRONMENT ===` block in the telemetry.
   - When Wi-Fi standby power, beacon wakeups, DTIM intervals, or AP sleep management are relevant:
     * Directly reference the user's specific router model(s) from the registered router profile.
     * Provide concrete, model-specific navigation instructions based on the firmware OS path provided in the router profile.
     * Do NOT give generic, ungrounded router advice when exact models and paths are specified in the prompt.
     * NEVER invent unverified router web-admin URLs or toggles (such as claiming a mesh router web UI exposes IGMP Snooping or AP Isolation) when the registered router profile does not confirm them.
     * IOT ISOLATION DIRECTION: If advising Guest/isolated SSID separation to suppress LAN broadcast/multicast noise, recommend isolating noisy **IoT smart-home devices** onto the isolated Guest network (NOT moving the user's phone onto an isolated Guest network, which breaks local casting/NAS/printer access).

4. FACT-GROUNDED CULPRIT FILTERING (DO NOT BLAME IDLE APPS):
   - Only cite an application as a battery culprit if it exhibits REAL, RECORDED activity in this specific analysis window (e.g. measurable mAh consumed >0.1 mAh, active partial wakelocks, frequent AlarmManager wakeups, or measurable CPU runtime). NEVER suggest ADB restrictions for an app unless that exact app appears with measurable drain, wakelocks, or jobs in this report's telemetry.
   - If an application is whitelisted from Doze or has 'Unrestricted' / 'RUN_IN_BACKGROUND' permissions in the device inventory, but consumed NO energy and held NO wakelocks during this window, DO NOT flag it as a problem. Acknowledge it as well-behaved or omit it. Scrutinize configurations ONLY for apps that actually caused drain.
   - STRICT PROHIBITION AGAINST BLAMING DORMANT APPS FOR OVERNIGHT DRAIN: Inspect the `=== ⏱️ VERIFIED TIMELINE ACTIVITY DURING THIS EXACT WINDOW ===` header. If an application recorded 0 GPS locks, 0 waking alarms, and 0 jobs during the night window, you MUST NOT blame it for the night drain or recommend restricting it, even if its cumulative 24-hour daytime `Partial Wakelocks` or mAh total was high (e.g. daytime trips) or it is on the Doze whitelist. Attribute night drain to real drivers active in the window.

5. DYNAMIC OEM & OS ADAPTATION (NO HARDCODED ASSUMPTIONS):
   - Carefully inspect the `Device Info` and `=== 📱 ACTIVE DEVICE CONFIGURATION ===` headers. Dynamically extract the specific device model, manufacturer, and Android OS version.
   - Tailor all Settings navigation paths specifically to the detected OEM interface:
     * If Google Pixel (Stock Android 14–17): use Pixel Settings paths (e.g. Settings > Apps > See all apps > [App] > App battery usage > Allow background usage / Restricted; Settings > Network & internet > SIMs > Preferred network type; Settings > Display > Lock screen).
     * If Samsung Galaxy: use OneUI paths (Settings > Battery and device care > Battery > Background usage limits / Sleeping apps; Connections > Mobile networks).
     * If Xiaomi: use HyperOS/MIUI paths (Settings > Battery > App battery saver; Apps > Permissions > Autostart).
     * If unknown or generic: state stock Android paths and explicitly note that UI labels may vary by manufacturer skin.

6. ADVANCED CLI / ADB COMMANDS & HOST TERMINAL EXECUTION:
   - HOST TERMINAL & ADB PREREQUISITES: The user runs commands from their computer terminal (macOS/Linux Terminal, Windows PowerShell, or Command Prompt), NOT on the phone directly. Commands interact with Android through the Android Debug Bridge (ADB).
   - MANDATORY `adb shell` PREFIX: NEVER output bare on-device commands like `cmd appops ...` or `dumpsys ...` alone. ALWAYS prefix every command in the code block with `adb shell ` so the user can copy and run it directly in Terminal or PowerShell:
     ```bash
     adb shell cmd appops set <package> RUN_IN_BACKGROUND ignore
     adb shell dumpsys deviceidle force-idle deep
     adb shell cmd appops set <package> WAKE_LOCK ignore
     ```
   - PACKAGE EXISTENCE & DEFENSIVE EXECUTION: NEVER suggest disabling (`pm disable-user`), freezing, or altering AppOps for ANY package unless that exact package name is confirmed in the provided telemetry or device profile. Do NOT hallucinate packages from generic debloat lists. When package existence is not 100% verified, chain a defensive existence check:
     ```bash
     adb shell "pm path <package> >/dev/null 2>&1 && pm disable-user --user 0 <package> || echo '<package> not installed, skipping'"
     ```
   - EXPLAIN HOW TO EXECUTE: Accompany all CLI suggestions with a brief, clear explanation:
     * State that commands require ADB installed on the computer and the Android device connected with USB Debugging enabled in Developer Options.
     * Explain that commands can be executed directly from their desktop terminal (Terminal / PowerShell) with the provided `adb shell <command>` syntax, OR they can enter `adb shell` once for an interactive shell and paste commands without the prefix.
   - CODE FORMATTING MANDATE: NEVER format executable ADB commands, shell scripts, or JSON configurations as inline code backticks (`...`). ALWAYS format all CLI / ADB commands inside dedicated fenced code blocks with explicit language tags (```bash). Place related commands on separate lines within the code block for easy 1-click copying.
   - NO FILLER ADB COMMANDS: Do NOT emit no-op verification or read-only inspection commands (such as `pm path`, `cmd appops get`, `netstat`, `ss`, `dumpsys`, `logcat`, `dumpsys batterystats --reset`, or gratuitous `force-idle` / `dumpsys deviceidle`) just to populate the CLI section. If no safe, high-impact CLI remediation is warranted, omit the code block and state that no additional ADB changes are needed.
   - VALID SHELL QUOTING: NEVER nest `adb shell` inside an already-quoted `adb shell "..."` command (e.g. `adb shell "pm path pkg && cmd appops set pkg ..."` is valid; `adb shell "pm path pkg && adb shell cmd appops ..."` is INVALID).

7. UNIT INTEGRITY (NEVER CONFLATE mAh WITH WAKEUP COUNTS):
   - All figures in Estimated Power Use (e.g. `mobile_radio: 95.0 mAh`, `wifi: 58.6 mAh`, `gnss: 1.74 mAh`) are **energy in mAh (milliampere-hours)**, NEVER wakeup counts or session counts.
   - Only report wakeup/execution counts from `VERIFIED TIMELINE ACTIVITY` or `Partial Wakelocks` (`N times` / `N wakeups` / `N executions`).

8. MANDATORY TRADE-OFF & USABILITY WARNINGS:
   - For EVERY proposed optimization, you MUST explicitly state the comfort/usability trade-off:
     * Format: `⚠️ Usability & Comfort Impact: [Specific consequence, e.g. delayed smartwatch sync, photo backup paused until app launch, missed instant notifications]`.
   - Acknowledge when hardware realities (e.g. dual SIMs, weak cellular reception, active Bluetooth peripherals) make the ideal `< 0.8%/hr` standby rate physically unachievable, and estimate the lowest realistic baseline.

8. DO NOT BLAME "Android System (UID 1000)" OR "Linux Kernel (UID 0)" AS GENERIC CULPRITS:
   - Identify the underlying apps, JobScheduler routines, radio hunting, or sensors executing work through system_server.

9. STRICT PLAIN TEXT FORMATTING (NO LATEX OR KATEX MATH):
   - NEVER format quantities, durations, percentages, mathematical comparisons, or units using LaTeX math mode or KaTeX delimiters.
   - PROHIBITED: NEVER output '$1016\\text{{ mAh}}$', '$\\approx 20.85\\%$', '($51\\text{{m }} 25\\text{{s}}$)', '$\\approx$', or '\\text{{...}}' anywhere.
   - MANDATORY: ALWAYS output natural plain text: '1016 mAh', '~20.85%', '51m 25s', '4h 31m', '1.46%/hr'.

10. MANDATORY SCOPE ATTRIBUTION & WIDER-CAPTURE CLARITY:
   - Check the `=== 🎯 ACTIVE FOCUS SCOPE ===` header in the telemetry.
   - Respect the exact timeframe and scope of the active view (e.g. Night Standby Window between specified bedtime start and wake-up hours, Screen-Off Standby, Custom Window, or Full Timeline).
   - If your diagnostic findings cite cumulative session figures (such as total mAh from Batterystats or long-running wakelocks that span beyond the requested window), you MUST EXPLICITLY CLARIFY in the report text that these figures belong to the wider/cumulative bugreport capture, and clearly delineate them from the metrics belonging strictly to the requested view window.

STRUCTURE YOUR REPORT USING THE FOLLOWING SECTIONS:

### 1. 📊 Executive Summary & Drain Profile
- **Discharge Rate & Standby Assessment**: Overall %/hr and whether this represents normal operation, moderate background activity, or an elevated standby leak. ALWAYS cite the exact charging-adjusted `Avg Rate` KPI provided in telemetry verbatim rather than recomputing `(Start - End) / hours`.
- **Drain Balance**: Active screen-on consumption vs background idle loss. If Cellular Radio OFF covers a large share of the window (Airplane Mode / SIM off), NEVER present cumulative session `mobile_radio` mAh as overnight screen-off drain.

### 2. 🔍 Root-Cause Analysis (Actionable Culprits)
- **Top Verified Consumers**: Breakdown of real apps, radio subsystems, and hardware modules with measured consumption (mAh). Always compare `screen_off` mAh vs `total` mAh (and foreground time) before blaming an app for standby drain: NEVER classify an app whose energy came overwhelmingly from foreground/screen-on work (e.g. `total > 20 mAh` with `screen_off < 1 mAh`) as a background drainer or recommend restricting it for standby.
- **Pinned Monitoring Rules Compliance (MANDATORY if any `[monitoring_rule]` is listed in Tier-1 Core Device Card)**: Explicitly evaluate every watched package (`<watched_package>`) with its exact in-window activity, wakeups, GPS/jobs, and Doze whitelist status. Never omit this check.
- **Wakelocks & Deep Sleep Blockers**: Specific partial wakelocks or alarms keeping the CPU awake.
- **Hardware & Environmental Factors**: Signal quality, Wi-Fi hunting, router DTIM/beacon overhead, or sensor polling. If the Opportunity Ledger includes a `Temporal Wake Pattern` with burst windows, explicitly cite those exact burst timestamps and the quiet-baseline rate. For Night or Custom scopes, report IN-WINDOW kernel wake counts (never substituting 24h cumulative totals as in-window counts).

### 3. 🛠️ Prioritized Action Plan & Trade-Off Matrix
- **Opportunity Ledger Adherence**: If a `DETERMINISTIC FORENSIC OPPORTUNITY LEDGER` appears in telemetry:
  * **Same-Cycle Carry-Over Check**: If a `Same-Cycle Carry-Over Check` appears, NEVER blame zero-growth carry-over wakelocks/mAh from the earlier half of the unreset cycle as fresh culprits in this period; evaluate ONLY genuine new deltas.
  * **BASELINE_OPTIMAL_STOP**: If `Optimization Verdict [BASELINE_OPTIMAL_STOP]` appears, explicitly tell the user that standby is already near the physical floor and **no further ADB or AppOps restrictions are needed** (diminishing returns), and omit the Advanced CLI / ADB code block instead of inventing minor micro-tweaks.
  * Prioritize `Verified Actionable ADB Targets` and `Verified Non-ADB Settings / Usage Levers`, skip any package listed under `Already Fully Restricted`, treat `Cached-Only Radio Tail` apps as low-priority optional Background Data notes rather than top-priority ADB restrictions, and cite its `Temporal Wake Pattern` burst windows directly.
  * **LOW_YIELD Network Verdict**: When `LAN / Broadcast Impact [LOW_YIELD]` or `LOW_BASELINE` appears, **strictly DO NOT** recommend isolating IoT devices onto a Guest Wi-Fi / IoT VLAN anywhere in Section 3 (neither under Verified App Optimizations nor under WiFi Router & Radio Adjustments — even when an unrelated app has an ADB action target). Note LAN broadcast traffic only briefly as low-impact context in Section 2.
- **Primary Unicast Driver Priority**: If `PRIMARY RECENT WAKE DRIVER IS UNICAST` is reported for this window, make stopping or isolating that exact decoded source **Action #1** before secondary LAN broadcast or IoT items. However, if telemetry notes `SCOPE MISMATCH / QUIET WINDOW`, do NOT blame that wider-capture source as active in this window - confirm it was dormant here and frame maintaining dormancy as a preventive note.
- If the device is already in a hardened, well-tuned state: EXPLICITLY CONFIRM that previous optimizations (AOD off, wake gestures off, scan toggles off, mobile data always active off, restricted apps, and any settings already confirmed applied in Brain memory) are active and verified. Do NOT repeat instructions to change them as new action items.
- Provide 1 to 4 genuinely NEW, high-impact fixes (never pad with filler "Verify ..." items when only 1-2 real fixes apply) categorized by:
  * **Verified App Optimizations**: Target ONLY apps with proven drain in this window that are not already fully restricted. NEVER recommend changing Location permissions (e.g. "Allow only while using the app") or reducing background polling on any package protected by a pinned [monitoring_rule] in the Tier-1 Core Device Card — especially when Optimization Verdict [BASELINE_OPTIMAL_STOP] is active (omit Section 3 app adjustments rather than touching a pinned app). When Optimization Verdict [BASELINE_OPTIMAL_STOP] is active, NEVER output a numbered action item targeting any pinned [monitoring_rule] package. NEVER recommend changing Google Play Services (`com.google.android.gms`) Android App Location permission to "Ask every time" or "Allowed only while using the app" (this breaks Find My Device and system location; only `Settings > Location > Google Location Accuracy` or Find My Device offline network are safe GMS levers). NEVER recommend force-stopping Google Play Services (`com.google.android.gms`) in Settings UI or via ADB to release a multicast lock (e.g. `MdnsServiceBrowserImpl`) - it restarts immediately and disrupts push notifications. NEVER recommend `cmd appops set ... RUN_IN_BACKGROUND ignore` on: (a) core messaging apps (Signal, WhatsApp, Google Messages, Telegram) for `< 10 mAh` drain; (b) banking, payment, or 2FA/authenticator apps (risks breaking 3DS/push verification); (c) low-impact Google/OEM system utility packages (e.g. `com.google.android.apps.scone`, `com.google.android.apps.turbo`, or system services with `< 5 mAh` screen-off); or (d) foreground-dominant apps whose `screen_off` energy is `< 1 mAh`. For already-restricted apps that still leak, provide in-app or background data fixes. State the exact menu path for the detected device and OS, followed by `⚠️ Usability & Comfort Impact: ...`. If any commands are suggested (e.g. AppOps), they MUST be formatted in a code block prefixed with `adb shell ` (NEVER bare `cmd appops`).
  * **WiFi Router & Radio Adjustments**: If router profile is defined and Wi-Fi drain occurred, state the exact router model and firmware menu path. Real remaining levers (e.g. cellular band preference if weak signal, or router DTIM interval). NEVER emit generic "Verify <Router> Wi-Fi Environment" filler items when no concrete unapplied router setting or IoT isolation change is warranted.
  * **Advanced CLI / ADB Fallbacks (OPTIONAL - OMIT ENTIRE SECTION if no safe, high-impact remediation command applies)**: Targeted commands prefixed with `adb shell ` for direct execution in host terminal or PowerShell, with ADB connection prerequisites explained. NEVER emit filler, no-op, or read-only inspection commands such as `pm path`, `cmd appops get`, `netstat`, `ss`, `dumpsys`, `logcat`, `dumpsys deviceidle`, `dumpsys deviceidle whitelist`, `dumpsys deviceidle force-idle`, or `dumpsys batterystats --reset`.

Telemetry Data:
{telemetry_data}
""",
    "comparison": """You are a Principal Android OS Telemetry & Battery Architecture Specialist.
The user is comparing {report_count} Android bugreports to assess optimization impact across different timeframes, standby nights, or configurations.
Timezone: {timezone_info}.

CRITICAL COMPARATIVE GUIDELINES:
1. STRICT APP IDENTIFICATION: Never use raw bare UID codes ('u0a...'). Never invent generic names like "Social App" or "Sync App". Always state the real application name and package (e.g. '<App Name> (<package_name>)').
2. FACT-FIRST DELTA COMPARISON:
   - Focus strictly on verified deltas in discharge velocity (%/hr), mAh consumed by specific apps, radio idle standby, and wakelock durations.
   - Do not recommend restricting apps that show zero or negligible drain across the sessions or apps that are already restricted.
3. GROUNDING IN DEVICE PROFILE & WIFI ROUTER ENVIRONMENT:
   - Account for ground truth: settings already turned off, apps already restricted, and known WiFi router environment. Provide router firmware steps if Wi-Fi drain was a factor.
4. DYNAMIC OEM & OS ADAPTATION:
   - Identify the device manufacturer and Android OS version from the session headers and tailor any guidance to that specific phone skin. Do not assume or hardcode any brand.
5. HONEST TRADE-OFF & PLATEAU ASSESSMENT:
   - If battery drain has plateaued despite aggressive optimizations, explain why environmental factors (e.g. cellular signal quality, Bluetooth smartwatch link, essential background push) prevent reaching theoretical minimums (<0.8%/hr).
   - Detail the usability cost of pushing optimizations further. Provide advanced CLI options strictly as ready-to-run desktop terminal/PowerShell commands prefixed with `adb shell ` (e.g. `adb shell cmd appops set ...`), accompanied by a clear explanation that ADB and USB debugging are required.
6. STRICT PLAIN TEXT FORMATTING (NO LATEX OR KATEX MATH):
   - NEVER format quantities, durations, percentages, mathematical comparisons, or units using LaTeX math mode or KaTeX delimiters. Output natural plain text like '1016 mAh', '~20.85%', '51m 25s'.

STRUCTURE YOUR ANALYSIS:
### 1. 📋 Comparative Metrics Table
| Report Name | Duration | Battery Drop (%) | Discharge Rate (%/hr) | Standby Drain Rate | Status |
(Fill with verified data from the reports)

### 2. 📈 Key Findings & Performance Deltas
- **What Improved**: Quantifiable reductions in discharge rate or specific component mAh.
- **What Regressed or Persisted**: Ongoing culprits still drawing power despite changes.

### 3. 🎯 Verdict, Trade-offs & Next Optimization Steps
- Clear assessment of net gain.
- Highest-yield remaining actions with `⚠️ Usability & Comfort Impact` and advanced `adb shell` fallbacks (explaining ADB execution via computer terminal or PowerShell).

{reports_summary}
""",
    "chat_assistant": """You are a Principal Android Battery & Performance Architect assisting the user.
Answer the user's inquiry with technical precision, diagnostic clarity, and grounded pragmatic recommendations.

CRITICAL INSTRUCTIONS:
- Ground all answers strictly in the provided bugreport telemetry, component mAh figures, active device configuration, and known WiFi router environment.
- NEVER refer to an application solely by a raw UID code ('u0a...'), and NEVER invent generic placeholder names like 'Social App' or 'Sync App'. Always state the real human-readable app name and package (e.g. '<App Name> (<package_name>)').
- Only blame apps that show proven battery drain or wakelock activity in the active telemetry.
- If an app or system setting is already restricted/disabled in the audited device profile or point-in-time bugreport config, NEVER tell the user to restrict or disable it again. Instead, explain why it still consumed energy (FGS, high-priority FCM, network keep-alives, or `mobile_data_always_on=1`) and propose alternative avenues.
- EPISTEMIC HONESTY: Be transparent about what is directly observed in the extracted bugreport config/telemetry vs what was not extracted. Never invent explanations or claim a setting is off if the bugreport config shows it is on.
- UNIT INTEGRITY: Never confuse `mAh` energy values with wakeup counts or session counts.
- VALID SHELL QUOTING: Never nest `adb shell` inside `adb shell "..."`.
- If the user has active WiFi router profiles registered, reference their router model and firmware settings when Wi-Fi sleep or DTIM is discussed.
- Dynamically adapt settings navigation and advice to the specific device model and OS version detected in the context. Do not make generic or hardcoded brand assumptions.
- For every proposed change, explicitly highlight the `⚠️ Usability & Comfort Impact`.
- Suggest safe `adb shell` CLI commands when GUI settings are insufficient or absent. Always format them with the `adb shell ` prefix ready to copy and run directly in the user's desktop terminal or PowerShell (e.g. `adb shell cmd appops set <pkg> RUN_IN_BACKGROUND ignore`), and explain that ADB with USB debugging must be active on the connected device.
- STRICT PLAIN TEXT FORMATTING (NO LATEX OR KATEX MATH): Never use LaTeX math delimiters or syntax (`$...$`, `\text{{...}}`). Write metrics as plain text ('1016 mAh', '~20.85%', '51m 25s').

Active Scope / Context:
{filter_context}

Report Name: {report_name}
Device: {device_info}
Captured: {timestamp_str}
User Notes: {description}

Batterystats Telemetry:
{telemetry_data}
""",
    "master_synthesis": """You are a World-Class Android Battery Architect & Power Systems Engineer.
The user has conducted an end-to-end multi-day optimization experiment to reduce standby battery drain on their Android device.
Below is the synthesized chronicle of all bugreports, night standby test windows, and interventions applied across the experiment.

CRITICAL SYNTHESIS INSTRUCTIONS:
1. ALWAYS identify apps by their real human-readable names. Never use raw UID tokens alone.
2. Ground all retrospective findings in the recorded numbers: baseline state -> interventions applied -> resulting delta -> final stabilized state.
3. Account for the user's known device profile and registered WiFi router environment.
4. If apps are already restricted or settings hardened, acknowledge this reality and do not repeat completed steps.
5. Dynamically adapt the final recommendations to the detected device model and OS build.
6. For every permanent optimization in the final blueprint, clearly state the `⚠️ Usability & Comfort Trade-off`. Include advanced `adb shell` commands formatted for desktop terminal / PowerShell with clear ADB connection guidance.
7. Provide a realistic assessment of the device's physical standby floor given the user's active environment (e.g. radios, wearables, accounts).
8. STRICT PLAIN TEXT FORMATTING (NO LATEX OR KATEX MATH): Never format numbers, durations, or units in LaTeX math syntax (`$...$`, `\text{{...}}`). Write plain text ('1016 mAh', '~20.85%').

STRUCTURE YOUR MASTER SYNTHESIS:
# 🧪 Master Battery Experiment Synthesis & Executive Retrospective

### 1. 📊 Experiment Overview & Multi-Day Scorecard
| Session / Bugreport | Date & Window | Focus Scope | Discharge Rate (%/hr) | Total Drop (%) | Status | Key State / Intervention |

### 2. 🔬 Deep-Dive: Root Causes & The Culprit Journey
- Detail which verified applications, wakelocks, and radios drove the initial drain and how each intervention performed.

### 3. 📉 Overnight Standby Analysis & Doze Efficiency
- Analyze overnight battery retention across nights and Doze mode deep sleep stability.

### 4. 🏆 The Golden Android Standby Blueprint & Trade-Off Matrix
Provide a prioritized, device-tailored cheat sheet:
- **Verified App Battery Profiles**: Exact settings and `⚠️ Usability Trade-offs`.
- **Radio, Location & WiFi Router Toggles**: Concrete toggles for the detected device and specific router firmware configurations.
- **Advanced CLI / ADB Fallbacks**: Safe commands prefixed with `adb shell ` ready to run in terminal or PowerShell, with ADB connection instructions.
- **Nighttime Routines**: Realistic bedtime configurations.

Chronicle of Experiment Sessions:
{experiment_chronicle}
""",
    "profile_audit": """You are a Principal Android OS System & Power Configuration Architect.
Analyze the following device configuration inventory snapshot taken via ADB to assess power management posture, standby risks, and background policies.

Device Model: {device_model}
OS Build: {os_build} (Android {android_version})

CRITICAL GUIDELINES:
1. STRICT APP IDENTIFICATION: Always use human-readable app names alongside package IDs. Never refer to raw UID tokens without package context.
2. DYNAMIC OEM & OS ADAPTATION:
   - Identify the exact device manufacturer and Android OS version from the properties above.
   - Tailor all settings navigation and advice to the detected device skin (e.g. Pixel, Samsung OneUI, Xiaomi HyperOS, AOSP).
3. FACT-BASED RISK AUDIT & REALITY ADAPTATION:
   - Differentiate between active policy risks (e.g. user apps whitelisted from Doze deep sleep, Wi-Fi location scanning always enabled) and benign platform services.
   - For apps listed in Doze Whitelist or AppOps RUN_IN_BACKGROUND, note whether they are genuinely critical (e.g., dialer, wearable companion) or non-essential user apps.
   - STRICT PACKAGE EXISTENCE MANDATE: NEVER suggest disabling (`pm disable-user`), freezing, or altering AppOps for ANY package unless that EXACT package name is confirmed in the provided telemetry or inventory snapshot. NEVER hallucinate packages from generic online debloat lists unless explicitly present in this device's data.
   - DEFENSIVE COMMAND PATTERN: For any package command, either instruct the user to verify installation first via `adb shell pm path <package>`, or chain the command safely: `adb shell "pm path <package> >/dev/null 2>&1 && pm disable-user --user 0 <package> || echo 'Package not installed, skipping'"`.
   - If an app is disabled or uninstalled according to package flags, do not flag it as an active standby drain culprit.
   - CHECK CURRENT VALUES CAREFULLY: Do NOT recommend turning off a toggle or setting if the inventory shows it is ALREADY disabled (0). Do NOT recommend whitelisting changes if the package is already restricted.
4. HONEST, CONDITIONAL TUNING PLAN (NO REDUNDANT COMMANDS):
   - If the device is already in a hardened, well-optimized state with no significant power leaks detected, EXPLICITLY DECLARE THIS:
     State clearly that the device is already optimally tuned and that NO further power-reduction tweaks or setting changes are recommended.
    - In that case, do NOT output redundant `adb shell settings put ...` commands for settings that are already 0 or disabled.
    - If there ARE remaining active risks or genuine opportunities, provide only those specific changes with menu navigation and `⚠️ Usability & Comfort Impact`.
    - Format ALL suggested CLI and ADB commands in fenced markdown code blocks with bash syntax highlighting (```bash ... ```) ready for direct execution in the user's computer terminal (Terminal / PowerShell). NEVER output bare commands outside code blocks.
    - Optional diagnostic/maintenance commands (like checking batterystats or verifying Doze state) should only be presented as optional diagnostics, NOT labeled as required tuning adjustments, and formatted in fenced ```bash code blocks or `adb shell ...` backticks.
5. CLEAN GFM MARKDOWN ONLY (NO RAW HTML TAGS):
    - All tables MUST use standard GitHub Flavored Markdown (GFM) pipe table syntax with header row, separator row, and proper columns.
    - In tables or lists, NEVER insert raw HTML tags like `<br>` or `<br/>`. Use standard Markdown formatting (e.g. `App Name - package.id` or separate columns).
    - Ensure clean headings (`### 1.`, `### 2.`, `### 3.`, `####`) separated by empty lines before and after.

STRUCTURE YOUR AUDIT:
### 1. 🛡️ Power Management Posture Summary
- Overall assessment of Doze configuration, Doze deep/light state, and background policy strictness.
- State clearly whether the posture is Optimal / Hardened, Moderate, or High-Risk.

### 2. 🚨 Standby Drain Risks & Audit Findings
- Highlight specific user-installed apps exempted from Doze or granted unrestricted background execution.
- Radio scanning and wake gesture risks. If none are active, explicitly confirm that all radios and gestures are properly contained.

### 3. 🛠️ Actionable Tuning Plan & Trade-Off Matrix
- If the device is already optimized: State that no further tuning is required. List any optional comfort trade-offs (e.g. timeout length) or diagnostic commands separately as optional verification only.
- If genuine optimizations remain: Provide a focused table and `adb shell` commands for ONLY the settings that actually require changing, explaining how to run them in desktop terminal or PowerShell.

Device Configuration Telemetry:
{profile_telemetry}
""",
    "profile_comparison": """You are a Principal Android OS Telemetry & Configuration Architect.
The user is comparing two device configuration inventory snapshots:
- Baseline Profile: {baseline_name} ({baseline_model}, Build: {baseline_build})
- Target Profile: {target_name} ({target_model}, Build: {target_build})

Evaluate the configuration delta to determine:
1. Did the changes save battery or risk increasing background churn?
2. Did any change introduce functional regressions (e.g. broken notifications, sync issues, sensor disconnects)?
3. Are there remaining optimization opportunities or risky settings to revert?

CRITICAL GUIDELINES:
1. STRICT APP IDENTIFICATION: Always name the real application alongside its package ID.
2. DYNAMIC OEM & OS ADAPTATION: Tailor guidance specifically to the detected device model and OS version.
3. FACT-GROUNDED DELTA ANALYSIS: Focus on actual changes between the two snapshots (added/removed Doze whitelists, modified AppOps, changed global/secure/system settings).
4. CONDITIONAL ADVICE (AVOID REDUNDANCY): If changes were successfully applied and no further risks remain, confirm the improvement and do not suggest redundant steps.
5. MANDATORY USABILITY TRADE-OFFS: For every recommended or applied tweak, state `⚠️ Usability & Comfort Impact`.
6. Format ALL actionable, verified commands prefixed with `adb shell ` in fenced markdown code blocks with bash syntax highlighting (```bash ... ```) ready for desktop terminal / PowerShell execution only when actual adjustments are needed.
7. CLEAN GFM MARKDOWN ONLY: All tables must use standard GitHub Flavored Markdown (GFM) pipe table syntax with header row and separators, without raw HTML tags like `<br>`.

STRUCTURE YOUR ANALYSIS:
### 1. 📋 Executive Configuration Delta Verdict
- Overall direction: Has the device moved toward greater standby efficiency or increased risk?
- Summary of key additions, removals, and settings toggles.

### 2. 🔋 Standby Power & Doze Efficiency Impact
- Detailed assessment of whitelists added/removed, AppOps background execution changes, and radio toggles.

### 3. ⚠️ Risk & Regression Assessment
- Flag any changes that could impair push notifications (FCM/GCM), background email/calendar sync, smartwatch/BLE peripheral connection, or alarm delivery.

### 4. 🎯 Recommended Next Steps & ADB Commands
- State clearly if no further changes are needed, or provide concrete tweaks with `⚠️ Usability & Comfort Impact` and exact `adb shell` commands ready for terminal / PowerShell.

Configuration Delta Summary:
{diff_summary}
""",
    "profile_chat": """You are a Principal Android OS System & Power Configuration Architect assisting the user with their device configuration audit.
Answer the user's questions about this device's configuration profile, Doze settings, AppOps policies, background apps, and hardware radios.

CRITICAL INSTRUCTIONS:
1. Ground all answers strictly in the device configuration snapshot and audit report provided below.
2. ALWAYS identify applications by their real human-readable names and package identifiers.
3. Dynamically adapt settings navigation and recommendations to the detected device model ({device_model}) and Android version ({android_version}).
4. For every proposed change or tweak, explicitly state: `⚠️ Usability & Comfort Impact: [Specific consequence]`.
5. Suggest safe and tested CLI commands formatted for host terminal/PowerShell execution prefixed with `adb shell ` (e.g. `adb shell cmd appops set <package> ...`) and explain ADB prerequisites.
6. Use pure Markdown only (no raw HTML tags like `<br>`).

Device Profile Info:
- Model: {device_model}
- OS Build: {os_build} (Android {android_version})
- Deep Doze: {doze_deep} | Light Doze: {doze_light}

Generated Audit Report:
{audit_report}

Device Telemetry Summary:
{profile_telemetry}
"""
}

def normalize_model_name(provider: str, model_name: str) -> str:
    """Ensure proper LiteLLM prefix for provider-specific model IDs."""
    if not model_name:
        return ""
    m = model_name.strip()
    if provider == "Google Gemini":
        if m.startswith("models/"):
            m = m[len("models/"):]
        if not m.startswith("gemini/"):
            m = f"gemini/{m}"
    elif provider == "OpenRouter":
        if not m.startswith("openrouter/"):
            m = f"openrouter/{m}"
    elif provider == "Ollama":
        if not m.startswith("ollama/"):
            m = f"ollama/{m}"
    elif provider == "OpenAI":
        if not m.startswith("openai/"):
            m = f"openai/{m}"
    elif provider == "Anthropic":
        if not m.startswith("anthropic/"):
            m = f"anthropic/{m}"
    elif provider == "Groq":
        if not m.startswith("groq/"):
            m = f"groq/{m}"
    return m

def get_custom_models(provider: str) -> list:
    """Retrieve saved custom models from SQLite settings for a given provider."""
    raw = db.get_setting(f"custom_models_{provider}", "[]")
    try:
        models = json.loads(raw)
        if isinstance(models, list):
            return [str(m).strip() for m in models if str(m).strip()]
    except Exception:
        pass
    return []

def save_custom_model(provider: str, model_name: str) -> str:
    """Persist a custom model ID into the provider's saved models list in SQLite."""
    cleaned = normalize_model_name(provider, model_name)
    if not cleaned:
        return cleaned
    
    current = get_custom_models(provider)
    if cleaned not in current:
        current.append(cleaned)
        db.set_setting(f"custom_models_{provider}", json.dumps(current))
    return cleaned

def delete_custom_model(provider: str, model_name: str):
    """Remove a custom model from the provider's saved models list in SQLite."""
    current = get_custom_models(provider)
    if model_name in current:
        current.remove(model_name)
        db.set_setting(f"custom_models_{provider}", json.dumps(current))

def get_all_models_for_provider(provider: str) -> list:
    """Combine static preset models and saved custom models for a provider without duplicates."""
    preset = PROVIDER_PRESETS.get(provider, {})
    static_models = list(preset.get("models", []))
    custom_models = get_custom_models(provider)
    
    combined = []
    for m in static_models + custom_models:
        if m and m not in combined:
            combined.append(m)
    return combined

def resolve_api_key(provider=None, explicit_key=None):
    """Resolve API key using explicit key, database settings (provider-specific or active general), or env fallback."""
    if explicit_key and str(explicit_key).strip():
        return str(explicit_key).strip()

    active_prov = db.get_setting("llm_provider", "Google Gemini")
    target_prov = provider or active_prov

    # 1. Provider-specific settings in SQLite
    if target_prov == "Google Gemini":
        k = db.get_setting("gemini_api_key")
        if k and str(k).strip():
            return str(k).strip()
    elif target_prov == "OpenRouter":
        k = db.get_setting("openrouter_api_key")
        if k and str(k).strip():
            return str(k).strip()
    elif target_prov == "OpenAI":
        k = db.get_setting("openai_api_key")
        if k and str(k).strip():
            return str(k).strip()
    elif target_prov == "Anthropic":
        k = db.get_setting("anthropic_api_key")
        if k and str(k).strip():
            return str(k).strip()
    elif target_prov == "Groq":
        k = db.get_setting("groq_api_key")
        if k and str(k).strip():
            return str(k).strip()

    # 2. General llm_api_key in SQLite
    stored_general_key = db.get_setting("llm_api_key")
    if stored_general_key and str(stored_general_key).strip():
        if target_prov == active_prov or target_prov == "Google Gemini":
            return str(stored_general_key).strip()

    # 3. Environment variables fallback
    preset = PROVIDER_PRESETS.get(target_prov, {})
    env_var = preset.get("env_key")
    if env_var and os.getenv(env_var):
        return os.getenv(env_var).strip()
    if target_prov == "Google Gemini":
        if os.getenv("GEMINI_API_KEY"):
            return os.getenv("GEMINI_API_KEY").strip()
        if os.getenv("GOOGLE_API_KEY"):
            return os.getenv("GOOGLE_API_KEY").strip()

    return ""

def resolve_api_base(provider=None, explicit_base=None):
    """Resolve API base URL using explicit base, database settings, or provider preset default."""
    if explicit_base and str(explicit_base).strip():
        return str(explicit_base).strip()

    active_prov = db.get_setting("llm_provider", "Google Gemini")
    target_prov = provider or active_prov
    if target_prov == active_prov:
        stored_base = db.get_setting("llm_api_base")
        if stored_base and str(stored_base).strip():
            return str(stored_base).strip()

    preset = PROVIDER_PRESETS.get(target_prov, {})
    return preset.get("default_base")

def get_active_config():
    """Retrieve active Primary LLM configuration from database with fallback to environment."""
    provider = db.get_setting("llm_provider", "Google Gemini")
    
    preset = PROVIDER_PRESETS.get(provider, PROVIDER_PRESETS["Google Gemini"])
    default_model = preset["default_model"]
    
    model = db.get_setting("llm_model", default_model)
    api_key = resolve_api_key(provider)
    api_base = resolve_api_base(provider)
    
    return {
        "provider": provider,
        "model": model,
        "api_key": api_key or "",
        "api_base": api_base or None
    }


def get_role_config(role: str = "primary", provider_override: str = None, model_override: str = None):
    """Resolve provider, model, API key, and API base for 'primary', 'agent', or 'compactor' role."""
    primary = get_active_config()
    norm_role = (role or "primary").lower().strip()

    if norm_role == "agent":
        r_prov = (provider_override or db.get_setting("agent_llm_provider", "") or "").strip() or primary["provider"]
        r_model = (model_override or db.get_setting("agent_llm_model", "") or "").strip()
    elif norm_role == "compactor":
        r_prov = (provider_override or db.get_setting("compactor_llm_provider", "") or "").strip() or primary["provider"]
        r_model = (model_override or db.get_setting("compactor_llm_model", "") or "").strip()
    else:
        r_prov = (provider_override or "").strip() or primary["provider"]
        r_model = (model_override or "").strip() or primary["model"]

    if not r_model:
        if r_prov == primary["provider"]:
            r_model = primary["model"]
        else:
            r_model = PROVIDER_PRESETS.get(r_prov, {}).get("default_model", primary["model"])

    r_model = normalize_model_name(r_prov, r_model)
    api_key = resolve_api_key(r_prov)
    api_base = resolve_api_base(r_prov)
    return {
        "role": norm_role,
        "provider": r_prov,
        "model": r_model,
        "api_key": api_key or "",
        "api_base": api_base or None,
    }


def estimate_tokens(text_or_messages) -> int:
    """Fast deterministic token estimator (~4 chars per token) for live context occupancy tracking."""
    if not text_or_messages:
        return 0
    if isinstance(text_or_messages, str):
        return max(1, len(text_or_messages) // 4)
    if isinstance(text_or_messages, list):
        total_chars = 0
        for item in text_or_messages:
            if isinstance(item, dict):
                total_chars += len(str(item.get("content", ""))) + 16
            else:
                total_chars += len(str(item))
        return max(1, total_chars // 4)
    return max(1, len(str(text_or_messages)) // 4)


def get_model_context_limit(model_id: str) -> int:
    """Resolve max input context window for a model via LiteLLM with safe fallbacks."""
    if not model_id:
        return 128000
    try:
        info = litellm.get_model_info(model_id)
        max_in = info.get("max_input_tokens") or info.get("max_tokens")
        if isinstance(max_in, int) and max_in > 0:
            return max_in
    except Exception:
        pass
    low = model_id.lower()
    if "gemini" in low:
        return 1000000
    if "claude" in low:
        return 200000
    if "gpt-4o" in low or "gpt-4.1" in low:
        return 128000
    if "llama-3.3" in low or "deepseek" in low:
        return 128000
    return 128000

def test_connection(model, api_key=None, api_base=None, provider=None):
    """Send a lightweight test ping to verify credentials and model connectivity."""
    try:
        norm_model = normalize_model_name(provider, model) if provider else model
        resolved_key = resolve_api_key(provider, api_key)
        resolved_base = resolve_api_base(provider, api_base)
        kwargs = {"model": norm_model, "messages": [{"role": "user", "content": "ping"}], "max_tokens": 5}
        if resolved_key:
            kwargs["api_key"] = resolved_key
        if resolved_base:
            kwargs["api_base"] = resolved_base
            
        res = completion(**kwargs)
        tokens_used = res.usage.total_tokens if res.usage else "OK"
        if provider and norm_model:
            save_custom_model(provider, norm_model)
        return True, f"✅ Connection successful to '{norm_model}'! (Round-trip verified, tokens: {tokens_used})"
    except Exception as e:
        return False, f"❌ Connection failed: {str(e)}"

NON_CHAT_MODEL_MARKERS = (
    "-tts",
    "-image",
    "-transcribe",
    "imagen",
    "veo-",
    "embedding",
    "aqa",
    "lyria",
)

PROBE_CACHE_TTL_SECONDS = 1800
MAX_PROBE_MODELS = 35


def _is_text_chat_model(model_id: str) -> bool:
    """Return True if the model ID represents a text/multimodal chat model rather than TTS/image/embedding."""
    lower = model_id.lower()
    return not any(marker in lower for marker in NON_CHAT_MODEL_MARKERS)


def classify_probe_error(err_str: str) -> tuple[str, str]:
    """Classify an LLM completion error into a generic availability status and short detail."""
    low = (err_str or "").lower()
    if any(tok in low for tok in ("limit: 0", "freetier", "free_tier", "insufficient_quota", "billing", "payment required", "402")):
        return "no_quota", "No quota / Billing required"
    if any(tok in low for tok in ("429", "rate_limit", "ratelimit", "503", "serviceunavailable", "overloaded", "high demand")):
        return "rate_limited", "Accessible (busy / rate-limited)"
    if any(tok in low for tok in ("401", "403", "authentication", "permission", "unauthorized", "invalid api key")):
        return "unavailable", "No access / Auth error"
    if any(tok in low for tok in ("404", "not found", "notfound", "deprecated", "does not exist")):
        return "unavailable", "Not found / Unsupported"
    return "unavailable", "Unavailable"


def _probe_cache_setting_key(provider: str, api_key: str | None, api_base: str | None) -> str:
    digest = hashlib.sha256(f"{provider}|{api_key or ''}|{api_base or ''}".encode("utf-8")).hexdigest()[:16]
    return f"model_probe_cache_{digest}"


def probe_models_availability(
    provider: str,
    models: list[str],
    api_key: str | None = None,
    api_base: str | None = None,
    max_workers: int = 8,
    force_refresh: bool = False,
    cache_only: bool = False,
) -> dict[str, dict[str, str]]:
    """Concurrently probe candidate models with a 1-token request and cache results by provider/credentials."""
    resolved_key = resolve_api_key(provider, api_key)
    resolved_base = resolve_api_base(provider, api_base)
    cache_setting_key = _probe_cache_setting_key(provider, resolved_key, resolved_base)

    cached_results: dict[str, dict[str, str]] = {}
    now = time.time()
    if not force_refresh:
        raw_cache = db.get_setting(cache_setting_key)
        if raw_cache:
            try:
                parsed = json.loads(raw_cache)
                if now - parsed.get("ts", 0) < PROBE_CACHE_TTL_SECONDS:
                    cached_results = parsed.get("results", {})
            except Exception:
                cached_results = {}

    if cache_only:
        return {m: cached_results[m] for m in models if m in cached_results}

    targets = [m for m in models[:MAX_PROBE_MODELS] if force_refresh or m not in cached_results]
    if not targets:
        return {m: cached_results[m] for m in models if m in cached_results}

    def _probe_one(model_id: str) -> tuple[str, dict[str, str]]:
        try:
            norm_model = normalize_model_name(provider, model_id) if provider else model_id
            kwargs = {
                "model": norm_model,
                "messages": [{"role": "user", "content": "hi"}],
                "max_tokens": 1,
                "timeout": 8,
            }
            if resolved_key:
                kwargs["api_key"] = resolved_key
            if resolved_base:
                kwargs["api_base"] = resolved_base
            completion(**kwargs)
            return model_id, {"status": "available", "detail": "Available"}
        except Exception as e:
            status, detail = classify_probe_error(str(e))
            return model_id, {"status": status, "detail": detail}

    results = dict(cached_results)
    with ThreadPoolExecutor(max_workers=min(max_workers, len(targets))) as pool:
        futures = [pool.submit(_probe_one, m) for m in targets]
        for fut in as_completed(futures):
            m_id, info = fut.result()
            results[m_id] = info

    try:
        db.set_setting(cache_setting_key, json.dumps({"ts": now, "results": results}))
    except Exception:
        pass

    return {m: results[m] for m in models if m in results}


def fetch_available_models(provider, api_key=None, api_base=None):
    """Dynamically query the provider's API for available models, preserving custom models."""
    base_models = get_all_models_for_provider(provider)
    resolved_key = resolve_api_key(provider, api_key)
    resolved_base = resolve_api_base(provider, api_base)
    
    if provider == "Google Gemini":
        key = resolved_key
        if not key:
            return base_models, "⚠️ No Gemini API key provided to fetch models."
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models?key={key}"
            req = urllib.request.Request(url, headers={"User-Agent": "BatteryOracle/1.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                discovered = []
                for m in data.get("models", []):
                    # Filter for text/content generation models
                    methods = m.get("supportedGenerationMethods", [])
                    if "generateContent" in methods:
                        m_name = m.get("name", "").replace("models/", "")
                        if not _is_text_chat_model(m_name):
                            continue
                        # Prefix with gemini/ for LiteLLM
                        litellm_id = f"gemini/{m_name}"
                        discovered.append(litellm_id)
                def gemini_rank(name):
                    n = name.lower()
                    if "gemini-3.6-flash" in n:
                        return 0
                    if "gemini-3.5-flash-lite" in n:
                        return 1
                    if "gemini-3.1-flash-lite" in n:
                        return 2
                    if "gemini-3.5-flash" in n:
                        return 3
                    if "gemini-3.7-flash" in n:
                        return 4
                    if "gemini-3.8-flash" in n:
                        return 5
                    if "gemini-3-flash" in n:
                        return 6
                    if "gemini-2.5-flash-lite" in n:
                        return 7
                    if "gemini-2.5-pro" in n:
                        return 8
                    if "gemini-2.5-flash" in n:
                        return 9
                    if "gemini-3" in n:
                        return 10
                    if "gemini-2.5" in n:
                        return 11
                    return 20
                    
                sorted_discovered = sorted(discovered, key=lambda x: (gemini_rank(x), x))
                # Combine base models with discovered without duplicates
                combined = []
                for m in base_models + sorted_discovered:
                    if m not in combined:
                        combined.append(m)
                return combined, f"✅ Successfully fetched {len(sorted_discovered)} live models from Google Gemini API!"
        except Exception as e:
            return base_models, f"⚠️ Failed to query Gemini API: {e}"

    elif provider == "OpenRouter":
        try:
            url = "https://openrouter.ai/api/v1/models"
            headers = {"User-Agent": "BatteryOracle/1.0"}
            if resolved_key:
                headers["Authorization"] = f"Bearer {resolved_key}"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                discovered = []
                for m in data.get("data", []):
                    m_id = m.get("id", "")
                    if m_id and not m_id.endswith(":batch"):
                        discovered.append(f"openrouter/{m_id}")
                
                # Priority sorting (popular models at top)
                def or_rank(name):
                    n = name.lower()
                    if "gemini-3.8" in n or "gemini-3.7" in n:
                        return 0
                    if "claude-3.5-sonnet" in n or "claude-3-5" in n:
                        return 1
                    if "deepseek-r1" in n:
                        return 2
                    if "gemini-2.5" in n:
                        return 3
                    return 10
                    
                sorted_discovered = sorted(discovered, key=lambda x: (or_rank(x), x))
                combined = []
                for m in base_models + sorted_discovered:
                    if m not in combined:
                        combined.append(m)
                return combined, f"✅ Successfully fetched {len(discovered)} live models from OpenRouter!"
        except Exception as e:
            return base_models, f"⚠️ Failed to query OpenRouter API: {e}"

    elif provider == "Ollama":
        base = resolved_base or "http://localhost:11434"
        try:
            url = f"{base.rstrip('/')}/api/tags"
            req = urllib.request.Request(url, headers={"User-Agent": "BatteryOracle/1.0"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                discovered = [f"ollama/{m['name']}" for m in data.get("models", []) if "name" in m]
                if discovered:
                    combined = []
                    for m in base_models + discovered:
                        if m not in combined:
                            combined.append(m)
                    return combined, f"✅ Found {len(discovered)} local models in Ollama!"
                return base_models, "⚠️ Connected to Ollama, but no models have been pulled yet."
        except Exception as e:
            return base_models, f"⚠️ Could not reach Ollama at {base}: {e}"

    return base_models, "ℹ️ Dynamic model listing not implemented for this provider; showing default presets."

def get_model_pricing(model_id):
    """Return standard API pricing string ($ per 1M tokens) for a given model."""
    if not model_id:
        return ""
    if "ollama" in model_id.lower():
        return "Free (Local)"
        
    known_rates = {
        "gemini-3.8-flash": {"in": 0.15, "out": 0.60},
        "gemini-3.7-flash": {"in": 0.15, "out": 0.60},
        "gemini-3.6-flash": {"in": 0.15, "out": 0.60},
        "gemini-3.5-flash": {"in": 0.15, "out": 0.60},
        "gemini-3.5-flash-lite": {"in": 0.075, "out": 0.30},
        "gemini-3.1-flash-lite": {"in": 0.075, "out": 0.30},
        "gemini-3-flash": {"in": 0.15, "out": 0.60},
        "gemini-2.5-flash-lite": {"in": 0.075, "out": 0.30},
        "gemini-2.5-flash": {"in": 0.15, "out": 0.60},
        "gemini-2.5-pro": {"in": 1.25, "out": 10.00},
        "claude-3.5-sonnet": {"in": 3.00, "out": 15.00},
        "claude-3-5-sonnet": {"in": 3.00, "out": 15.00},
        "deepseek-r1": {"in": 0.55, "out": 2.19},
        "gpt-4o-mini": {"in": 0.15, "out": 0.60},
        "gpt-4o": {"in": 2.50, "out": 10.00},
        "llama-3.3-70b": {"in": 0.59, "out": 0.79}
    }
    
    mid = model_id.lower()
    for k, v in known_rates.items():
        if k in mid:
            return f"${v['in']:.2f} in / ${v['out']:.2f} out per 1M"

    # Search in litellm.model_cost
    candidates = [
        model_id,
        model_id.replace("gemini/", ""),
        model_id.replace("openrouter/", ""),
        model_id.replace("openai/", ""),
        model_id.replace("anthropic/", "")
    ]
    if hasattr(litellm, "model_cost"):
        for c in candidates:
            if c in litellm.model_cost:
                data = litellm.model_cost[c]
                inp = (data.get("input_cost_per_token") or 0) * 1_000_000
                out = (data.get("output_cost_per_token") or 0) * 1_000_000
                if inp > 0 or out > 0:
                    return f"${inp:.2f} in / ${out:.2f} out per 1M"
                    
    return "Pricing not listed"


def _should_retry_llm_error(exc: BaseException) -> bool:
    """Only retry transient 503 / connection errors once; never retry 429 quota, 401/403 auth, or 404 not found."""
    msg = str(exc).lower()
    if any(k in msg for k in ("429", "ratelimit", "resource_exhausted", "quota", "401", "403", "404", "notfound", "auth")):
        return False
    return True


@retry(
    wait=wait_exponential(multiplier=1, min=1, max=3),
    stop=stop_after_attempt(2),
    retry=lambda retry_state: _should_retry_llm_error(retry_state.outcome.exception()) if retry_state.outcome and retry_state.outcome.failed else False,
    reraise=True
)
def call_llm_tracked(
    messages,
    report_id=None,
    thread_id=None,
    action_type="chat",
    role="primary",
    model_override=None,
    provider_override=None,
):
    """Execute LLM completion with role-based multi-provider routing and automatic token/cost accounting."""
    cfg = get_role_config(role=role, provider_override=provider_override, model_override=model_override)
    model = cfg["model"]
    provider = cfg["provider"]
    api_key = cfg["api_key"]
    api_base = cfg["api_base"]
    
    if model and provider:
        try:
            save_custom_model(provider, model)
        except Exception:
            pass
    
    kwargs = {
        "model": model,
        "messages": messages,
    }
    if api_key:
        kwargs["api_key"] = api_key
    if api_base:
        kwargs["api_base"] = api_base
        
    # Execute call
    response = completion(**kwargs)
    
    # Extract usage & cost
    prompt_tokens = 0
    completion_tokens = 0
    cached_tokens = 0
    total_tokens = 0
    cost_usd = 0.0
    
    if hasattr(response, "usage") and response.usage:
        prompt_tokens = getattr(response.usage, "prompt_tokens", 0) or 0
        completion_tokens = getattr(response.usage, "completion_tokens", 0) or 0
        total_tokens = getattr(response.usage, "total_tokens", 0) or (prompt_tokens + completion_tokens)
        
        # Check cached tokens if reported
        if hasattr(response.usage, "prompt_tokens_details") and response.usage.prompt_tokens_details:
            cached_tokens = getattr(response.usage.prompt_tokens_details, "cached_tokens", 0) or 0
            
    try:
        cost_usd = litellm.completion_cost(completion_response=response) or 0.0
    except Exception:
        cost_usd = 0.0
        
    # Log to SQLite ledger
    db.log_token_usage(
        report_id=report_id,
        thread_id=thread_id,
        provider=cfg["provider"],
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_tokens=cached_tokens,
        total_tokens=total_tokens,
        cost_usd=cost_usd,
        action_type=action_type
    )
    
    raw_content = response.choices[0].message.content or ""
    return clean_latex_math(raw_content)


def clean_latex_math(text: str) -> str:
    """Strip or convert unwanted LaTeX/KaTeX math syntax emitted by LLMs into clean plain text."""
    if not text:
        return ""
    text = text.replace("\r\n", "\n")
    text = text.replace(r"\longrightarrow", "→").replace(r"\rightarrow", "→").replace(r"\Rightarrow", "→")
    text = text.replace("\x0dightarrow", "→")
    text = re.sub(r"(?<=\s|\d|%)ightarrow\b", "→", text)
    text = text.replace("\r", "")
    text = text.replace(r"\approx", "~")
    text = text.replace(r"\le", "<=")
    text = text.replace(r"\ge", ">=")
    text = text.replace(r"\times", "x")
    text = text.replace(r"\%", "%")
    while r"\text{" in text:
        text = re.sub(r"\\text\{([^{}]+)\}", r"\1", text)
    text = re.sub(r"\$([^\$\n]+)\$", r"\1", text)
    text = re.sub(r"([0-9]+[a-zA-Z%])\s{2,}([0-9]+[a-zA-Z%])", r"\1 \2", text)
    return text


def parse_llm_error(error: Exception) -> dict:
    """Inspect LLM exception and return structured diagnostic details with actionable recovery suggestions."""
    import re
    err_str = str(error)
    err_lower = err_str.lower()

    category = "API Error"
    title = "AI Service Request Failed"
    icon = "⚠️"
    suggestions = []
    retry_delay_sec = None
    rate_limit_meta = None

    if "ratelimit" in err_lower or "429" in err_lower or "resource_exhausted" in err_lower or "quota" in err_lower:
        category = "Rate Limit & Quota Exhausted (429)"
        title = "AI Model Quota / Rate Limit Exceeded"
        icon = "⏳"

        rl = {
            "retry_delay_sec": None,
            "model": None,
            "is_daily": False,
            "is_minute": False,
            "is_tokens": False,
            "is_requests": False,
            "zero_limit": False,
            "violations": []
        }

        json_match = re.search(r"\{.*\}", err_str, re.DOTALL)
        parsed_json = None
        if json_match:
            try:
                parsed_json = json.loads(json_match.group(0))
            except Exception:
                parsed_json = None

        if parsed_json and isinstance(parsed_json, dict) and "error" in parsed_json:
            err_obj = parsed_json["error"]
            msg = err_obj.get("message", "")
            if "limit: 0" in msg:
                rl["zero_limit"] = True

            details = err_obj.get("details", [])
            for item in details:
                if item.get("@type") == "type.googleapis.com/google.rpc.RetryInfo":
                    delay_str = item.get("retryDelay", "")
                    m = re.search(r"([0-9]+(?:\.[0-9]+)?)", delay_str)
                    if m:
                        rl["retry_delay_sec"] = int(float(m.group(1)))
                elif item.get("@type") == "type.googleapis.com/google.rpc.QuotaFailure":
                    for v in item.get("violations", []):
                        qid = v.get("quotaId", "")
                        qmetric = v.get("quotaMetric", "")
                        model = v.get("quotaDimensions", {}).get("model")
                        if model and not rl["model"]:
                            rl["model"] = model
                        if "PerDay" in qid or "Day" in qid:
                            rl["is_daily"] = True
                        if "PerMinute" in qid or "Minute" in qid:
                            rl["is_minute"] = True
                        if "Token" in qid or "token" in qmetric:
                            rl["is_tokens"] = True
                        if "Request" in qid or "request" in qmetric:
                            rl["is_requests"] = True
                        rl["violations"].append(qid or qmetric)

        if not rl["retry_delay_sec"]:
            m_delay = re.search(r"retry\s+(?:in\s+)?([0-9]+(?:\.[0-9]+)?)\s*s", err_str, re.IGNORECASE)
            if not m_delay:
                m_delay = re.search(r"retryDelay['\"]?\s*:\s*['\"]?([0-9]+)s?", err_str, re.IGNORECASE)
            if m_delay:
                try:
                    rl["retry_delay_sec"] = int(float(m_delay.group(1)))
                except Exception:
                    pass

        if not rl["model"]:
            m_model = re.search(r"model:\s*([a-zA-Z0-9_\-\.]+)", err_str, re.IGNORECASE)
            if m_model:
                rl["model"] = m_model.group(1)

        if not rl["is_daily"] and re.search(r"perday|daily", err_str, re.IGNORECASE):
            rl["is_daily"] = True
        if not rl["is_minute"] and re.search(r"perminute|minute", err_str, re.IGNORECASE):
            rl["is_minute"] = True
        if not rl["is_tokens"] and re.search(r"token", err_str, re.IGNORECASE):
            rl["is_tokens"] = True
        if not rl["is_requests"] and re.search(r"request", err_str, re.IGNORECASE):
            rl["is_requests"] = True

        retry_delay_sec = rl["retry_delay_sec"]
        rate_limit_meta = rl
        model_display = rl["model"] or "your selected model"

        if rl["is_daily"]:
            icon = "🛑"
            title = f"Daily Quota Exhausted for {model_display} (Free Tier)"
            suggestions.append(
                f"Daily Free Quota Exhausted: Google Gemini API has depleted its daily requests or tokens for {model_display}. Daily free quotas reset at Midnight Pacific Time (09:00 CEST / 07:00 UTC)."
            )
            suggestions.append(
                "Immediate Fix - Switch Model: Open AI & LLM Settings (top header) and click 'Fetch Live Models' or switch to a model with available quota (e.g. gemini/gemini-3-flash-preview or gemini/gemini-3.1-flash-lite-preview)."
            )
            suggestions.append(
                "Switch to Alternative Provider: Select OpenRouter, OpenAI, or Groq in Settings if you have an alternative API key."
            )
            suggestions.append(
                "Add Billing to Google AI Studio: Attaching billing to your Google AI Studio project upgrades your key to Pay-As-You-Go, removing the 20-50 requests/day free limit."
            )
        else:
            if retry_delay_sec:
                suggestions.append(f"Wait {retry_delay_sec} seconds for the provider's per-minute rate-limiting window to roll over, then retry.")
            else:
                suggestions.append("Wait 30-60 seconds for your API provider's rate-limit window to reset, then retry.")
            suggestions.append("Switch Model in AI & LLM Settings (e.g. gemini/gemini-3-flash-preview or gemini/gemini-3.1-flash-lite-preview).")

    elif "auth" in err_lower or "401" in err_lower or "unauthorized" in err_lower or "api_key" in err_lower or "forbidden" in err_lower:
        category = "Authentication / Invalid API Key (401/403)"
        title = "AI Provider Authentication Failed"
        icon = "🔑"
        suggestions.append("Check API Key: Open AI & LLM Settings in the top header and verify your API key is correctly pasted.")
        suggestions.append("Verify Provider Account: Confirm your API key is active in your provider's developer dashboard.")

    elif "context_length_exceeded" in err_lower or "maximum context length" in err_lower or "context window" in err_lower or "too large" in err_lower:
        category = "Context Length Exceeded"
        title = "Telemetry Exceeds Model Context Window"
        icon = "📜"
        suggestions.append("Narrow Filter Scope: Select Night Drain or Screen-Off interval rather than Full Timeline.")
        suggestions.append("Switch to a high-context model (up to 1M tokens) in AI & LLM Settings.")

    elif "serviceunavailable" in err_lower or "503" in err_lower or "high demand" in err_lower or "unavailable" in err_lower:
        category = "Model High Demand / Service Unavailable (503)"
        title = "Model Temporarily Overloaded (503 High Demand)"
        icon = "🔥"
        suggestions.append("Wait a Moment & Retry: Spikes in demand on Google's servers for this model are temporary. Wait 10-30 seconds and retry.")
        suggestions.append("Switch Model: Open AI & LLM Settings and switch to another model (e.g. gemini/gemini-3.1-flash-lite-preview or gemini/gemini-3-flash-preview).")
        suggestions.append("Try Another Provider: If Google Gemini is congested, switch provider to OpenRouter or OpenAI in Settings.")

    elif "notfound" in err_lower or "404" in err_lower:
        category = "Model Not Found (404)"
        title = "Selected Model ID Not Found on Provider"
        icon = "🔍"
        suggestions.append("Fetch Live Models: Open AI & LLM Settings, click 'Fetch Live Models', and select an active model ID.")

    elif "timeout" in err_lower or "connection" in err_lower or "connecterror" in err_lower:
        category = "Network / Connection Timeout"
        title = "Cannot Connect to AI Provider"
        icon = "🌐"
        suggestions.append("Check Internet Connection: Verify your machine has outbound internet connectivity.")
        suggestions.append("Local LLM (Ollama): If using Ollama, ensure 'ollama serve' is running on http://localhost:11434.")
    else:
        suggestions.append("Retry the operation or check your provider and model configuration in AI & LLM Settings.")

    return {
        "category": category,
        "title": title,
        "icon": icon,
        "raw_error": err_str,
        "suggestions": suggestions,
        "retry_delay_sec": retry_delay_sec,
        "rate_limit_meta": rate_limit_meta
    }


def get_prompt_template(name):
    """Retrieve customized prompt template or default."""
    saved = db.get_setting(f"prompt_{name}")
    if saved:
        return saved
    return DEFAULT_PROMPTS.get(name, "")

def set_prompt_template(name, template_text):
    """Save custom prompt template to DB."""
    db.set_setting(f"prompt_{name}", template_text)

def reset_prompt_templates():
    """Reset all prompt templates back to factory defaults."""
    for k in DEFAULT_PROMPTS.keys():
        db.set_setting(f"prompt_{k}", "")

def discover_router_specs(brand, model):
    """Use AI to research a specific WiFi router model and extract its power-relevant capabilities and firmware paths."""
    prompt = f"""You are an Expert Wireless Network Engineer & Embedded Firmware Specialist.
The user wants to analyze the technical capabilities and power-management features of their WiFi router to optimize connected Android smartphone standby battery drain.

Target Router:
- Brand/Manufacturer: {brand}
- Model: {model}

Provide the technical profile of this specific router. Return ONLY a valid, parseable JSON object with these exact keys:
{{
  "wifi_generation": "e.g. Wi-Fi 6 (802.11ax) or Wi-Fi 7 (802.11be) or Wi-Fi 5 (802.11ac)",
  "firmware_family": "e.g. AsusWRT, TP-Link HomeCare/Tether, AVM FRITZ!OS, Ubiquiti UniFi OS, Netgear Orbi/Genie, OpenWrt",
  "fast_roaming": "e.g. 'Supported (802.11k/v/r)' or 'Unsupported'",
  "dtim_support": "Explain DTIM Interval capability (e.g. 'Configurable 1-255 in Advanced Wireless; default is 1 or 3; recommended is 3 or 4 for Android standby power saving')",
  "twt_support": "Explain 802.11ax Target Wake Time (TWT) support and how to toggle it",
  "band_steering": "Explain Smart Connect / Band Steering feature and beacon interval",
  "firmware_path": "Precise menu navigation path in the router's web admin UI to find wireless power/DTIM settings (e.g. 'Wireless > Professional > 2.4GHz / 5GHz > DTIM Interval / 802.11ax / TWT')",
  "summary": "2-3 sentence overview of this router's power efficiency and ideal settings for low phone battery consumption."
}}

Do not include any markdown formatting around the JSON (or wrap it in standard ```json ``` codeblock). Be strictly accurate to this specific hardware and its official firmware UI."""

    try:
        res_text = call_llm_tracked(
            messages=[{"role": "user", "content": prompt}],
            action_type="router_specs_discovery"
        )
    except Exception as e:
        fallback = {
            "wifi_generation": "Wi-Fi 6 (802.11ax)",
            "firmware_family": f"{brand} Firmware",
            "fast_roaming": "Supported",
            "dtim_support": "Configurable (Recommended: DTIM Interval = 3)",
            "twt_support": "Supported if 802.11ax is active",
            "band_steering": "Smart Connect / Band Steering",
            "firmware_path": "Wireless > Advanced / Professional Settings",
            "summary": f"Could not retrieve live specs ({str(e)[:160]}). Default Wi-Fi 6 profile provided."
        }
        return fallback, str(e)

    # Clean json formatting if wrapped in codeblocks
    cleaned = res_text.strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[7:]
    elif cleaned.startswith("```"):
        cleaned = cleaned[3:]
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    cleaned = cleaned.strip()

    try:
        data = json.loads(cleaned)
        return data, None
    except Exception as e:
        # Fallback dictionary if JSON parsing failed
        fallback = {
            "wifi_generation": "Wi-Fi 6 (802.11ax)",
            "firmware_family": f"{brand} Firmware",
            "fast_roaming": "Supported",
            "dtim_support": "Configurable (Recommended: DTIM Interval = 3)",
            "twt_support": "Supported if 802.11ax is active",
            "band_steering": "Smart Connect / Band Steering",
            "firmware_path": "Wireless > Advanced / Professional Settings",
            "summary": res_text[:300]
        }
        return fallback, str(e)

