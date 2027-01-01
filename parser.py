import os
import re
import io
import zipfile
import hashlib
import statistics
from collections import Counter
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
import pandas as pd

def calculate_sha256(file_bytes):
    """Compute SHA-256 hash of file content for deduplication."""
    return hashlib.sha256(file_bytes).hexdigest()

def parse_filename_timestamp(filename):
    """Attempt to extract timestamp from standard bugreport filename."""
    match = re.search(r'-(\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2})', filename)
    if match:
        return match.group(1).replace('-', ' ')
    match_date = re.search(r'(\d{8})_?(\d{4})?', filename)
    if match_date:
        d = match_date.group(1)
        t = match_date.group(2) or "0000"
        return f"{d[:4]}-{d[4:6]}-{d[6:8]} {t[:2]}:{t[2:4]}"
    return datetime.now().strftime("%Y-%m-%d %H:%M")

def extract_device_info(header_lines, batterystats_lines):
    """Extract device model, build fingerprint, and battery capacity."""
    info = {"model": "Android Device", "build": "Unknown", "capacity": "Unknown"}
    
    for line in header_lines:
        if "build fingerprint:" in line.lower():
            parts = line.split(":")
            if len(parts) > 1:
                fp = parts[1].strip().strip("'")
                subparts = fp.split("/")
                if len(subparts) >= 2:
                    info["model"] = f"{subparts[0].capitalize()} {subparts[1].capitalize()}"
        elif line.startswith("Build:"):
            info["build"] = line.replace("Build:", "").strip()
            
    for line in batterystats_lines[:20]:
        if "Capacity:" in line:
            cap_match = re.search(r'Capacity:\s*(\d+)', line)
            if cap_match:
                info["capacity"] = f"{cap_match.group(1)} mAh"
            break
            
    return f"{info['model']} | Build: {info['build']} | Capacity: {info['capacity']}"

STANDARD_COMPONENTS = {
    "0": "Linux Kernel / Root (UID 0)",
    "uid 0": "Linux Kernel / Root (UID 0)",
    "1000": "Android System (UID 1000)",
    "uid 1000": "Android System (UID 1000)",
    "1001": "Telephony / Radio (UID 1001)",
    "uid 1001": "Telephony / Radio (UID 1001)",
    "1002": "Bluetooth System (UID 1002)",
    "uid 1002": "Bluetooth System (UID 1002)",
    "1010": "Wi-Fi Service (UID 1010)",
    "uid 1010": "Wi-Fi Service (UID 1010)",
    "1013": "Media Server (UID 1013)",
    "uid 1013": "Media Server (UID 1013)",
    "1019": "DRM Server (UID 1019)",
    "uid 1019": "DRM Server (UID 1019)",
    "1021": "GPS / Location (UID 1021)",
    "uid 1021": "GPS / Location (UID 1021)",
    "1027": "NFC Service (UID 1027)",
    "uid 1027": "NFC Service (UID 1027)",
    "1028": "External Storage (UID 1028)",
    "uid 1028": "External Storage (UID 1028)",
    "1036": "Log Daemon / logd (UID 1036)",
    "uid 1036": "Log Daemon / logd (UID 1036)",
    "1037": "Audio Server (UID 1037)",
    "uid 1037": "Audio Server (UID 1037)",
    "1040": "Camera Server (UID 1040)",
    "uid 1040": "Camera Server (UID 1040)",
    "1041": "Audio Server (UID 1041)",
    "uid 1041": "Audio Server (UID 1041)",
    "1046": "Media Codec (UID 1046)",
    "uid 1046": "Media Codec (UID 1046)",
    "1047": "Camera Server (UID 1047)",
    "uid 1047": "Camera Server (UID 1047)",
    "1051": "Network Daemon / netd (UID 1051)",
    "uid 1051": "Network Daemon / netd (UID 1051)",
    "1067": "Statsd Service (UID 1067)",
    "uid 1067": "Statsd Service (UID 1067)",
    "1068": "Incident Daemon (UID 1068)",
    "uid 1068": "Incident Daemon (UID 1068)",
    "1070": "Network Tethering (UID 1070)",
    "uid 1070": "Network Tethering (UID 1070)",
    "1073": "Network Stack (UID 1073)",
    "uid 1073": "Network Stack (UID 1073)",
    "1082": "Credential Store (UID 1082)",
    "uid 1082": "Credential Store (UID 1082)",
    "1086": "UWB Service (UID 1086)",
    "uid 1086": "UWB Service (UID 1086)",
    "2000": "Shell / ADB (UID 2000)",
    "uid 2000": "Shell / ADB (UID 2000)",
    "wifi": "Wi-Fi",
    "mobile_radio": "Cellular Radio",
    "cell": "Cellular Radio",
    "cpu": "CPU Processor",
    "screen": "Display Screen",
    "ambient_display": "Ambient Display",
    "audio": "Audio",
    "camera": "Camera",
    "wakelock": "Partial Wakelocks",
    "bluetooth": "Bluetooth",
    "gnss": "GPS / GNSS",
    "sensors": "Motion Sensors",
    "flashlight": "Flashlight",
    "gpu": "GPU Graphics",
    "tpu": "TPU Neural Engine",
}

COMMON_APP_LABELS = {
    "com.google.android.googlequicksearchbox": "Google App (Search)",
    "com.google.android.gms.persistent": "Google Play Services",
    "com.google.android.gms": "Google Play Services",
    "com.google.android.gms.ui": "Google Play Services",
    "com.google.android.gms.location.history": "Google Location History",
    "com.google.android.keep": "Google Keep",
    "com.android.systemui": "System UI",
    "com.whatsapp": "WhatsApp",
    "com.facebook.katana": "Facebook",
    "com.facebook.orca": "Messenger",
    "com.instagram.android": "Instagram",
    "com.paget96.batteryguru": "Battery Guru",
    "com.google.android.apps.messaging": "Google Messages",
    "com.google.android.youtube": "YouTube",
    "com.google.android.apps.maps": "Google Maps",
    "com.google.android.dialer": "Phone / Dialer",
    "com.android.chrome": "Google Chrome",
    "com.microsoft.bing": "Microsoft Bing",
    "com.spotify.music": "Spotify",
    "com.openai.chatgpt": "ChatGPT",
    "pl.mbank": "mBank",
    "pl.bzwbk.bzwbk24": "Santander Mobile",
    "com.garmin.android.apps.explore": "Garmin Explore",
    "app.alextran.immich": "Immich",
    "com.brave.browser": "Brave Browser",
    "com.socialnmobile.dictapps.notepad.color.note": "ColorNote",
    "com.synology.dsdrive": "Synology Drive",
    "com.synology.securesignin": "Synology Secure SignIn",
    "com.synology.projectkailash": "Synology Photos",
    "com.google.android.aicore": "Android AI Core",
    "com.google.android.apps.nexuslauncher": "Pixel Launcher",
    "com.google.android.inputmethod.latin": "Gboard Keyboard",
    "nl.hnogames.domoticz": "Domoticz Home Automation",
    "com.garmin.android.apps.connectmobile": "Garmin Connect",
    "com.wikiloc.wikilocandroid": "Wikiloc",
    "com.samsung.android.app.watchmanager": "Galaxy Wearable",
    "com.strava": "Strava",
    "com.google.android.apps.photos": "Google Photos",
    "com.google.android.apps.docs": "Google Drive",
    "com.google.android.gm": "Gmail",
    "com.google.android.calendar": "Google Calendar",
    "com.android.vending": "Google Play Store",
    "com.google.android.googlequicksearchbox": "Google App (Search)",
    "com.google.android.apps.turbo": "Google Device Health / Turbo",
    "com.google.android.projection.gearhead": "Android Auto",
    "com.tuya.smartlife": "Smart Life (Tuya)",
    "com.tuya.smart": "Tuya Smart",
    "de.komoot.android": "Komoot",
    "pl.allegro": "Allegro",
    "pl.inpost.inmobile": "InPost Mobile",
    "com.revolut.revolut": "Revolut",
    "com.Slack": "Slack",
    "com.wireguard.android": "WireGuard",
    "org.videolan.vlc": "VLC Player",
    "com.solaredge.homeowner": "SolarEdge",
    "com.rainbird": "Rain Bird",
    "com.garmin.connectiq": "Garmin Connect IQ",
    "com.google.android.apps.chromecast.app": "Google Home",
    "com.google.android.apps.wellbeing": "Digital Wellbeing",
    "com.google.android.apps.walletnfcrel": "Google Wallet",
    "com.xiaomi.smarthome": "Mi Home (Xiaomi)",
    "pl.nask.mobywatel": "mObywatel",
    "wit.android.bcpBankingApp.millenniumPL": "Bank Millennium",
    "com.toyota.oneapp.eu": "MyToyota",
    "keepass2android.keepass2android": "KeePass2Android",
    "org.thoughtcrime.securesms": "Signal",
    "com.lidl.eci.lidlplus": "Lidl Plus",
    "com.panasonic.ACCsmart": "Panasonic Comfort Cloud",
    "cz.seznam.mapy": "Mapy.cz",
    "pl.ing.mojeing": "Moje ING",
    "com.google.android.apps.docs.editors.docs": "Google Docs",
    "com.google.android.apps.docs.editors.sheets": "Google Sheets",
    "com.google.android.as": "Android System Intelligence",
    "com.google.android.as.oss": "Private Compute Services",
    "com.google.android.deskclock": "Google Clock",
    "com.google.android.apps.weather": "Google Weather",
    "com.google.android.GoogleCamera": "Pixel Camera",
    "com.google.android.apps.camera.services": "Pixel Camera Services",
    "com.google.android.apps.scone": "Adaptive Connectivity Services",
    "com.google.android.apps.safetyhub": "Personal Safety",
    "com.google.android.apps.tips": "Pixel Tips",
    "com.google.android.apps.wallpaper": "Pixel Wallpapers",
    "com.google.android.apps.emojiwallpaper": "Emoji Workshop Wallpaper",
    "com.google.android.apps.aiwallpapers": "AI Wallpapers",
    "com.google.android.apps.pixel.customizationbundle": "Pixel Themes & Styles",
    "com.google.android.apps.pixel.support": "Pixel Support",
    "com.google.android.apps.pixel.dcservice": "Pixel Diagnostic Service",
    "com.google.android.apps.pixel.aurelius": "Pixel Sound Amplifier",
    "com.google.android.apps.nbu.files": "Files by Google",
    "com.google.android.apps.dynamite": "Google Chat",
    "com.google.android.apps.tachyon": "Google Meet",
    "com.google.android.apps.translate": "Google Translate",
    "com.google.android.apps.youtube.music": "YouTube Music",
    "com.google.android.calculator": "Google Calculator",
    "com.google.android.contacts": "Google Contacts",
    "com.google.android.permissioncontroller": "Permission Controller",
    "com.google.android.pixelsystemservice": "Pixel System Service",
    "com.google.android.adservices.api": "Privacy Sandbox / Ad Services",
    "com.google.android.appsearch.apk": "AppSearch Service",
    "com.google.android.providers.media.module": "Media Provider",
    "com.google.android.photopicker": "Photo Picker",
    "com.google.android.tts": "Speech Recognition & Synthesis",
    "com.google.android.healthconnect.controller": "Health Connect",
    "com.google.android.crossdeviceaccessservice": "Cross-Device Services",
    "com.amazon.kindle": "Amazon Kindle",
    "com.amazon.mShop.android.shopping": "Amazon Shopping",
    "com.linkedin.android": "LinkedIn",
    "com.fitbit.FitbitMobile": "Fitbit",
    "com.ichi2.anki": "AnkiDroid Flashcards",
    "com.coolkit": "eWeLink Smart Home",
    "com.canal.android.canal": "CANAL+ Poland",
    "com.gree.ewpesmart": "Gree Smart AC",
    "com.dreame.smartlife": "Dreamehome Vacuum",
    "pl.mapa_turystyczna.app": "Mapa Turystyczna",
    "net.biyee.onvifer": "Onvifer IP Camera",
    "com.hichip": "CamHi Camera",
    "com.adeo.android.app": "Leroy Merlin",
    "com.estmob.android.sendanywhere": "Send Anywhere",
    "org.zwanoo.android.speedtest": "Speedtest by Ookla",
    "com.alltrails.alltrails": "AllTrails",
    "com.play.play24m": "Play24",
    "com.synology.DSfinder": "Synology DS finder",
    "co.mona.android": "Crypto.com",
    "com.adobe.reader": "Adobe Acrobat Reader",
    "com.ifttt.ifttt": "IFTTT",
    "com.google.android.retaildemo": "Retail Demo (Google)",
    "com.google.android.devicelockcontroller": "Device Lock Controller",
    "com.android.cellbroadcastreceiver": "Cell Broadcast Alerts",
    "com.google.android.cellbroadcastreceiver": "Wireless Emergency Alerts",
    "com.android.emergency": "Emergency SOS",
    "com.android.imsserviceentitlement": "IMS / VoLTE Entitlement",
    "com.android.omadm.service": "OMA-DM Carrier Provisioning",
    "com.android.providers.calendar": "Calendar Storage Provider",
    "com.android.providers.contacts": "Contacts Storage Provider",
    "com.android.providers.downloads": "Download Manager Provider",
    "com.android.proxyhandler": "Proxy Handler",
    "com.android.sdm.plugins.connmo": "SDM Connectivity Monitor",
    "com.android.sdm.plugins.dcmo": "SDM Device Configuration",
    "com.android.sdm.plugins.diagmon": "SDM Diagnostic Monitor",
    "com.android.shell": "Android Shell",
    "com.google.SSRestartDetector": "Subsystem Restart Detector",
    "com.google.ambient.streaming": "Ambient Streaming",
    "com.google.android.apps.carrier.carrierwifi": "Carrier Wi-Fi Services",
    "com.google.android.apps.carrier.log": "Carrier Logging Service",
    "com.google.android.apps.privacy.wildlife": "Android Privacy Sandbox (Wildlife)",
    "com.google.android.apps.work.oobconfig": "Android Enterprise OOB Config",
    "com.google.android.carrier": "Google Carrier Services",
    "com.google.android.connectivitythermalpowermanager": "Thermal & Connectivity Power Manager",
    "com.google.android.flipendo": "Extreme Battery Saver (Flipendo)",
    "com.google.android.iwlan": "Wi-Fi Calling / IWLAN Service",
    "com.google.android.rkpdapp": "Remote Key Provisioning",
    "com.google.android.tetheringentitlement": "Carrier Tethering Entitlement",
    "com.google.android.wfcactivation": "Wi-Fi Calling Activation",
    "io.wyrypa.tracker": "Wyrypa GPS Tracker",
}

PROTECTED_SYSTEM_UIDS = {
    "0": "Linux Kernel / Root (UID 0)",
    "1000": "Android System (UID 1000)",
    "1001": "Telephony / Radio (UID 1001)",
    "1002": "Bluetooth System (UID 1002)",
    "1010": "Wi-Fi Service (UID 1010)",
    "1013": "Media Server (UID 1013)",
    "1021": "GPS / Location (UID 1021)",
    "1027": "NFC Service (UID 1027)",
    "1037": "Audio Server (UID 1037)",
    "1040": "Camera Server (UID 1040)",
    "1046": "Media Codec (UID 1046)",
    "1067": "Statsd Service (UID 1067)",
    "1073": "Network Stack (UID 1073)",
    "2000": "Shell / ADB (UID 2000)",
}

def extract_uid_mapping_from_text(summary_text):
    """Extract UID to package name mappings from text content."""
    mapping = dict(PROTECTED_SYSTEM_UIDS)
    if not summary_text:
        return mapping
        
    lines = summary_text.splitlines() if isinstance(summary_text, str) else summary_text
    # Pattern 1: Direct batterystats entries: "  App Name (u0a123):" or "  com.pkg.name (u0a123):"
    for line in lines:
        m = re.match(r'^\s+([A-Za-z0-9_\.\-\s\(\)\/]+?)\s*\((u\d+a\d+)\):', line)
        if m:
            label = m.group(1).strip()
            # If label itself has a parenthetical, clean it
            if "(" in label and ")" in label:
                inner_m = re.match(r'^(.*?)\s*\((.*?)\)$', label)
                if inner_m:
                    label = inner_m.group(1).strip()
            mapping[m.group(2)] = label

    # Pattern 2: Wake lock u0a... @pkg/
    for uid, pkg in re.findall(r'Wake lock\s+(u\d+a\d+)[^\n]*?@([a-zA-Z0-9_\.]+\.[a-zA-Z0-9_]{2,})/', summary_text):
        if uid not in mapping:
            mapping[uid] = pkg
            
    # Pattern 3: Wake lock u0a... post:pkg
    for uid, pkg in re.findall(r'Wake lock\s+(u\d+a\d+)[^\n]*?post:([a-zA-Z0-9_\.]+\.[a-zA-Z0-9_]{2,})', summary_text):
        if uid not in mapping:
            mapping[uid] = pkg

    # Pattern 4: pkg/u0a...
    for pkg, uid in re.findall(r'([a-zA-Z0-9\._]+)/(u\d+a\d+)', summary_text):
        if "." in pkg and not pkg.startswith("u0") and uid not in mapping:
            mapping[uid] = pkg
            
    # Pattern 5: jobs with full reverse-domain package
    for uid, pkg in re.findall(r'Wake lock\s+(u\d+a\d+)[^\n]*?/(?:com|org|net|pl|de)\.([a-zA-Z0-9_\.]+\.[a-zA-Z0-9_]{2,})', summary_text):
        full_pkg = pkg if pkg.startswith("com.") else f"com.{pkg}"
        if uid not in mapping:
            mapping[uid] = full_pkg

    return mapping

def get_friendly_label(pkg_or_uid):
    """Return a human-readable, friendly label for an app package or component name."""
    if not pkg_or_uid:
        return "Unknown"
    val = str(pkg_or_uid).strip()
    low = val.lower()
    if low in STANDARD_COMPONENTS:
        return STANDARD_COMPONENTS[low]
    if val in STANDARD_COMPONENTS:
        return STANDARD_COMPONENTS[val]
    if val in COMMON_APP_LABELS:
        return COMMON_APP_LABELS[val]
    if low in COMMON_APP_LABELS:
        return COMMON_APP_LABELS[low]

    # Already-friendly "Label (com.pkg.name)" should be returned idempotently
    if " (" in val and val.endswith(")"):
        return val

    # Heuristic fallback for Java reverse domain packages (e.g. com.example.my_service -> My Service)
    if "." in val and not val.startswith("u0"):
        segments = [s for s in val.split(".") if s not in ("com", "org", "net", "io", "pl", "de", "android", "google", "apps")]
        if segments:
            last = segments[-1]
            # Replace underscores/hyphens and capitalize words or split camelCase
            words = re.findall(r'[A-Z]?[a-z0-9]+|[A-Z]+(?=[A-Z][a-z]|\b)', last)
            if words:
                cleaned = " ".join(w.capitalize() for w in words)
                return f"{cleaned} ({val})"
    return val

def clean_component_name(comp, uid_map=None):
    """Convert raw component names (e.g. 'Uid 1000', 'Uid 0', 'wifi', 'com.google.android.keep') into user-friendly names."""
    if not comp:
        return "Unknown"
    comp_str = str(comp).strip()
    low = comp_str.lower()
    
    if low in STANDARD_COMPONENTS:
        return STANDARD_COMPONENTS[low]
    if comp_str in STANDARD_COMPONENTS:
        return STANDARD_COMPONENTS[comp_str]
        
    if low.startswith("uid "):
        inner = comp_str[4:].strip()
        inner_low = inner.lower()
        if inner_low in STANDARD_COMPONENTS:
            return STANDARD_COMPONENTS[inner_low]
        if inner in STANDARD_COMPONENTS:
            return STANDARD_COMPONENTS[inner]
        if uid_map and inner in uid_map:
            pkg = uid_map[inner]
            return get_friendly_label(pkg)
        if inner_low.startswith("u0a"):
            return f"App ({inner})"
        comp_str = inner
        
    if uid_map and comp_str in uid_map:
        pkg = uid_map[comp_str]
        return get_friendly_label(pkg)
        
    return get_friendly_label(comp_str)

def clean_chart_dataframe(df, uid_map_or_summary=None):
    """Clean and group a chart DataFrame with human-readable component names and deduplicated sums."""
    if df is None or df.empty or "Component" not in df.columns or "mAh" not in df.columns:
        return df
        
    if isinstance(uid_map_or_summary, dict):
        uid_map = uid_map_or_summary
    elif isinstance(uid_map_or_summary, str):
        uid_map = extract_uid_mapping_from_text(uid_map_or_summary)
    else:
        uid_map = extract_uid_mapping_from_text("")
        
    clean_df = df.copy()
    clean_df["Component"] = clean_df["Component"].apply(lambda c: clean_component_name(c, uid_map))
    clean_df["mAh"] = pd.to_numeric(clean_df["mAh"], errors="coerce").fillna(0.0)
    clean_df = clean_df.groupby("Component", as_index=False)["mAh"].sum()
    clean_df["mAh"] = clean_df["mAh"].round(2)
    clean_df = clean_df[clean_df["mAh"] > 0].sort_values(by="mAh", ascending=False).head(15)
    return clean_df

def replace_uids_safely(lines, uid_map):
    """Safely and idempotently replace UIDs in lines with friendly names.
    Prevents corrupting numeric strings or duplicating friendly names/parentheses.
    """
    new_lines = []
    lookup = {}
    for uid, raw_val in uid_map.items():
        if uid.isdigit():
            lookup[uid] = raw_val
        else:
            friendly = COMMON_APP_LABELS.get(raw_val, raw_val)
            lookup[uid] = f"{friendly} ({uid})"

    re_has_u_uid = re.compile(r'u\d+a\d+')
    re_uid_paren = re.compile(r'([a-zA-Z0-9_.\-]+(?: [a-zA-Z0-9_.\-]+)*)\s*\((?:[^()]*?\()?\s*(u\d+a\d+)\s*\)?\)')
    re_sys_dup = re.compile(r'([a-zA-Z\s/]+?)\s*\(\s*\1\s*\((UID\s+\d+)\)\s*\)')
    re_direct_uid = re.compile(r'(?<!\()\b(?:UID|Uid)\s+([a-zA-Z0-9_]+)\b(?!\))')
    re_wl_uid = re.compile(r'\bWake lock\s+([a-zA-Z0-9_]+)\b')

    def sub_fn(m):
        prefix = m.group(1).strip()
        uid = m.group(2)
        if uid in lookup:
            if prefix.lower().startswith("wake lock"):
                return f"{prefix[:9]} {lookup[uid]}"
            return lookup[uid]
        lbl = COMMON_APP_LABELS.get(prefix, prefix)
        return f"{lbl} ({uid})"

    def sub_direct(m):
        uid = m.group(1)
        return lookup[uid] if uid in lookup else m.group(0)

    def sub_wl(m):
        uid = m.group(1)
        return f"Wake lock {lookup[uid]}" if uid in lookup else m.group(0)

    for line in lines:
        nl = re_sys_dup.sub(r'\1 (\2)', line) if '(UID ' in line else line

        if '(' in nl:
            u_uids = re_has_u_uid.findall(nl)
            if u_uids:
                already_labeled = any(
                    u in lookup and f"{lookup[u]}:" in nl for u in u_uids
                )
                if not already_labeled:
                    nl = re_uid_paren.sub(sub_fn, nl)

        if 'UID ' in nl or 'Uid ' in nl:
            nl = re_direct_uid.sub(sub_direct, nl)
        if 'Wake lock ' in nl:
            nl = re_wl_uid.sub(sub_wl, nl)
        if '(UID ' in nl:
            nl = re_sys_dup.sub(r'\1 (\2)', nl)
        new_lines.append(nl)
    return new_lines

def clean_markdown_breaks(text: str) -> str:
    """Replaces raw <br> or <br/> HTML tags from AI-generated markdown.
    In markdown table rows, converts <br> to ' - ' so table columns don't break.
    In prose text, converts <br> to a clean newline.
    Leaves fenced code blocks untouched.
    """
    if not text:
        return text
    parts = re.split(r'(```[\s\S]*?```)', text)
    cleaned = []
    for part in parts:
        if part.startswith('```'):
            cleaned.append(part)
        else:
            lines = part.split('\n')
            proc_lines = []
            for line in lines:
                s_line = line.strip()
                if s_line.startswith('|') and s_line.endswith('|'):
                    line = re.sub(r'\s*<br\s*/?>\s*', ' - ', line, flags=re.IGNORECASE)
                else:
                    line = re.sub(r'\s*<br\s*/?>\s*', '\n', line, flags=re.IGNORECASE)
                    # Convert Unicode bullets (•, ●, ◦, ▪, ▫) at line start or inline after punctuation into standard Markdown list items
                    line = re.sub(r'^([ \t]*)[•●◦▪▫][ \t]+', r'\1- ', line)
                    line = re.sub(r'([.;:?!])\s+[•●◦▪▫]\s+(?=\*\*|[A-Z0-9`])', r'\1\n- ', line)
                proc_lines.append(line)
            cleaned.append('\n'.join(proc_lines))
    return ''.join(cleaned)

_RE_IGHTARROW = re.compile(r"(?<=\s|\d|%)ightarrow\b")
_RE_ADB_DEVICEIDLE = re.compile(r'\badb\s+shell\s+deviceidle\b')
_RE_ADB_DEVICEIDLE_DEEP = re.compile(r'\badb\s+shell\s+dumpsys\s+deviceidle\s+deep\b')
_RE_ADB_BATSTAT_RESET = re.compile(r'(?m)^(\s*adb\s+shell\s+dumpsys\s+batterystats\s+--reset\b[^\n#]*)$')
_RE_CMD_UNSUSPENDED = re.compile(r'\bcmd\s+package\s+unsuspended\b')
_RE_DUMPSYS_MULTICALISTS = re.compile(r'\bdumpsys\s+wifi\s+multicalists?\b')
_RE_APPOPS_MISSING_OP = re.compile(
    r'\b(cmd\s+appops\s+set\s+[a-zA-Z0-9_]+\.[a-zA-Z0-9\._]+)\s+(allow|ignore|default|deny)\b',
    re.IGNORECASE,
)
_RE_BARE_CMD_LINES = re.compile(
    r'(?m)^(\s*)(?!(?:adb\s+shell|#|\/\/))\b(cmd\s+appops|cmd\s+package|dumpsys|settings\s+(?:put|get|delete)|pm\s+(?:disable|enable|suspend|grant|revoke)|am\s+broadcast)\b'
)
_RE_BARE_CMD_INLINE = re.compile(
    r'(`)(?!\s*adb\s+shell\s+)\s*(cmd\s+appops|cmd\s+package|dumpsys\s+deviceidle|settings\s+(?:put|get|delete)|pm\s+(?:disable|enable|suspend))\b'
)
_RE_NESTED_ADB_DQ = re.compile(r'(\badb\s+shell\s+"[^"\n]*?)\badb\s+shell\s+')
_RE_NESTED_ADB_SQ = re.compile(r"(\badb\s+shell\s+'[^'\n]*?)\badb\s+shell\s+")
_RE_ADB_PKG_GUARD = re.compile(
    r'\bcmd\s+appops\s+set\s+([a-zA-Z0-9\._]+)\s+(RUN_IN_BACKGROUND|RUN_ANY_IN_BACKGROUND|WAKE_LOCK)\s+ignore\b'
    r'|\bcmd\s+package\s+suspend\s+([a-zA-Z0-9\._]+)\b'
    r'|\bpm\s+disable-user(?:\s+--user\s+\d+)?\s+([a-zA-Z0-9\._]+)\b'
    r'|\bam\s+force-stop\s+([a-zA-Z0-9\._]+)\b',
    re.IGNORECASE,
)
_RE_CODE_FENCE = re.compile(r"```[a-zA-Z0-9_-]*\n(.*?)\n```", re.DOTALL)
_GENERIC_APP_PREFIXES = r'(?:(?:Social|Sync|Media|System|Messaging|System Sync|Companion)\s*(?:/\s*[A-Za-z]+)?\s*App|Google Photos(?:\s*/\s*Media Services)?)'


def sanitize_ai_output(text, summary_or_map=None, config_snapshot=None, protected_packages=None):
    """Post-process AI-generated markdown text to ensure no bare UIDs remain and no raw HTML breaks disrupt tables.
    Converts any remaining 'App u0a167', '`u0a167`', or bare 'u0a167' to 'Google Play Services (u0a167)'.
    """
    if not text:
        return text
    
    # 1. Clean raw <br> HTML markers and broken LaTeX arrows / stray carriage returns
    text = clean_markdown_breaks(text)
    text = text.replace("\r\n", "\n")
    text = text.replace(r"\longrightarrow", "→").replace(r"\rightarrow", "→").replace(r"\Rightarrow", "→")
    text = text.replace("\x0dightarrow", "→")
    text = _RE_IGHTARROW.sub("→", text)
    text = text.replace("\r", "")

    # 2. Fix common LLM ADB command syntax errors & ensure host 'adb shell' prefix
    # Android shell does not have a standalone 'deviceidle' binary; it belongs to 'dumpsys deviceidle'
    text = _RE_ADB_DEVICEIDLE.sub('adb shell dumpsys deviceidle', text)
    text = _RE_ADB_DEVICEIDLE_DEEP.sub('adb shell dumpsys deviceidle force-idle deep', text)
    text = _RE_ADB_BATSTAT_RESET.sub(
        r'\1  # CAUTION: resets batterystats counters (use only right before a controlled test)',
        text,
    )
    text = _RE_CMD_UNSUSPENDED.sub('cmd package unsuspend', text)
    text = _RE_DUMPSYS_MULTICALISTS.sub('dumpsys wifi', text)
    # Fix malformed 'cmd appops set <package> <mode>' missing the op name (insert RUN_IN_BACKGROUND)
    text = _RE_APPOPS_MISSING_OP.sub(r'\1 RUN_IN_BACKGROUND \2', text)

    # Prefix bare on-device commands (cmd appops, dumpsys, settings, pm, am) with 'adb shell '
    text = _RE_BARE_CMD_LINES.sub(r'\1adb shell \2', text)
    text = _RE_BARE_CMD_INLINE.sub(r'\1adb shell \2', text)

    # Collapse invalid nested 'adb shell "... && adb shell ..."' into single outer adb shell
    text = _RE_NESTED_ADB_DQ.sub(r'\1', text)
    text = _RE_NESTED_ADB_SQ.sub(r'\1', text)

    if isinstance(summary_or_map, dict):
        uid_map = summary_or_map
    elif isinstance(summary_or_map, str) and summary_or_map:
        uid_map = extract_uid_mapping_from_text(summary_or_map)
    else:
        uid_map = extract_uid_mapping_from_text("")

    out = text
    out_lower = out.lower()
    for uid, raw_label in sorted(uid_map.items(), key=lambda x: len(x[0]), reverse=True):
        if uid.isdigit():
            continue
        if uid.lower() not in out_lower:
            continue
        friendly = COMMON_APP_LABELS.get(raw_label, raw_label)
        target = f"{friendly} ({uid})"
        esc_uid = re.escape(uid)

        # 0. Clean generic hallucinated labels invented by the LLM (e.g. "Social App (u0a544)", "Sync App (u0a149)")
        new_out = re.sub(rf'{_GENERIC_APP_PREFIXES}\s*\([`\']?{esc_uid}[`\']?\)', target, out, flags=re.IGNORECASE)
        # 1. Clean backticks or quotes inside parentheses if preceded by app name, e.g. "App Name (`u0a123`)" -> "App Name (u0a123)"
        new_out = re.sub(rf'(?<=[A-Za-z0-9_\.\s\-\/\*])\([`\']?{esc_uid}[`\']?\)', rf'({uid})', new_out)
        # 2. Replace 'App `u0a167`', 'App u0a167', 'UID `u0a167`', 'app u0a167'
        new_out = re.sub(rf'(?i)\b(?:app|uid)\s+[`\']?{esc_uid}[`\']?', target, new_out)
        # 3. Replace standalone backtick-wrapped `u0a167`
        new_out = re.sub(rf'`{esc_uid}`', target, new_out)
        # 4. Replace bare u0a167 not preceded by '(' or already inside friendly name
        new_out = re.sub(rf'(?<!\()\b{esc_uid}\b(?!\))', target, new_out)
        if new_out != out:
            out = new_out
            out_lower = out.lower()

    # 5. Deterministic ADB safety, protection & redundancy guard
    bg_ign = set()
    any_ign = set()
    known_pkgs = {v for v in uid_map.values() if isinstance(v, str) and "." in v}
    if isinstance(config_snapshot, dict):
        appops = config_snapshot.get("appops") or {}
        bg_ign = set(appops.get("run_in_background_ignore") or [])
        any_ign = set(appops.get("run_any_in_background_ignore") or [])
        doze_wl = set((config_snapshot.get("doze") or {}).get("whitelist_user_apps") or [])
        sb_pkgs = set((config_snapshot.get("standby_buckets") or {}).keys())
        known_pkgs |= bg_ign | any_ign | doze_wl | sb_pkgs
    protected_set = {p.strip() for p in (protected_packages or []) if isinstance(p, str) and p.strip()}

    guarded_lines = []
    for ln in out.splitlines():
        m_cmd = _RE_ADB_PKG_GUARD.search(ln)
        if m_cmd and not ln.lstrip().startswith("#"):
            pkg_name = m_cmd.group(1) or m_cmd.group(3) or m_cmd.group(4) or m_cmd.group(5)
            op_name = (m_cmd.group(2) or "").upper()
            is_force_stop = bool(m_cmd.group(5))
            stripped = ln.strip()
            indent = ln[: len(ln) - len(ln.lstrip())]
            if pkg_name == "com.google.android.gms" and is_force_stop:
                guarded_lines.append(
                    f"{indent}# BLOCKED (unsafe on Google Play Services - force-stopping breaks FCM push & restarts immediately): {stripped}"
                )
                continue
            if pkg_name == "com.google.android.gms" and op_name in ("RUN_IN_BACKGROUND", "RUN_ANY_IN_BACKGROUND"):
                guarded_lines.append(
                    f"{indent}# BLOCKED (unsafe on Google Play Services - breaks FCM push & causes WorkManager retry thrashing): {stripped}"
                )
                continue
            if pkg_name in protected_set:
                guarded_lines.append(
                    f"{indent}# BLOCKED (protected by active pinned monitoring rule): {stripped}"
                )
                continue
            if config_snapshot and op_name in ("RUN_IN_BACKGROUND", "RUN_ANY_IN_BACKGROUND") and (
                (op_name == "RUN_IN_BACKGROUND" and pkg_name in (bg_ign | any_ign))
                or (op_name == "RUN_ANY_IN_BACKGROUND" and pkg_name in any_ign)
            ):
                guarded_lines.append(
                    f"{indent}# SKIPPED (already restricted in this bugreport config): {stripped}"
                )
                continue
            if len(known_pkgs) >= 5 and "." in pkg_name and pkg_name != "com.google.android.gms" and pkg_name not in known_pkgs:
                guarded_lines.append(
                    f"{indent}# SKIPPED (package not found in this bugreport telemetry/config): {stripped}"
                )
                continue
        guarded_lines.append(ln)
    out = "\n".join(guarded_lines)

    def _collapse_all_skipped_fence(m):
        body = m.group(1)
        non_empty = [ln.strip() for ln in body.splitlines() if ln.strip()]
        if (
            non_empty
            and any("# SKIPPED (" in ln for ln in non_empty)
            and not any("# BLOCKED (" in ln for ln in non_empty)
            and all(ln.startswith("#") for ln in non_empty)
        ):
            return "*(ADB command omitted: target package is already restricted or absent in this bugreport.)*"
        return m.group(0)

    out = _RE_CODE_FENCE.sub(_collapse_all_skipped_fence, out)

    return out

def extract_uid_mapping(filepath):
    """Deeply extract mapping from UID (like u0a167 or 10167) to package name from bugreport file."""
    mapping = dict(PROTECTED_SYSTEM_UIDS)
    uid_regex_app = re.compile(r'app=\d+:([a-zA-Z0-9\._:]+)/(u\d+a\d+)')
    uid_regex_restr = re.compile(r'RestrictionLevel\{[^:]+:([a-zA-Z0-9\._:]+)/(u\d+a\d+)\}')
    uid_regex_slash = re.compile(r'([a-zA-Z0-9\._]+)/(u\d+a\d+)')
    uid_regex_wake = re.compile(r'Wake lock\s+(u\d+a\d+).*?@([a-zA-Z0-9_\.]+\.[a-zA-Z0-9_]{3,})/')
    uid_regex_pkg = re.compile(r'Package\s+\[([a-zA-Z0-9\._]+)\]')
    uid_regex_userid = re.compile(r'(?:userId|appId)=(\d+)')
    
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        current_pkg = None
        for line in f:
            if "Package [" in line:
                m_p = uid_regex_pkg.search(line)
                if m_p:
                    current_pkg = m_p.group(1)
            elif current_pkg:
                if "userId=" in line or "appId=" in line:
                    m_u = uid_regex_userid.search(line)
                    if m_u:
                        uid_num = m_u.group(1)
                        if uid_num.isdigit() and int(uid_num) >= 10000:
                            u_key = f'u0a{int(uid_num) - 10000}'
                            mapping[u_key] = current_pkg
                        if uid_num not in PROTECTED_SYSTEM_UIDS:
                            mapping[uid_num] = current_pkg
                        current_pkg = None
                elif not line.startswith("    ") and not line.startswith("\t"):
                    current_pkg = None

            if "app=" in line and "/" in line:
                match = uid_regex_app.search(line)
                if match:
                    pkg = match.group(1).split(":")[0]
                    mapping[match.group(2)] = pkg
            elif "RestrictionLevel" in line and "/" in line:
                match = uid_regex_restr.search(line)
                if match:
                    pkg = match.group(1).split(":")[0]
                    mapping[match.group(2)] = pkg
            elif "Wake lock " in line:
                match = uid_regex_wake.search(line)
                if match:
                    mapping[match.group(1)] = match.group(2)
            elif "/" in line and "u0a" in line:
                match = uid_regex_slash.search(line)
                if match and "." in match.group(1) and not match.group(1).startswith("u0"):
                    mapping[match.group(2)] = match.group(1)
    return mapping


def extract_batterystats(filepath):
    in_power_use = False
    in_wakelocks = False
    power_use_lines = []
    wakelock_lines = []
    header_lines = []
    
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        for _ in range(150):
            line = f.readline()
            if not line:
                break
            header_lines.append(line)
        f.seek(0)
        
        for line in f:
            if "Estimated power use (mAh):" in line:
                in_power_use = True
                in_wakelocks = False
            elif "All partial wake locks:" in line:
                in_power_use = False
                in_wakelocks = True
            elif "All wakeup reasons:" in line or line.startswith("DUMP OF SERVICE"):
                if in_power_use or in_wakelocks:
                    in_power_use = False
                    in_wakelocks = False
                    break
            
            if in_power_use:
                power_use_lines.append(line)
            elif in_wakelocks:
                wakelock_lines.append(line)
                
    device_info_str = extract_device_info(header_lines, power_use_lines)
    return power_use_lines, wakelock_lines, device_info_str


def extract_wakeup_reasons(filepath, max_lines=60):
    """Extract 'All wakeup reasons:' lines from a bugreport file."""
    wakeup_lines = []
    in_wakeups = False
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            if "All wakeup reasons:" in line:
                in_wakeups = True
                wakeup_lines.append(line)
                continue
            if in_wakeups:
                if (not line.strip()) or line.startswith("DUMP OF SERVICE") or "------ " in line or line.strip().startswith("All "):
                    if len(wakeup_lines) > 1:
                        break
                wakeup_lines.append(line)
                if len(wakeup_lines) >= max_lines:
                    break
    return wakeup_lines


def _parse_duration_ms(dur_str: str) -> int:
    """Parse Android batterystats duration strings (e.g. '1d 2h 3m 4s 567ms') into milliseconds."""
    if not dur_str:
        return 0
    total = 0
    for val, unit in re.findall(r'(\d+)\s*(d|h|m|s|ms)\b', dur_str):
        n = int(val)
        if unit == 'd':
            total += n * 86_400_000
        elif unit == 'h':
            total += n * 3_600_000
        elif unit == 'm':
            total += n * 60_000
        elif unit == 's':
            total += n * 1_000
        elif unit == 'ms':
            total += n
    return total


def _is_private_ipv4(ip: str) -> bool:
    """Return True if ip is an RFC1918 private IPv4 address."""
    parts = ip.split(".")
    if len(parts) != 4:
        return False
    try:
        a, b = int(parts[0]), int(parts[1])
    except ValueError:
        return False
    return a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168)


def _classify_wake_packet_hint(proto: str, src_ip: str, dst_port: Optional[int], count: int, zero_ack_count: int) -> str:
    """Classify a decoded wake packet source using standard IANA/RFC heuristics."""
    if dst_port == 5353:
        return "mDNS"
    if dst_port == 1900:
        return "SSDP/UPnP"
    if dst_port in (137, 138):
        return "NetBIOS"
    if dst_port == 5555:
        return "ADB-over-TCP"
    if proto == "UDP" and dst_port in (6666, 6667):
        return "IoT-UDP-broadcast"
    if (
        proto == "TCP"
        and _is_private_ipv4(src_ip)
        and dst_port is not None
        and dst_port >= 30000
        and zero_ack_count >= max(3, count // 2)
    ):
        return "persistent LAN TCP keepalive (e.g. Wireless ADB / local dev daemon)"
    if (
        proto == "TCP"
        and _is_private_ipv4(src_ip)
        and dst_port is not None
        and dst_port >= 30000
        and count >= 5
    ):
        return "LAN high-port TCP session (e.g. Wireless ADB / local transfer)"
    return ""


def _decode_dhd_rx_frame(hex_rows: Dict[str, str]) -> Optional[Dict[str, Any]]:
    """Decode an Ethernet + IPv4/TCP/UDP frame from Broadcom dhd 0000..0030 hex rows."""
    if not all(k in hex_rows for k in ("0000", "0010", "0020")):
        return None
    raw_bytes: List[int] = []
    for offset in ("0000", "0010", "0020", "0030"):
        row = hex_rows.get(offset)
        if not row:
            break
        parts = row.split()
        if offset != "0030" and len(parts) < 16:
            return None
        try:
            raw_bytes.extend(int(b, 16) for b in parts[:16])
        except ValueError:
            return None
    if len(raw_bytes) < 34:
        return None
    # EtherType 0x0800 (IPv4)
    if raw_bytes[12] != 0x08 or raw_bytes[13] != 0x00:
        return None
    ver = (raw_bytes[14] >> 4) & 0x0F
    ihl = (raw_bytes[14] & 0x0F) * 4
    if ver != 4 or ihl < 20:
        return None
    total_len = (raw_bytes[16] << 8) | raw_bytes[17]
    proto_num = raw_bytes[23]
    proto = {6: "TCP", 17: "UDP", 1: "ICMP"}.get(proto_num, f"IP-{proto_num}")
    src_ip = ".".join(str(b) for b in raw_bytes[26:30])
    dst_ip = ".".join(str(b) for b in raw_bytes[30:34])
    dst_port: Optional[int] = None
    is_zero_ack = False
    if proto in ("TCP", "UDP") and ihl == 20 and len(raw_bytes) >= 38:
        dst_port = (raw_bytes[36] << 8) | raw_bytes[37]
        if proto == "TCP" and len(raw_bytes) >= 48:
            tcp_flags = raw_bytes[47]
            is_zero_ack = (total_len == 40 and tcp_flags == 0x10)
    return {
        "proto": proto,
        "src_ip": src_ip,
        "dst_ip": dst_ip,
        "dst_port": dst_port,
        "is_zero_ack": is_zero_ack,
    }


def extract_batterystats_extras(filepath: str, uid_map: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Single-pass streaming extractor for stats_cycle, kernel_wakelocks, wakeup_attribution, daily_stats, and wifi multicast forensics."""
    stats_cycle: Dict[str, Any] = {}
    kernel_wakelocks: List[Dict[str, Any]] = []
    wakeup_attr_counts: Dict[str, Dict[str, Any]] = {}
    daily_stats: List[Dict[str, Any]] = []
    locks_held: List[Dict[str, Any]] = []
    seen_locks_held = set()
    mc_acq_by_pkg: Dict[str, Dict[str, Any]] = {}
    wlan_wake_reasons: Dict[str, Any] = {}
    hex_rows: Dict[str, str] = {}
    min_dhd_rx: Optional[List[int]] = None
    max_dhd_rx: Optional[List[int]] = None
    dhd_sample_count = 0
    pkt_agg: Dict[Tuple[str, str, str, Optional[int]], Dict[str, Any]] = {}

    seen_bs = False
    in_bs = False
    seen_wifi = False
    in_wifi = False
    in_mcast_mgr = False
    in_stats_header = False
    in_kernel_wl = False
    in_wakeup_events = False
    current_daily: Optional[Dict[str, Any]] = None

    kwl_re = re.compile(r'^\s*Kernel Wake lock\s+(.+?):\s+([^(]+?)\s+\((\d+)\s+times\)\s+realtime')
    attr_re = re.compile(r'^\s*Attribution:\s*([A-Za-z0-9_.-]+)\s*\[([^\]]*)\]')
    daily_re = re.compile(r'^\s*Daily from\s+(\S+)\s+to\s+(\S+):')
    mc_held_re = re.compile(r'Multicaster\{([^\s\}]+)\s+uid=(\d+)\}')
    mc_acq_re = re.compile(r'uid=(\d+),\s*lockTag=([^,]+),\s*packageName=([^,]+).*?durationMs=(\d+)')
    wlan_wake_re = re.compile(r'totalRxDataWake\s+(\d+)\s+rxUnicast\s+(\d+)\s+rxMulticast\s+(\d+)\s+rxBroadcast\s+(\d+)')
    dhd_hex_re = re.compile(r'\b(00[0-3]0):\s*((?:[0-9a-fA-F]{2}\s+){4,16})')
    dhd_rx_re = re.compile(r'\bunicast\s+(\d+)\s+mul?ticast\s+(\d+)\s+broadcast\s+(\d+)')

    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            if not in_bs and not in_wifi:
                m_hex = dhd_hex_re.search(line)
                if m_hex:
                    off = m_hex.group(1)
                    if off == "0000":
                        hex_rows = {"0000": m_hex.group(2).strip()}
                    else:
                        hex_rows[off] = m_hex.group(2).strip()
                elif "unicast " in line and "broadcast " in line:
                    m_rx = dhd_rx_re.search(line)
                    if m_rx:
                        u, m_cnt, b_cnt = int(m_rx.group(1)), int(m_rx.group(2)), int(m_rx.group(3))
                        if min_dhd_rx is None or max_dhd_rx is None:
                            min_dhd_rx = [u, m_cnt, b_cnt]
                            max_dhd_rx = [u, m_cnt, b_cnt]
                        else:
                            min_dhd_rx[0] = min(min_dhd_rx[0], u)
                            min_dhd_rx[1] = min(min_dhd_rx[1], m_cnt)
                            min_dhd_rx[2] = min(min_dhd_rx[2], b_cnt)
                            max_dhd_rx[0] = max(max_dhd_rx[0], u)
                            max_dhd_rx[1] = max(max_dhd_rx[1], m_cnt)
                            max_dhd_rx[2] = max(max_dhd_rx[2], b_cnt)
                        dhd_sample_count += 1
                        decoded = _decode_dhd_rx_frame(hex_rows)
                        if decoded:
                            pkey = (decoded["proto"], decoded["src_ip"], decoded["dst_ip"], decoded["dst_port"])
                            ent = pkt_agg.setdefault(pkey, {
                                "proto": decoded["proto"],
                                "src_ip": decoded["src_ip"],
                                "dst_ip": decoded["dst_ip"],
                                "dst_port": decoded["dst_port"],
                                "count": 0,
                                "zero_ack_count": 0,
                            })
                            ent["count"] += 1
                            if decoded["is_zero_ack"]:
                                ent["zero_ack_count"] += 1
                        hex_rows.clear()
            if line.startswith("DUMP OF SERVICE ") and "batterystats" not in line:
                in_bs = False
                in_stats_header = False
                in_kernel_wl = False
                in_wakeup_events = False
                if current_daily is not None:
                    daily_stats.append(current_daily)
                    current_daily = None
                if "wifi:" in line:
                    in_wifi = True
                    seen_wifi = True
                    in_mcast_mgr = False
                    continue
                else:
                    in_wifi = False
                    in_mcast_mgr = False
                    if seen_bs and seen_wifi:
                        break
                    continue

            if not in_bs and not in_wifi:
                if "DUMP OF SERVICE batterystats" in line or "Statistics since last charge:" in line or "CPU wakeup stats:" in line:
                    in_bs = True
                    seen_bs = True
                elif "Dump of WifiMulticastLockManager" in line or line.startswith("Wlan Wake Reasons:"):
                    in_wifi = True
                    seen_wifi = True
                else:
                    continue

            if in_wifi:
                if "Dump of WifiMulticastLockManager" in line:
                    in_mcast_mgr = True
                    continue
                if "Wlan Wake Reasons:" in line:
                    in_mcast_mgr = False
                    m_wlan = wlan_wake_re.search(line)
                    if m_wlan:
                        total_rx = int(m_wlan.group(1))
                        rx_uni = int(m_wlan.group(2))
                        rx_mcast = int(m_wlan.group(3))
                        rx_bcast = int(m_wlan.group(4))
                        wlan_wake_reasons = {
                            "total_rx_data_wake": total_rx,
                            "rx_unicast": rx_uni,
                            "rx_multicast": rx_mcast,
                            "rx_broadcast": rx_bcast,
                            "broadcast_multicast_pct": round(((rx_mcast + rx_bcast) / max(1, total_rx)) * 100.0, 1) if total_rx > 0 else 0.0,
                        }
                    continue
                if in_mcast_mgr:
                    m_mc = mc_held_re.search(line)
                    if m_mc:
                        tag = m_mc.group(1).strip()
                        raw_uid = int(m_mc.group(2))
                        u_key = f"u0a{raw_uid - 10000}" if raw_uid >= 10000 else str(raw_uid)
                        if (u_key, tag) not in seen_locks_held:
                            seen_locks_held.add((u_key, tag))
                            pkg = (uid_map or {}).get(u_key) or u_key
                            locks_held.append({
                                "tag": tag,
                                "uid": u_key,
                                "raw_uid": raw_uid,
                                "package": pkg,
                                "friendly": get_friendly_label(pkg),
                            })
                        continue
                    m_acq = mc_acq_re.search(line)
                    if m_acq:
                        tag = m_acq.group(2).strip()
                        pkg = m_acq.group(3).strip()
                        dur_ms = int(m_acq.group(4))
                        ent = mc_acq_by_pkg.setdefault(pkg, {"package": pkg, "friendly": get_friendly_label(pkg), "count": 0, "total_ms": 0, "tags": []})
                        ent["count"] += 1
                        ent["total_ms"] += dur_ms
                        if tag not in ent["tags"] and len(ent["tags"]) < 4:
                            ent["tags"].append(tag)
                        continue
                continue

            stripped = line.strip()

            # 1. Statistics since last charge header
            if line.startswith("Statistics since last charge:"):
                in_stats_header = True
                continue
            if in_stats_header:
                if not stripped or "CONNECTIVITY POWER SUMMARY" in line:
                    in_stats_header = False
                else:
                    if "currently on battery:" in line:
                        stats_cycle["currently_on_battery"] = "true" in line.lower()
                    elif line.strip().startswith("Time on battery:"):
                        dur_part = line.split(":", 1)[1].split("(")[0].strip()
                        stats_cycle["time_on_battery_str"] = dur_part
                        stats_cycle["time_on_battery_ms"] = _parse_duration_ms(dur_part)
                    elif line.strip().startswith("Time on battery screen off:"):
                        dur_part = line.split(":", 1)[1].split("(")[0].strip()
                        stats_cycle["screen_off_time_ms"] = _parse_duration_ms(dur_part)
                    elif line.strip().startswith("Start clock time:"):
                        raw_start = line.split(":", 1)[1].strip()
                        m_st = re.match(r'^(\d{4})-(\d{2})-(\d{2})-(\d{2})-(\d{2})-(\d{2})$', raw_start)
                        if m_st:
                            stats_cycle["start_clock_time"] = (
                                f"{m_st.group(1)}-{m_st.group(2)}-{m_st.group(3)} "
                                f"{m_st.group(4)}:{m_st.group(5)}:{m_st.group(6)}"
                            )
                        else:
                            stats_cycle["start_clock_time"] = raw_start
                    elif line.strip().startswith("Discharge:"):
                        m_dis = re.search(r'([\d\.]+)\s*mAh', line)
                        if m_dis:
                            stats_cycle["discharge_mah"] = float(m_dis.group(1))
                    elif line.strip().startswith("Screen off discharge:"):
                        m_sdis = re.search(r'([\d\.]+)\s*mAh', line)
                        if m_sdis:
                            stats_cycle["screen_off_discharge_mah"] = float(m_sdis.group(1))

            # 2. All kernel wake locks
            if "All kernel wake locks:" in line:
                in_kernel_wl = True
                continue
            if in_kernel_wl:
                if not stripped or line.strip().startswith("All ") or line.startswith("DUMP OF SERVICE"):
                    in_kernel_wl = False
                else:
                    m_kwl = kwl_re.match(line)
                    if m_kwl:
                        dur_str = m_kwl.group(2).strip()
                        kernel_wakelocks.append({
                            "name": m_kwl.group(1).strip(),
                            "duration_str": dur_str,
                            "duration_ms": _parse_duration_ms(dur_str),
                            "count": int(m_kwl.group(3)),
                        })

            # 3. CPU wakeup attribution (Wifi [] vs Wifi [u0a...])
            if stripped == "Wakeup events:":
                in_wakeup_events = True
                continue
            if in_wakeup_events:
                if line and not line.startswith("    ") and not line.startswith("\t"):
                    in_wakeup_events = False
                else:
                    m_attr = attr_re.match(line)
                    if m_attr:
                        subsys = m_attr.group(1).strip()
                        uids_raw = m_attr.group(2).strip()
                        entry = wakeup_attr_counts.setdefault(subsys, {
                            "total": 0,
                            "unattributed": 0,
                            "attributed": 0,
                            "uid_counts": Counter(),
                        })
                        entry["total"] += 1
                        if not uids_raw:
                            entry["unattributed"] += 1
                        else:
                            entry["attributed"] += 1
                            for u_part in uids_raw.split(","):
                                u_tok = u_part.strip().split()[0] if u_part.strip() else ""
                                if u_tok:
                                    entry["uid_counts"][u_tok] += 1

            # 4. Daily stats blocks
            m_d = daily_re.match(line)
            if m_d:
                if current_daily:
                    daily_stats.append(current_daily)
                current_daily = {
                    "from": m_d.group(1),
                    "to": m_d.group(2),
                    "discharge_step_count": 0,
                }
                continue
            if current_daily is not None:
                if stripped.startswith("#") and ":" in stripped:
                    current_daily["discharge_step_count"] += 1
                elif line.startswith("Statistics since last charge:") or line.startswith("DUMP OF SERVICE"):
                    daily_stats.append(current_daily)
                    current_daily = None

    if current_daily is not None:
        daily_stats.append(current_daily)

    kernel_wakelocks.sort(key=lambda x: x["duration_ms"], reverse=True)
    wakeup_attribution: Dict[str, Any] = {}
    for subsys, info in wakeup_attr_counts.items():
        wakeup_attribution[subsys] = {
            "total": info["total"],
            "unattributed": info["unattributed"],
            "attributed": info["attributed"],
            "top_uids": dict(info["uid_counts"].most_common(10)),
        }

    recent_acq = sorted(mc_acq_by_pkg.values(), key=lambda x: (x["total_ms"], x["count"]), reverse=True)[:8]
    dhd_rx_wake_delta: Dict[str, Any] = {}
    if (dhd_sample_count >= 2 and min_dhd_rx and max_dhd_rx) or pkt_agg:
        du = max(0, (max_dhd_rx[0] - min_dhd_rx[0])) if (min_dhd_rx and max_dhd_rx) else 0
        dm = max(0, (max_dhd_rx[1] - min_dhd_rx[1])) if (min_dhd_rx and max_dhd_rx) else 0
        db_cnt = max(0, (max_dhd_rx[2] - min_dhd_rx[2])) if (min_dhd_rx and max_dhd_rx) else 0
        dtot = du + dm + db_cnt
        top_pkts = []
        for ent in sorted(pkt_agg.values(), key=lambda x: x["count"], reverse=True)[:5]:
            hint = _classify_wake_packet_hint(
                ent["proto"], ent["src_ip"], ent["dst_port"], ent["count"], ent["zero_ack_count"]
            )
            item = dict(ent)
            if hint:
                item["service_hint"] = hint
            top_pkts.append(item)
        dhd_rx_wake_delta = {
            "sample_count": dhd_sample_count,
            "delta_unicast": du,
            "delta_multicast": dm,
            "delta_broadcast": db_cnt,
            "delta_total": dtot,
            "delta_unicast_pct": round((du / dtot) * 100.0, 1) if dtot > 0 else 0.0,
            "delta_broadcast_multicast_pct": round(((dm + db_cnt) / dtot) * 100.0, 1) if dtot > 0 else 0.0,
            "top_wake_packets": top_pkts,
        }
    wifi_multicast_forensics: Dict[str, Any] = {}
    if locks_held or recent_acq or wlan_wake_reasons or dhd_rx_wake_delta:
        wifi_multicast_forensics = {
            "locks_held": locks_held[:12],
            "recent_acquisitions": recent_acq,
            "wlan_wake_reasons": wlan_wake_reasons,
            "dhd_rx_wake_delta": dhd_rx_wake_delta,
        }

    return {
        "stats_cycle": stats_cycle,
        "kernel_wakelocks": kernel_wakelocks[:15],
        "wakeup_attribution": wakeup_attribution,
        "daily_stats": daily_stats[-2:],
        "wifi_multicast_forensics": wifi_multicast_forensics,
    }


STANDBY_BUCKET_LABELS = {
    "5": "EXEMPTED",
    "10": "ACTIVE",
    "20": "WORKING_SET",
    "30": "FREQUENT",
    "40": "RARE",
    "45": "RESTRICTED",
    "50": "NEVER",
}

POWER_CRITICAL_SETTINGS_KEYS = {
    "mobile_data_always_on",
    "wifi_scan_always_enabled",
    "ble_scan_always_enabled",
    "doze_always_on",
    "doze_enabled",
    "doze_tilt_gesture",
    "doze_tap_screen_gesture",
    "double_tap_to_wake",
    "ambient_tilt_to_wake",
    "ambient_touch_to_wake",
    "preferred_network_mode",
    "screen_off_timeout",
    "low_power_trigger_level",
    "app_standby_enabled",
    "adaptive_connectivity_wifi_enabled",
    "location_mode",
    "bluetooth_on",
    "auto_wifi",
    "peak_refresh_rate",
    "cell_on",
}


def extract_bugreport_config_snapshot(filepath):
    """Extract point-in-time AppOps, Doze, Standby Buckets, Settings, and NetPolicy directly from a bugreport."""
    tracked_ops = {
        "RUN_IN_BACKGROUND",
        "RUN_ANY_IN_BACKGROUND",
        "WAKE_LOCK",
        "START_FOREGROUND",
        "ACCESS_FINE_LOCATION",
        "ACCESS_COARSE_LOCATION",
    }

    appops_packages = {}
    doze = {
        "deep_enabled": None,
        "light_enabled": None,
        "whitelist_user_apps": [],
        "whitelist_system_apps_count": 0,
        "timers": {},
    }
    standby_buckets = {}
    settings = {"global": {}, "secure": {}, "system": {}}
    netpolicy = {"restrict_background": None, "restricted_uids": []}

    active_service = None
    current_appops_pkg = None
    in_doze_user_wl = False
    in_doze_sys_wl = False
    current_settings_ns = "global"

    re_svc = re.compile(r'^(?:------\s+)?DUMP OF SERVICE(?:\s+CRITICAL|\s+HIGH)?\s+([a-zA-Z0-9_\.\-]+)')
    re_pkg = re.compile(r'^\s*Package\s+([a-zA-Z0-9\._]+):')
    re_op = re.compile(r'^\s*(RUN_IN_BACKGROUND|RUN_ANY_IN_BACKGROUND|WAKE_LOCK|START_FOREGROUND|ACCESS_FINE_LOCATION|ACCESS_COARSE_LOCATION)\s*(?:\((allow|ignore|deny|default|foreground)\)|:\s*mode=([a-z]+))')
    re_bucket = re.compile(r'package=([a-zA-Z0-9\._]+)\b.*?\bbucket=(\d+)')
    re_setting_line = re.compile(r'_id:\S+\s+name:([a-zA-Z0-9_\.\-]+)\s+.*?value:([^\s]+)')

    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            if line.startswith("DUMP OF SERVICE") or line.startswith("------ DUMP OF SERVICE"):
                m_svc = re_svc.search(line)
                if m_svc:
                    svc = m_svc.group(1).strip().lower()
                    active_service = svc if svc in ("appops", "deviceidle", "usagestats", "settings", "netpolicy") else None
                    current_appops_pkg = None
                    in_doze_user_wl = False
                    in_doze_sys_wl = False
                continue

            if active_service and line.startswith("------ ") and "was the duration of" in line:
                active_service = None
                continue

            if not active_service:
                continue

            if active_service == "appops":
                m_p = re_pkg.match(line)
                if m_p:
                    current_appops_pkg = m_p.group(1)
                    continue
                if current_appops_pkg:
                    m_op = re_op.match(line)
                    if m_op:
                        op_name = m_op.group(1)
                        mode = (m_op.group(2) or m_op.group(3) or "").lower()
                        if op_name in tracked_ops and mode:
                            appops_packages.setdefault(current_appops_pkg, {})[op_name] = mode

            elif active_service == "deviceidle":
                s = line.strip()
                sl = s.lower()
                if "mdeepenabled=true" in sl:
                    doze["deep_enabled"] = True
                elif "mdeepenabled=false" in sl:
                    doze["deep_enabled"] = False
                if "mlightenabled=true" in sl:
                    doze["light_enabled"] = True
                elif "mlightenabled=false" in sl:
                    doze["light_enabled"] = False

                if "whitelist user apps:" in sl:
                    in_doze_user_wl = True
                    in_doze_sys_wl = False
                    continue
                elif "whitelist system apps:" in sl or "whitelist (except idle) system apps:" in sl:
                    in_doze_sys_wl = True
                    in_doze_user_wl = False
                    continue
                elif "whitelist" in sl and ("app ids:" in sl or "temp" in sl):
                    in_doze_user_wl = False
                    in_doze_sys_wl = False
                    continue
                elif "=" in s and (s.startswith("m") or s.startswith("light_idle_to") or s.startswith("idle_to") or s.startswith("quick_doze_delay_to")):
                    in_doze_user_wl = False
                    in_doze_sys_wl = False
                    for timer_k in ("light_idle_to", "idle_to", "quick_doze_delay_to"):
                        if s.startswith(f"{timer_k}="):
                            doze["timers"][timer_k] = s.split("=", 1)[1].strip()
                    continue

                if in_doze_user_wl and s:
                    pkg = s.split()[0]
                    if "." in pkg and pkg not in doze["whitelist_user_apps"]:
                        doze["whitelist_user_apps"].append(pkg)
                elif in_doze_sys_wl and s:
                    pkg = s.split()[0]
                    if "." in pkg:
                        doze["whitelist_system_apps_count"] += 1

            elif active_service == "usagestats":
                if "package=" in line and "bucket=" in line:
                    m_b = re_bucket.search(line)
                    if m_b:
                        pkg, b_code = m_b.group(1), m_b.group(2)
                        standby_buckets[pkg] = {
                            "code": int(b_code),
                            "label": STANDBY_BUCKET_LABELS.get(b_code, f"BUCKET_{b_code}")
                        }

            elif active_service == "settings":
                su = line.strip().upper()
                if "GLOBAL SETTINGS" in su:
                    current_settings_ns = "global"
                    continue
                elif "SECURE SETTINGS" in su:
                    current_settings_ns = "secure"
                    continue
                elif "SYSTEM SETTINGS" in su:
                    current_settings_ns = "system"
                    continue

                m_st = re_setting_line.search(line)
                if m_st:
                    k, v = m_st.group(1), m_st.group(2)
                    if k in POWER_CRITICAL_SETTINGS_KEYS:
                        settings[current_settings_ns][k] = v
                elif "=" in line and not line.strip().startswith("_id:"):
                    k, v = line.strip().split("=", 1)
                    k = k.strip()
                    if k in POWER_CRITICAL_SETTINGS_KEYS:
                        settings[current_settings_ns][k] = v.strip()

            elif active_service == "netpolicy":
                sl = line.strip().lower()
                if "restrictbackground=" in sl or "mrestrictbackground=" in sl:
                    netpolicy["restrict_background"] = ("true" in sl)

    run_in_bg_ignore = sorted([p for p, ops in appops_packages.items() if ops.get("RUN_IN_BACKGROUND") == "ignore"])
    run_any_in_bg_ignore = sorted([p for p, ops in appops_packages.items() if ops.get("RUN_ANY_IN_BACKGROUND") == "ignore"])
    wake_lock_ignore = sorted([p for p, ops in appops_packages.items() if ops.get("WAKE_LOCK") == "ignore"])
    run_in_bg_allow = sorted([p for p, ops in appops_packages.items() if ops.get("RUN_IN_BACKGROUND") == "allow"])

    has_any_data = bool(
        appops_packages
        or doze["deep_enabled"] is not None
        or doze["whitelist_user_apps"]
        or standby_buckets
        or any(settings.values())
        or netpolicy["restrict_background"] is not None
    )
    if not has_any_data:
        return {}

    return {
        "source": "bugreport",
        "settings": settings,
        "doze": doze,
        "appops": {
            "run_in_background_ignore": run_in_bg_ignore,
            "run_any_in_background_ignore": run_any_in_bg_ignore,
            "wake_lock_ignore": wake_lock_ignore,
            "run_in_background_allow": run_in_bg_allow,
            "packages": appops_packages,
        },
        "standby_buckets": standby_buckets,
        "netpolicy": netpolicy,
    }


def parse_structured_telemetry(
    power_lines,
    wake_lines,
    wakeup_reason_lines=None,
    uid_map=None,
    extras=None,
    timeline_rollups=None,
):
    """Parse raw batterystats power, wakelocks, and wakeup reasons into unit-explicit structured telemetry (1x)."""
    uid_map = uid_map or {}
    capacity_mah = None
    computed_drain_mah = None
    actual_drain_mah = None

    global_hardware = {}
    screen_on_hardware = {}
    screen_off_hardware = {}
    apps = []

    hw_regex = re.compile(r'^\s+([a-zA-Z_]+):\s+([\d\.]+)')
    uid_header_regex = re.compile(r'^\s*(?:UID|Uid)\s+([^:]+):\s*([\d\.]+)(.*)$')
    cap_regex = re.compile(r'Capacity:\s*([\d\.]+),\s*Computed drain:\s*([\d\.]+),\s*actual drain:\s*([\d\.]+)')

    section_mode = None  # 'global' | 'screen_on' | 'screen_off' | 'other' | 'uids'
    current_app = None

    def _extract_state_val(line_str, key):
        m = re.search(rf'\b{re.escape(key)}:\s*([\d\.]+)', line_str)
        return float(m.group(1)) if m else 0.0

    def _extract_metric_val(line_str, key):
        m = re.search(rf'\b{re.escape(key)}=([\d\.]+)', line_str)
        return float(m.group(1)) if m else 0.0

    def _extract_metric_dur(line_str, key):
        m = re.search(rf'\b{re.escape(key)}=[\d\.]+\s*\(([^)]+)\)', line_str)
        return m.group(1) if m else ""

    for line in power_lines or []:
        s = line.strip()
        if not s:
            continue
        if s.startswith("Per-app ") or s.startswith("All kernel wake locks:") or s.startswith("All partial wake locks:"):
            break
        if "packets over" in s:
            continue

        m_cap = cap_regex.search(line)
        if m_cap:
            capacity_mah = float(m_cap.group(1))
            computed_drain_mah = float(m_cap.group(2))
            actual_drain_mah = float(m_cap.group(3))
            continue

        m_uid = uid_header_regex.match(line)
        if m_uid:
            section_mode = "uids"
            raw_uid = m_uid.group(1).strip()
            total_mah = float(m_uid.group(2))
            rest = m_uid.group(3) or ""
            pkg = uid_map.get(raw_uid, raw_uid)
            friendly = STANDARD_COMPONENTS.get(raw_uid) or STANDARD_COMPONENTS.get(raw_uid.lower()) or get_friendly_label(pkg)
            current_app = {
                "uid": raw_uid,
                "package": pkg,
                "friendly": friendly,
                "total_mah": round(total_mah, 3),
                "fg_mah": round(_extract_state_val(rest, "fg"), 3),
                "bg_mah": round(_extract_state_val(rest, "bg"), 3),
                "fgs_mah": round(_extract_state_val(rest, "fgs"), 3),
                "cached_mah": round(_extract_state_val(rest, "cached"), 3),
                "screen_off_mah": 0.0,
                "screen_off_breakdown": {},
            }
            apps.append(current_app)
            continue

        if section_mode == "uids" and current_app is not None:
            if s.startswith("(on battery, screen off/doze)"):
                breakdown = {}
                for k in ("cpu", "mobile_radio", "wifi", "wakelock", "gnss", "camera", "sensors"):
                    v = _extract_metric_val(s, k)
                    if v > 0:
                        breakdown[k] = round(v, 3)
                        dur = _extract_metric_dur(s, k)
                        if dur:
                            breakdown[f"{k}_duration"] = dur
                current_app["screen_off_breakdown"] = breakdown
                current_app["screen_off_mah"] = round(
                    sum(v for k, v in breakdown.items() if isinstance(v, (int, float))), 3
                )
            continue

        # Global & hardware sub-bucket headers (before UIDs start)
        if s == "Global":
            section_mode = "global"
            continue
        elif s.startswith("(on battery, screen on)"):
            section_mode = "screen_on"
            continue
        elif s.startswith("(on battery, screen off/doze)"):
            section_mode = "screen_off"
            continue
        elif s.startswith("(not on battery"):
            section_mode = "other"
            continue

        m_hw = hw_regex.match(line)
        if m_hw:
            comp = m_hw.group(1)
            if comp.lower() in ("capacity", "computed", "total", "starts"):
                continue
            val = float(m_hw.group(2))
            if section_mode == "global":
                global_hardware[comp] = round(val, 3)
            elif section_mode == "screen_on":
                screen_on_hardware[comp] = round(val, 3)
            elif section_mode == "screen_off":
                screen_off_hardware[comp] = round(val, 3)

    # Sort apps descending and keep top 60
    apps_sorted = sorted(apps, key=lambda a: a["total_mah"], reverse=True)[:60]

    # Parse partial wake locks
    partial_wakelocks = []
    re_wl = re.compile(r'^\s*Wake lock\s+([^\s:]+)\s+(.+?):\s+([^\(]+?)\s+\((\d+)\s+times\)')
    for line in wake_lines or []:
        m_wl = re_wl.match(line)
        if m_wl:
            raw_uid = m_wl.group(1).strip()
            tag = m_wl.group(2).strip()
            dur = m_wl.group(3).strip()
            cnt = int(m_wl.group(4))
            pkg = uid_map.get(raw_uid, raw_uid)
            friendly = STANDARD_COMPONENTS.get(raw_uid) or get_friendly_label(pkg)
            partial_wakelocks.append({
                "uid": raw_uid,
                "package": pkg,
                "friendly": friendly,
                "tag": tag,
                "duration_str": dur,
                "count": cnt,
            })
            if len(partial_wakelocks) >= 40:
                break

    # Parse wakeup reasons
    wakeup_reasons = []
    re_wr = re.compile(r'^\s*Wakeup reason\s+(.+?):\s+([^\(]+?)\s+\((\d+)\s+times\)')
    for line in wakeup_reason_lines or []:
        m_wr = re_wr.match(line)
        if m_wr:
            wakeup_reasons.append({
                "reason": m_wr.group(1).strip(),
                "duration_str": m_wr.group(2).strip(),
                "count": int(m_wr.group(3)),
            })
            if len(wakeup_reasons) >= 25:
                break

    result = {
        "capacity_mah": capacity_mah,
        "computed_drain_mah": computed_drain_mah,
        "actual_drain_mah": actual_drain_mah,
        "global_hardware": global_hardware,
        "screen_on_hardware": screen_on_hardware,
        "screen_off_hardware": screen_off_hardware,
        "apps": apps_sorted,
        "partial_wakelocks": partial_wakelocks,
        "wakeup_reasons": wakeup_reasons,
    }
    if extras and isinstance(extras, dict):
        result["stats_cycle"] = extras.get("stats_cycle") or {}
        result["kernel_wakelocks"] = extras.get("kernel_wakelocks") or []
        result["wakeup_attribution"] = extras.get("wakeup_attribution") or {}
        result["daily_stats"] = extras.get("daily_stats") or []
        mc_for = extras.get("wifi_multicast_forensics") or {}
        if mc_for and uid_map:
            for lh in mc_for.get("locks_held") or []:
                u_k = lh.get("uid")
                if u_k and u_k in uid_map:
                    lh["package"] = uid_map[u_k]
                    lh["friendly"] = get_friendly_label(uid_map[u_k])
        result["wifi_multicast_forensics"] = mc_for
    if timeline_rollups and isinstance(timeline_rollups, dict):
        result["timeline_rollups"] = timeline_rollups
    return result

def _resolve_history_start_year(
    filepath: str,
    base_year: Optional[str] = None,
    reference_ts: Optional[str] = None,
) -> int:
    """Resolve the starting calendar year for Android Battery History (which omits years)."""
    ref_year: Optional[int] = None
    ref_month: Optional[int] = None
    if reference_ts:
        m_ref = re.search(r"(\d{4})\D+(\d{1,2})", str(reference_ts))
        if m_ref:
            ref_year = int(m_ref.group(1))
            ref_m_cand = int(m_ref.group(2))
            if 1 <= ref_m_cand <= 12:
                ref_month = ref_m_cand

    if base_year is not None and str(base_year).isdigit():
        end_year = int(base_year)
    elif ref_year is not None:
        end_year = ref_year
    else:
        end_year = datetime.now().year

    history_regex = re.compile(r'^\s+(\d{2}-\d{2}\s\d{2}:\d{2}:\d{2}\.\d{3})\s+(\d{3})\s+[a-f0-9]{8}')
    in_history = False
    prev_month: Optional[int] = None
    last_month: Optional[int] = None
    year_wraps = 0

    def _scan_stream(f) -> None:
        nonlocal in_history, prev_month, last_month, year_wraps
        for line in f:
            if isinstance(line, bytes):
                line = line.decode("utf-8", errors="ignore")
            if "Battery History" in line:
                in_history = True
                continue
            if in_history and (line.startswith("Per-PID Stats:") or line.startswith("DUMP OF SERVICE")):
                break
            if not in_history:
                continue
            if len(line) > 25 and line[2:4].isdigit() and line[4] == '-':
                match = history_regex.search(line)
                if match:
                    month_num = int(match.group(1)[:2])
                    if prev_month == 12 and month_num == 1:
                        year_wraps += 1
                    prev_month = month_num
                    last_month = month_num

    if str(filepath).endswith(".zip"):
        try:
            with zipfile.ZipFile(filepath, "r") as z:
                for name in z.namelist():
                    if name.endswith(".txt") and ("bugreport" in name or name.startswith("bugreport-")):
                        with z.open(name) as f:
                            _scan_stream(io.TextIOWrapper(f, encoding="utf-8", errors="ignore"))
                        break
        except Exception:
            pass
    else:
        try:
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                _scan_stream(f)
        except Exception:
            pass

    if ref_month == 1 and last_month == 12:
        end_year -= 1
    return end_year - year_wraps


def extract_timeline_events(filepath, base_year=None, reference_ts=None):
    """Extract all timestamped Battery History events (wakelocks, wakeups, jobs, syncs, gps, screen, running)."""
    events = []
    in_history = False
    cur_year = _resolve_history_start_year(filepath, base_year=base_year, reference_ts=reference_ts)
    prev_month = None
    history_regex = re.compile(r'^\s+(\d{2}-\d{2}\s\d{2}:\d{2}:\d{2}\.\d{3})\s+(\d{3})\s+[a-f0-9]{8}')

    def _process_file(f):
        nonlocal in_history, events, cur_year, prev_month
        for line in f:
            if isinstance(line, bytes):
                line = line.decode('utf-8', errors='ignore')
            if "Battery History" in line:
                in_history = True
            elif in_history and (line.startswith("Per-PID Stats:") or line.startswith("DUMP OF SERVICE")):
                break

            if in_history and len(line) > 25 and line[2:4].isdigit() and line[4] == '-':
                match = history_regex.search(line)
                if match:
                    ts_md_hms = match.group(1)
                    month_num = int(ts_md_hms[:2])
                    if prev_month == 12 and month_num == 1:
                        cur_year += 1
                    prev_month = month_num
                    time_str = f"{cur_year}-" + ts_md_hms
                    lvl = int(match.group(2))
                    tokens = line.split()
                    events.append({
                        "time_str": time_str,
                        "level": lvl,
                        "tokens": tokens[3:] if len(tokens) > 3 else []
                    })

    if str(filepath).endswith(".zip"):
        try:
            with zipfile.ZipFile(filepath, "r") as z:
                for name in z.namelist():
                    if name.endswith(".txt") and ("bugreport" in name or name.startswith("bugreport-")):
                        with z.open(name) as f:
                            text_f = io.TextIOWrapper(f, encoding='utf-8', errors='ignore')
                            _process_file(text_f)
                        break
        except Exception:
            pass
    else:
        try:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                _process_file(f)
        except Exception:
            pass

    return events


def compact_timeline_events(events, max_events=2500):
    """Filter raw Battery History events to only battery/screen/wakelock/alarm/job/gps transitions for compact DB persistence."""
    if not events:
        return []
    keep_prefixes = ("+wake_lock=", "wakeupap=", "+job=", "+sync=", "+gps")
    keep_exact = {"+screen", "-screen", "+charging", "-charging", "status=charging", "status=discharging"}
    compacted = []
    for ev in events:
        tokens = ev.get("tokens", [])
        filtered = [t for t in tokens if t in keep_exact or t.startswith(keep_prefixes)]
        if filtered:
            compacted.append({
                "time_str": ev.get("time_str"),
                "level": ev.get("level"),
                "tokens": filtered,
            })
    if len(compacted) > max_events:
        compacted = compacted[-max_events:]
    return compacted


_WIFI_WAKE_KEYWORDS = (
    "dhdpcie_host_wake",
    "wlan_rx_wake",
    "wlan_oob_irq_wake",
    "wlan_txfl_wake",
    "wlan_wake",
    "qrtr_ws",
)


def extract_timeline_rollups(
    filepath: str,
    base_year: Optional[str] = None,
    uid_map: Optional[Dict[str, str]] = None,
    reference_ts: Optional[str] = None,
) -> Dict[str, Any]:
    """Streaming 100%-coverage Battery History rollup into 15-minute buckets plus wakeupap burst detection."""
    uid_map = uid_map or {}
    history_regex = re.compile(r'^\s+(\d{2}-\d{2}\s\d{2}:\d{2}:\d{2}\.\d{3})\s+(\d{3})\s+[a-f0-9]{8}\s*(.*)$')
    wake_reason_re = re.compile(r'wake_reason=\d+:"([^"]+)"')
    charge_re = re.compile(r'\bcharge=(\d+)')
    wakeupap_re = re.compile(r'\bwakeupap=(u\d+a\d+|\d+)')
    wakelock_re = re.compile(r'\+wake_lock=(u\d+a\d+|\d+)')
    job_re = re.compile(r'\+job=(u\d+a\d+|\d+)')
    sync_re = re.compile(r'\+sync=(u\d+a\d+|\d+)')
    gps_re = re.compile(r'\+gps(?:=(u\d+a\d+|\d+))?')
    wifi_on_re = re.compile(r'(?:^|\s)([+-])wifi(?:\s|$)')
    wifi_suppl_re = re.compile(r'\bwifi_suppl=(\S+)')

    buckets: Dict[str, Dict[str, Any]] = {}
    uid_wakeupap_times: Dict[str, List[datetime]] = {}

    in_history = False
    total_rows = 0
    first_ts: Optional[str] = None
    last_ts: Optional[str] = None
    prev_dt: Optional[datetime] = None
    prev_month: Optional[int] = None
    cur_year = _resolve_history_start_year(filepath, base_year=base_year, reference_ts=reference_ts)

    is_running = False
    is_screen_on = False
    is_charging = False
    is_cell_off = False
    is_wifi_multicast = False
    is_wifi_on = False
    is_wifi_connected = False

    def _get_bucket(bkey: str) -> Dict[str, Any]:
        b = buckets.get(bkey)
        if b is None:
            b = {
                "bucket_start": bkey,
                "cpu_awake_ms": 0,
                "cpu_awake_screen_off_ms": 0,
                "screen_on_ms": 0,
                "cellular_off_ms": 0,
                "wifi_multicast_ms": 0,
                "wifi_on_ms": 0,
                "wifi_connected_ms": 0,
                "wifi_wake_count": 0,
                "suspend_abort_count": 0,
                "cell_high_tx_count": 0,
                "cell_high_tx_suppressed_count": 0,
                "charge_start_mah": None,
                "charge_end_mah": None,
                "wake_reasons": Counter(),
                "app_events": {},
            }
            buckets[bkey] = b
        return b

    def _add_spanned_duration(t0: datetime, t1: datetime, field: str) -> None:
        total_ms = int((t1 - t0).total_seconds() * 1000)
        if total_ms <= 0 or total_ms > 14_400_000:
            return
        cur = t0
        while cur < t1:
            cur_b_start = cur.replace(minute=(cur.minute // 15) * 15, second=0, microsecond=0)
            next_b_start = cur_b_start + timedelta(minutes=15)
            seg_end = min(t1, next_b_start)
            seg_ms = int((seg_end - cur).total_seconds() * 1000)
            if seg_ms > 0:
                _get_bucket(cur_b_start.strftime("%Y-%m-%d %H:%M"))[field] += seg_ms
            cur = seg_end

    def _process_stream(f):
        nonlocal in_history, total_rows, first_ts, last_ts, prev_dt, prev_month, cur_year
        nonlocal is_running, is_screen_on, is_charging, is_cell_off, is_wifi_multicast, is_wifi_on, is_wifi_connected
        for line in f:
            if isinstance(line, bytes):
                line = line.decode("utf-8", errors="ignore")
            if "Battery History" in line:
                in_history = True
                continue
            if in_history and (line.startswith("Per-PID Stats:") or line.startswith("DUMP OF SERVICE")):
                break
            if not in_history:
                continue
            if len(line) <= 25 or not (line[2:4].isdigit() and line[4] == '-'):
                continue
            m = history_regex.match(line)
            if not m:
                continue

            ts_md_hms = m.group(1)
            rest = m.group(3)
            month_num = int(ts_md_hms[:2])
            if prev_month is not None and prev_month == 12 and month_num == 1:
                cur_year += 1
            prev_month = month_num

            full_ts = f"{cur_year}-{ts_md_hms}"
            try:
                dt = datetime.strptime(full_ts, "%Y-%m-%d %H:%M:%S.%f")
            except Exception:
                continue

            total_rows += 1
            if first_ts is None:
                first_ts = full_ts[:19]
            last_ts = full_ts[:19]

            bkey_dt = dt.replace(minute=(dt.minute // 15) * 15, second=0, microsecond=0)
            bkey = bkey_dt.strftime("%Y-%m-%d %H:%M")
            b = _get_bucket(bkey)

            if prev_dt is not None:
                delta_ms = int((dt - prev_dt).total_seconds() * 1000)
                if 0 < delta_ms <= 1_800_000:
                    if is_running:
                        b["cpu_awake_ms"] += delta_ms
                        if not is_screen_on:
                            b["cpu_awake_screen_off_ms"] += delta_ms
                    if is_screen_on:
                        b["screen_on_ms"] += delta_ms
                if dt > prev_dt:
                    if is_cell_off:
                        _add_spanned_duration(prev_dt, dt, "cellular_off_ms")
                    if is_wifi_multicast:
                        _add_spanned_duration(prev_dt, dt, "wifi_multicast_ms")
                    if is_wifi_on:
                        _add_spanned_duration(prev_dt, dt, "wifi_on_ms")
                    if is_wifi_connected:
                        _add_spanned_duration(prev_dt, dt, "wifi_connected_ms")
            prev_dt = dt

            if "+running" in rest:
                is_running = True
            elif "-running" in rest:
                is_running = False

            if "+screen" in rest:
                is_screen_on = True
            elif "-screen" in rest:
                is_screen_on = False

            if "+charging" in rest or "status=charging" in rest:
                is_charging = True
            elif "-charging" in rest or "status=discharging" in rest:
                is_charging = False

            if "phone_state=off" in rest:
                is_cell_off = True
            elif "phone_state=in" in rest or "phone_state=out" in rest or "phone_state=emergency" in rest:
                is_cell_off = False

            if "+wifi_multicast" in rest:
                is_wifi_multicast = True
            elif "-wifi_multicast" in rest:
                is_wifi_multicast = False

            m_wifi = wifi_on_re.search(rest)
            if m_wifi:
                if m_wifi.group(1) == "+":
                    is_wifi_on = True
                else:
                    is_wifi_on = False
                    is_wifi_connected = False

            m_suppl = wifi_suppl_re.search(rest)
            if m_suppl:
                suppl_state = m_suppl.group(1).lower()
                if suppl_state == "completed":
                    is_wifi_on = True
                    is_wifi_connected = True
                elif suppl_state in ("disconnected", "uninitialized", "inactive", "disabled", "interface_disabled"):
                    is_wifi_connected = False

            if "+cellular_high_tx_power" in rest:
                if is_cell_off:
                    b["cell_high_tx_suppressed_count"] += 1
                else:
                    b["cell_high_tx_count"] += 1

            m_chg = charge_re.search(rest)
            if m_chg:
                chg_val = int(m_chg.group(1))
                if b["charge_start_mah"] is None:
                    b["charge_start_mah"] = chg_val
                b["charge_end_mah"] = chg_val

            for wr in wake_reason_re.findall(rest):
                wr_clean = wr.strip()
                b["wake_reasons"][wr_clean] += 1
                if "Abort:" in wr_clean:
                    b["suspend_abort_count"] += 1
                wr_low = wr_clean.lower()
                if any(kw in wr_low for kw in _WIFI_WAKE_KEYWORDS):
                    b["wifi_wake_count"] += 1

            for uid in wakeupap_re.findall(rest):
                ae = b["app_events"].setdefault(uid, {"wakeupap": 0, "wakelock": 0, "job": 0, "sync": 0, "gps": 0})
                ae["wakeupap"] += 1
                uid_wakeupap_times.setdefault(uid, []).append(dt)

            for uid in wakelock_re.findall(rest):
                ae = b["app_events"].setdefault(uid, {"wakeupap": 0, "wakelock": 0, "job": 0, "sync": 0, "gps": 0})
                ae["wakelock"] += 1

            for uid in job_re.findall(rest):
                ae = b["app_events"].setdefault(uid, {"wakeupap": 0, "wakelock": 0, "job": 0, "sync": 0, "gps": 0})
                ae["job"] += 1

            for uid in sync_re.findall(rest):
                ae = b["app_events"].setdefault(uid, {"wakeupap": 0, "wakelock": 0, "job": 0, "sync": 0, "gps": 0})
                ae["sync"] += 1

            for uid in gps_re.findall(rest):
                u_key = uid or "system"
                ae = b["app_events"].setdefault(u_key, {"wakeupap": 0, "wakelock": 0, "job": 0, "sync": 0, "gps": 0})
                ae["gps"] += 1

    if str(filepath).endswith(".zip"):
        try:
            with zipfile.ZipFile(filepath, "r") as z:
                for name in z.namelist():
                    if name.endswith(".txt") and ("bugreport" in name or name.startswith("bugreport-")):
                        with z.open(name) as f:
                            _process_stream(io.TextIOWrapper(f, encoding="utf-8", errors="ignore"))
                        break
        except Exception:
            pass
    else:
        try:
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                _process_stream(f)
        except Exception:
            pass

    sorted_buckets: List[Dict[str, Any]] = []
    for bkey in sorted(buckets.keys()):
        b = buckets[bkey]
        # Keep top 12 wake reasons and top 15 active UIDs per bucket for compact JSON
        top_wr = dict(b["wake_reasons"].most_common(12))
        sorted_apps = sorted(
            b["app_events"].items(),
            key=lambda kv: sum(kv[1].values()),
            reverse=True,
        )[:15]
        sorted_buckets.append({
            "bucket_start": b["bucket_start"],
            "cpu_awake_ms": b["cpu_awake_ms"],
            "cpu_awake_screen_off_ms": b["cpu_awake_screen_off_ms"],
            "screen_on_ms": b["screen_on_ms"],
            "cellular_off_ms": b["cellular_off_ms"],
            "wifi_multicast_ms": b["wifi_multicast_ms"],
            "wifi_on_ms": b["wifi_on_ms"],
            "wifi_connected_ms": b["wifi_connected_ms"],
            "wifi_wake_count": b["wifi_wake_count"],
            "suspend_abort_count": b["suspend_abort_count"],
            "cell_high_tx_count": b["cell_high_tx_count"],
            "cell_high_tx_suppressed_count": b["cell_high_tx_suppressed_count"],
            "charge_start_mah": b["charge_start_mah"],
            "charge_end_mah": b["charge_end_mah"],
            "wake_reasons": top_wr,
            "app_events": dict(sorted_apps),
        })

    # Detect periodic wakeupap= bursts (>= 10 events with <= 180s gap)
    bursts: List[Dict[str, Any]] = []
    for uid, times in uid_wakeupap_times.items():
        if len(times) < 10:
            continue
        times.sort()
        cluster_start_idx = 0
        for i in range(1, len(times) + 1):
            gap = (times[i] - times[i - 1]).total_seconds() if i < len(times) else 999999
            if gap > 180 or i == len(times):
                cluster = times[cluster_start_idx:i]
                if len(cluster) >= 10:
                    gaps = [
                        (cluster[j] - cluster[j - 1]).total_seconds()
                        for j in range(1, len(cluster))
                        if (cluster[j] - cluster[j - 1]).total_seconds() > 0
                    ]
                    med_gap = round(statistics.median(gaps), 1) if gaps else 0.0
                    pkg = uid_map.get(uid) or uid
                    friendly = COMMON_APP_LABELS.get(pkg, COMMON_APP_LABELS.get(uid, pkg))
                    bursts.append({
                        "uid": uid,
                        "package": pkg,
                        "friendly": friendly,
                        "start": cluster[0].strftime("%Y-%m-%d %H:%M:%S"),
                        "end": cluster[-1].strftime("%Y-%m-%d %H:%M:%S"),
                        "count": len(cluster),
                        "median_gap_sec": med_gap,
                    })
                cluster_start_idx = i

    bursts.sort(key=lambda x: x["count"], reverse=True)
    return {
        "bucket_minutes": 15,
        "history_span": {
            "start": first_ts,
            "end": last_ts,
            "total_rows": total_rows,
        },
        "buckets": sorted_buckets,
        "wakeupap_bursts": bursts[:10],
    }


def summarize_rollups_in_window(
    timeline_rollups: Optional[Dict[str, Any]],
    start_dt: Optional[datetime],
    end_dt: Optional[datetime],
    uid_map: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Aggregate 15-minute timeline_rollups buckets overlapping [start_dt, end_dt]."""
    if not timeline_rollups or not isinstance(timeline_rollups, dict):
        return {}
    buckets = timeline_rollups.get("buckets") or []
    if not buckets:
        return {}
    uid_map = uid_map or {}
    bucket_mins = int(timeline_rollups.get("bucket_minutes") or 15)

    cpu_awake_ms = 0
    cpu_awake_so_ms = 0
    screen_on_ms = 0
    cellular_off_ms = 0
    wifi_multicast_ms = 0
    wifi_on_ms = 0
    wifi_connected_ms = 0
    cell_off_and_wifi_on_ms = 0
    both_radios_off_ms = 0
    bucket_ms_len = bucket_mins * 60_000
    wifi_wakes = 0
    suspend_aborts = 0
    cell_high_tx = 0
    cell_high_tx_suppressed = 0
    first_charge: Optional[int] = None
    last_charge: Optional[int] = None
    wake_reasons = Counter()
    app_totals: Dict[str, Dict[str, Any]] = {}
    matched_buckets: List[Dict[str, Any]] = []

    for b in buckets:
        b_str = b.get("bucket_start")
        if not b_str:
            continue
        try:
            b_start = datetime.strptime(b_str, "%Y-%m-%d %H:%M")
        except Exception:
            continue
        b_end = b_start + timedelta(minutes=bucket_mins)
        if start_dt and b_end <= start_dt:
            continue
        if end_dt and b_start >= end_dt:
            continue

        matched_buckets.append(b)
        cpu_awake_ms += int(b.get("cpu_awake_ms") or 0)
        cpu_awake_so_ms += int(b.get("cpu_awake_screen_off_ms") or 0)
        screen_on_ms += int(b.get("screen_on_ms") or 0)
        cellular_off_ms += int(b.get("cellular_off_ms") or 0)
        wifi_multicast_ms += int(b.get("wifi_multicast_ms") or 0)
        wifi_on_ms += int(b.get("wifi_on_ms") or 0)
        wifi_connected_ms += int(b.get("wifi_connected_ms") or 0)
        b_cell_off = min(bucket_ms_len, int(b.get("cellular_off_ms") or 0))
        b_wifi_on = min(bucket_ms_len, int(b.get("wifi_on_ms") or 0))
        cell_off_and_wifi_on_ms += min(b_cell_off, b_wifi_on)
        both_radios_off_ms += min(b_cell_off, max(0, bucket_ms_len - b_wifi_on))
        wifi_wakes += int(b.get("wifi_wake_count") or 0)
        suspend_aborts += int(b.get("suspend_abort_count") or 0)
        cell_high_tx += int(b.get("cell_high_tx_count") or 0)
        cell_high_tx_suppressed += int(b.get("cell_high_tx_suppressed_count") or 0)

        cs = b.get("charge_start_mah")
        ce = b.get("charge_end_mah")
        if cs is not None and first_charge is None:
            first_charge = int(cs)
        if ce is not None:
            last_charge = int(ce)

        for r, cnt in (b.get("wake_reasons") or {}).items():
            wake_reasons[r] += int(cnt)

        for uid, evs in (b.get("app_events") or {}).items():
            cur = app_totals.get(uid)
            if cur is None:
                pkg = uid_map.get(uid) or uid
                friendly = COMMON_APP_LABELS.get(pkg, COMMON_APP_LABELS.get(uid, pkg))
                cur = {
                    "uid": uid,
                    "package": pkg,
                    "friendly": friendly,
                    "wakeupap": 0,
                    "wakelock": 0,
                    "job": 0,
                    "sync": 0,
                    "gps": 0,
                    "first_bucket": b_str,
                    "last_bucket": b_str,
                }
                app_totals[uid] = cur
            cur["wakeupap"] += int(evs.get("wakeupap") or 0)
            cur["wakelock"] += int(evs.get("wakelock") or 0)
            cur["job"] += int(evs.get("job") or 0)
            cur["sync"] += int(evs.get("sync") or 0)
            cur["gps"] += int(evs.get("gps") or 0)
            cur["last_bucket"] = b_str

    if not matched_buckets:
        return {}

    if start_dt and end_dt and end_dt > start_dt:
        window_hrs = (end_dt - start_dt).total_seconds() / 3600.0
    else:
        window_hrs = (len(matched_buckets) * bucket_mins) / 60.0
    window_ms = max(1.0, window_hrs * 3_600_000.0)
    screen_off_ms = max(1.0, window_ms - screen_on_ms)

    coulomb_drop_mah: Optional[float] = None
    if first_charge is not None and last_charge is not None and first_charge > last_charge:
        coulomb_drop_mah = float(first_charge - last_charge)

    in_window_bursts = []
    for burst in (timeline_rollups.get("wakeupap_bursts") or []):
        try:
            bs = datetime.strptime(burst["start"], "%Y-%m-%d %H:%M:%S")
            be = datetime.strptime(burst["end"], "%Y-%m-%d %H:%M:%S")
            if start_dt and be < start_dt:
                continue
            if end_dt and bs > end_dt:
                continue
            in_window_bursts.append(burst)
        except Exception:
            continue

    return {
        "bucket_count": len(matched_buckets),
        "window_hrs": round(window_hrs, 2),
        "cpu_awake_minutes": round(cpu_awake_ms / 60_000.0, 1),
        "cpu_awake_pct": round(min(100.0, (cpu_awake_ms / window_ms) * 100.0), 1),
        "screen_off_cpu_awake_minutes": round(cpu_awake_so_ms / 60_000.0, 1),
        "screen_off_cpu_awake_pct": round(min(100.0, (cpu_awake_so_ms / screen_off_ms) * 100.0), 1),
        "screen_on_minutes": round(screen_on_ms / 60_000.0, 1),
        "cellular_off_minutes": round(cellular_off_ms / 60_000.0, 1),
        "cellular_off_pct": round(min(100.0, (cellular_off_ms / window_ms) * 100.0), 1),
        "wifi_multicast_minutes": round(wifi_multicast_ms / 60_000.0, 1),
        "wifi_multicast_pct": round(min(100.0, (wifi_multicast_ms / window_ms) * 100.0), 1),
        "wifi_on_minutes": round(wifi_on_ms / 60_000.0, 1),
        "wifi_on_pct": round(min(100.0, (wifi_on_ms / window_ms) * 100.0), 1),
        "wifi_off_minutes": round(max(0.0, window_ms - wifi_on_ms) / 60_000.0, 1),
        "wifi_off_pct": round(max(0.0, 100.0 - min(100.0, (wifi_on_ms / window_ms) * 100.0)), 1),
        "wifi_connected_minutes": round(wifi_connected_ms / 60_000.0, 1),
        "wifi_connected_pct": round(min(100.0, (wifi_connected_ms / window_ms) * 100.0), 1),
        "cell_off_and_wifi_on_minutes": round(cell_off_and_wifi_on_ms / 60_000.0, 1),
        "cell_off_and_wifi_on_pct": round(min(100.0, (cell_off_and_wifi_on_ms / window_ms) * 100.0), 1),
        "both_radios_off_minutes": round(both_radios_off_ms / 60_000.0, 1),
        "both_radios_off_pct": round(min(100.0, (both_radios_off_ms / window_ms) * 100.0), 1),
        "wifi_wakeups_total": wifi_wakes,
        "wifi_wakeups_per_hr": round(wifi_wakes / max(0.1, window_hrs), 1),
        "suspend_aborts_total": suspend_aborts,
        "cell_high_tx_count": cell_high_tx,
        "cell_high_tx_suppressed_count": cell_high_tx_suppressed,
        "coulomb_drop_mah": coulomb_drop_mah,
        "top_wake_reasons": [{"reason": r, "count": c} for r, c in wake_reasons.most_common(8)],
        "app_activity": app_totals,
        "in_window_bursts": in_window_bursts,
        "buckets": matched_buckets,
    }


def evaluate_stats_coverage(
    structured_telemetry: Optional[Dict[str, Any]],
    kpis: Optional[Dict[str, Any]],
    start_dt: Optional[datetime],
    end_dt: Optional[datetime],
    rollup_summary: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Detect when batterystats 'Statistics since last charge' reset after the audited window or under-accounts drop."""
    st = structured_telemetry or {}
    kpis = kpis or {}
    rollup_summary = rollup_summary or {}
    stats_cycle = st.get("stats_cycle") or {}

    stats_start_str = stats_cycle.get("start_clock_time")
    stats_dur_str = stats_cycle.get("time_on_battery_str")
    stats_discharge = stats_cycle.get("discharge_mah")

    stats_reset_detected = False
    stats_start_dt: Optional[datetime] = None
    if stats_start_str:
        try:
            stats_start_dt = datetime.strptime(stats_start_str, "%Y-%m-%d %H:%M:%S")
        except Exception:
            stats_start_dt = None

    if stats_start_dt and start_dt:
        if stats_start_dt > (start_dt + timedelta(minutes=15)):
            stats_reset_detected = True

    cap_mah = float(st.get("capacity_mah") or 0.0)
    drop_pct = float(kpis.get("drop_pct") or 0.0)
    actual_window_mah = rollup_summary.get("coulomb_drop_mah")
    if actual_window_mah is None and cap_mah > 0 and drop_pct > 0:
        actual_window_mah = round((drop_pct / 100.0) * cap_mah, 1)

    hw_sum = sum(float(v or 0.0) for v in (st.get("global_hardware") or {}).values())
    stats_accounted = stats_discharge if stats_discharge is not None else hw_sum

    accounting_gap = False
    if actual_window_mah is not None and actual_window_mah >= 150.0:
        if stats_accounted < (actual_window_mah * 0.25):
            accounting_gap = True

    ui_warning: Optional[str] = None
    llm_warning: Optional[str] = None
    if stats_reset_detected and stats_start_str:
        if stats_start_dt is not None:
            reset_label = f"{stats_start_dt.strftime('%b')} {stats_start_dt.day}, {stats_start_dt.strftime('%H:%M')}"
        else:
            reset_label = stats_start_str[:16]
        dur_part = stats_dur_str or "partial cycle"
        if actual_window_mah is not None:
            ui_warning = (
                f"Battery summary counters reset at {reset_label} ({dur_part}, ~{round(stats_accounted)} mAh vs "
                f"~{round(actual_window_mah)} mAh actual drop). Top Consumers chart reflects post-charge activity; "
                f"Standby Forensics below shows the full window."
            )
        else:
            ui_warning = (
                f"Battery summary counters reset at {reset_label} ({dur_part}). "
                f"Top Consumers chart reflects post-charge activity; Standby Forensics below shows the full window."
            )
        llm_parts = [
            f"Stats reset detected: 'Statistics since last charge' starts at {stats_start_str} ({dur_part}, "
            f"{stats_discharge} mAh discharge), which is after this window started "
            f"({start_dt.strftime('%Y-%m-%d %H:%M') if start_dt else '?'})."
        ]
        if accounting_gap and actual_window_mah is not None:
            llm_parts.append(
                f"Cumulative power tables only account for ~{round(stats_accounted, 1)} mAh vs ~{round(actual_window_mah, 1)} mAh actual drop. "
                f"Do NOT attribute post-reset Estimated Power Use or All Wakeup Reasons to this window; rely on Battery History Window Forensics instead."
            )
        llm_warning = " ".join(llm_parts)
    elif accounting_gap and actual_window_mah is not None:
        ui_warning = (
            f"App power tables account for only ~{round(stats_accounted)} mAh of the ~{round(actual_window_mah)} mAh drop; "
            f"Standby Forensics below shows full kernel and radio activity."
        )
        llm_warning = (
            f"Cumulative power tables only account for ~{round(stats_accounted, 1)} mAh vs ~{round(actual_window_mah, 1)} mAh actual drop. "
            f"Do NOT attribute partial Estimated Power Use or All Wakeup Reasons alone to this window; rely on Battery History Window Forensics instead."
        )

    return {
        "stats_reset_detected": stats_reset_detected,
        "accounting_gap": accounting_gap,
        "stats_start_time": stats_start_str,
        "stats_duration_str": stats_dur_str,
        "stats_discharge_mah": stats_discharge,
        "actual_window_mah": actual_window_mah,
        "warning_message": ui_warning,
        "llm_warning_message": llm_warning,
    }


def extract_battery_history(filepath, base_year=None, reference_ts=None):
    """Extract battery level over time, screen state, and charging state from Battery History."""
    timeline = {"Time": [], "Level": [], "Screen": [], "Charging": []}
    in_history = False
    cur_year = _resolve_history_start_year(filepath, base_year=base_year, reference_ts=reference_ts)
    prev_month = None
    last_level = None
    last_screen = None
    last_charging = None
    current_screen = "off"
    current_charging = "no"
    last_point_raw = None
    
    history_regex = re.compile(r'^\s+(\d{2}-\d{2}\s\d{2}:\d{2}:\d{2}\.\d{3})\s+(\d{3})\s+[a-f0-9]{8}')
    
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            if "Battery History" in line:
                in_history = True
            elif in_history and (line.startswith("Per-PID Stats:") or line.startswith("DUMP OF SERVICE")):
                break
                
            if in_history:
                # Fast pre-filter before regex: line must start with whitespace and date like '  09-03 '
                if len(line) > 25 and line[2:4].isdigit() and line[4] == '-':
                    match = history_regex.search(line)
                    if match:
                        tokens = line.split()
                        if "+screen" in tokens:
                            current_screen = "on"
                        elif "-screen" in tokens:
                            current_screen = "off"

                        if "+charging" in tokens or "status=charging" in tokens:
                            current_charging = "yes"
                        elif "-charging" in tokens or "status=discharging" in tokens or "status=not-charging" in tokens:
                            current_charging = "no"

                        lvl = int(match.group(2))
                        ts_md_hms = match.group(1)
                        month_num = int(ts_md_hms[:2])
                        if prev_month == 12 and month_num == 1:
                            cur_year += 1
                        prev_month = month_num
                        time_str = f"{cur_year}-" + ts_md_hms
                        last_point_raw = (time_str, lvl, current_screen, current_charging)
                        # Record when level, screen state, or charging state changes
                        if 0 <= lvl <= 100 and (
                            lvl != last_level or current_screen != last_screen or current_charging != last_charging
                        ):
                            try:
                                t = pd.to_datetime(time_str)
                                timeline["Time"].append(t)
                                timeline["Level"].append(lvl)
                                timeline["Screen"].append(current_screen)
                                timeline["Charging"].append(current_charging)
                                last_level = lvl
                                last_screen = current_screen
                                last_charging = current_charging
                            except Exception:
                                pass
                        
    # Ensure the true final entry of the timeline is always retained
    if last_point_raw is not None:
        final_ts, final_lvl, final_scr, final_chg = last_point_raw
        try:
            final_t = pd.to_datetime(final_ts)
            if not timeline["Time"] or timeline["Time"][-1] != final_t:
                timeline["Time"].append(final_t)
                timeline["Level"].append(final_lvl)
                timeline["Screen"].append(final_scr)
                timeline["Charging"].append(final_chg)
        except Exception:
            pass

    df = pd.DataFrame(timeline)
    if not df.empty:
        df = df.drop_duplicates(subset=["Time"]).sort_values(by="Time")
    return df

def extract_chart_data(power_use_lines, uid_map=None, structured_telemetry=None):
    """Parse Estimated power use into exact 1x hardware + top per-app mAh values for charts."""
    if structured_telemetry and isinstance(structured_telemetry, dict):
        data = {"Component": [], "mAh": []}
        for comp, val in (structured_telemetry.get("global_hardware") or {}).items():
            if val and val > 0:
                data["Component"].append(comp)
                data["mAh"].append(float(val))
        for app in (structured_telemetry.get("apps") or [])[:15]:
            if app.get("total_mah", 0) > 0.5:
                data["Component"].append(app.get("friendly") or app.get("package") or app.get("uid"))
                data["mAh"].append(float(app["total_mah"]))
        if data["Component"]:
            return clean_chart_dataframe(pd.DataFrame(data), uid_map)

    data = {"Component": [], "mAh": []}
    regex_comp = re.compile(r'^\s+([a-zA-Z_]+):\s+([\d\.]+)')
    regex_uid = re.compile(r'^\s+(?:Uid|UID)\s+([a-zA-Z0-9_:]+):\s+([\d\.]+)')
    regex_labeled_uid = re.compile(r'^\s{2,6}([^\(\n]+?\((?:u\d+a\d+|UID\s+\d+)\)):\s+([\d\.]+)')

    in_global_hw = True
    for line in power_use_lines or []:
        s = line.strip()
        if s.startswith("(on battery") or s.startswith("(not on battery"):
            in_global_hw = False
            continue
        m2 = regex_uid.search(line)
        m3 = regex_labeled_uid.search(line)
        if m2:
            in_global_hw = False
            data["Component"].append(f"Uid {m2.group(1)}")
            data["mAh"].append(float(m2.group(2)))
        elif m3:
            in_global_hw = False
            data["Component"].append(m3.group(1).strip())
            data["mAh"].append(float(m3.group(2)))
        elif in_global_hw:
            m1 = regex_comp.search(line)
            if m1 and m1.group(1).lower() not in ['capacity', 'computed', 'total', 'starts']:
                data["Component"].append(m1.group(1))
                data["mAh"].append(float(m1.group(2)))

    df = pd.DataFrame(data)
    return clean_chart_dataframe(df, uid_map)

def aggregate_timeline_events_in_window(events, start_dt, end_dt, uid_map=None):
    """Aggregate Battery History events occurring strictly between start_dt and end_dt."""
    if not events:
        return {}

    wakelocks = {}
    wakeups = {}
    jobs = {}
    syncs = {}
    gps = {}
    running_count = 0

    uid_pattern = re.compile(r'(u0a\d+|\b100\d\b)')

    for ev in events:
        t_str = ev.get("time_str")
        if not t_str:
            continue
        try:
            ev_dt = pd.to_datetime(t_str)
            if hasattr(ev_dt, "to_pydatetime"):
                ev_dt = ev_dt.to_pydatetime()
        except Exception:
            continue

        if ev_dt < start_dt or ev_dt > end_dt:
            continue

        tokens = ev.get("tokens", [])
        for token in tokens:
            if token == "+running":
                running_count += 1
            elif token.startswith("+wake_lock="):
                val = token[len("+wake_lock="):]
                wakelocks[val] = wakelocks.get(val, 0) + 1
            elif token.startswith("wakeupap="):
                val = token[len("wakeupap="):]
                wakeups[val] = wakeups.get(val, 0) + 1
            elif token.startswith("+job="):
                val = token[len("+job="):]
                jobs[val] = jobs.get(val, 0) + 1
            elif token.startswith("+sync="):
                val = token[len("+sync="):]
                syncs[val] = syncs.get(val, 0) + 1
            elif token.startswith("+gps") or token.startswith("+gps="):
                val = token[len("+gps="):] if token.startswith("+gps=") else "gnss"
                gps[val] = gps.get(val, 0) + 1

    return {
        "running_count": running_count,
        "wakelocks": wakelocks,
        "wakeups": wakeups,
        "jobs": jobs,
        "syncs": syncs,
        "gps": gps
    }


def _format_token_target(target: str, uid_map: dict) -> str:
    """Format token string like u0a167:\"CMWakeLock\" or 1000:\"*alarm*\" with app label."""
    if not target:
        return target
    uid_match = re.match(r'^(u\d+a\d+|\d+)(?::"(.*)")?', target)
    if not uid_match:
        return target
    uid = uid_match.group(1)
    tag = uid_match.group(2) or ""

    friendly_name = uid_map.get(uid) or uid
    if uid in COMMON_APP_LABELS:
        friendly_name = COMMON_APP_LABELS[uid]
    elif friendly_name in COMMON_APP_LABELS:
        friendly_name = COMMON_APP_LABELS[friendly_name]

    if tag:
        return f"{friendly_name} ({uid}) [{tag}]"
    return f"{friendly_name} ({uid})"


def format_timeline_activity_for_llm(activity_data, uid_map=None):
    """Format aggregated window activity into a clear prompt section."""
    if not activity_data or not any(activity_data.values()):
        return ""

    uid_map = uid_map or {}
    out = []
    out.append("=== ⏱️ VERIFIED TIMELINE ACTIVITY DURING THIS EXACT WINDOW ===")
    out.append("The events below ACTUALLY OCCURRED during the audited time slice (not cumulative 24h totals):")

    wakeups = activity_data.get("wakeups", {})
    if wakeups:
        out.append("• Scheduled Wakeups / Alarms in Window:")
        for k, v in sorted(wakeups.items(), key=lambda x: x[1], reverse=True)[:8]:
            out.append(f"    - {_format_token_target(k, uid_map)}: {v} wakeups")

    wakelocks = activity_data.get("wakelocks", {})
    if wakelocks:
        out.append("• Active Wakelocks Held in Window:")
        for k, v in sorted(wakelocks.items(), key=lambda x: x[1], reverse=True)[:10]:
            out.append(f"    - {_format_token_target(k, uid_map)}: {v} times")

    jobs = activity_data.get("jobs", {})
    if jobs:
        out.append("• Background Jobs Executed in Window:")
        for k, v in sorted(jobs.items(), key=lambda x: x[1], reverse=True)[:8]:
            out.append(f"    - {_format_token_target(k, uid_map)}: {v} executions")

    gps = activity_data.get("gps", {})
    if gps:
        out.append("• GPS / GNSS Location Activations in Window:")
        for k, v in sorted(gps.items(), key=lambda x: x[1], reverse=True)[:6]:
            out.append(f"    - {_format_token_target(k, uid_map)}: {v} activations")
    else:
        out.append("• GPS / GNSS Location Activations in Window: 0 GPS locks recorded (GNSS powered down/dormant).")

    out.append("=============================================================")
    return "\n".join(out)


def get_latest_night_window(min_time, max_time, start_hour=23, end_hour=7, history_df=None):
    """Find the most recent contiguous overnight window within [min_time, max_time], trimming active sleep-edge usage."""
    candidate_end = max_time.replace(hour=end_hour, minute=0, second=0, microsecond=0)
    if max_time < candidate_end:
        if max_time.hour < end_hour:
            candidate_end = max_time
        else:
            candidate_end = candidate_end - pd.Timedelta(days=1)

    if start_hour > end_hour:
        candidate_start = (candidate_end - pd.Timedelta(days=1)).replace(hour=start_hour, minute=0, second=0, microsecond=0)
    else:
        candidate_start = candidate_end.replace(hour=start_hour, minute=0, second=0, microsecond=0)

    candidate_start = max(min_time, candidate_start)
    candidate_end = min(max_time, candidate_end)

    if (
        history_df is not None
        and not history_df.empty
        and "Time" in history_df.columns
        and "Screen" in history_df.columns
        and (candidate_end - candidate_start).total_seconds() >= 4 * 3600
    ):
        df = history_df.sort_values(by="Time")
        has_charging = "Charging" in df.columns

        def _is_idle_row(row) -> bool:
            scr = str(row.get("Screen") or "").strip().lower()
            chg = str(row.get("Charging") or "").strip().lower() if has_charging else "no"
            return scr == "off" and chg != "yes"

        # 1. Leading trim (up to 2.0h after candidate_start, preserving >= 4.0h)
        lead_limit = candidate_start + pd.Timedelta(hours=2)
        prior_rows = df[df["Time"] <= candidate_start]
        init_idle = _is_idle_row(prior_rows.iloc[-1]) if not prior_rows.empty else True
        lead_rows = df[(df["Time"] >= candidate_start) & (df["Time"] <= lead_limit)]
        has_active_lead = (not init_idle) or any(not _is_idle_row(r) for _, r in lead_rows.iterrows())
        if has_active_lead and not lead_rows.empty:
            lead_list = lead_rows.to_dict("records")
            for idx_r, r in enumerate(lead_list):
                if not _is_idle_row(r):
                    continue
                t_off = r["Time"]
                # Verify continuous idle for >= 30 minutes
                stable_until = t_off + pd.Timedelta(minutes=30)
                stayed_idle = True
                for nxt in lead_list[idx_r + 1:]:
                    if nxt["Time"] >= stable_until:
                        break
                    if not _is_idle_row(nxt):
                        stayed_idle = False
                        break
                if stayed_idle and (candidate_end - t_off).total_seconds() >= 4 * 3600:
                    candidate_start = t_off
                    break

        # 2. Trailing trim (up to 1.5h before candidate_end, preserving >= 4.0h)
        trail_start = max(candidate_start + pd.Timedelta(hours=4), candidate_end - pd.Timedelta(hours=1, minutes=30))
        if trail_start < candidate_end:
            trail_rows = df[(df["Time"] >= trail_start) & (df["Time"] <= candidate_end)]
            if not trail_rows.empty:
                t_list = trail_rows.to_dict("records")
                active_secs = 0.0
                first_wake_t = None
                for idx_r, r in enumerate(t_list):
                    if not _is_idle_row(r):
                        if first_wake_t is None:
                            first_wake_t = r["Time"]
                        next_t = t_list[idx_r + 1]["Time"] if idx_r + 1 < len(t_list) else candidate_end
                        active_secs += max(0.0, (next_t - r["Time"]).total_seconds())
                has_charging_tail = has_charging and any(str(r.get("Charging") or "").strip().lower() == "yes" for r in t_list)
                if (active_secs >= 120.0 or has_charging_tail) and first_wake_t is not None:
                    if (first_wake_t - candidate_start).total_seconds() >= 4 * 3600:
                        candidate_end = first_wake_t

    if hasattr(candidate_start, "to_pydatetime"):
        candidate_start = candidate_start.to_pydatetime()
    if hasattr(candidate_end, "to_pydatetime"):
        candidate_end = candidate_end.to_pydatetime()

    return candidate_start, candidate_end


def slice_timeline_range(history_df, start_dt, end_dt):
    """Slice timeline DataFrame between exact datetime boundaries."""
    if history_df is None or history_df.empty or "Time" not in history_df.columns:
        return history_df
    sliced = history_df[(history_df["Time"] >= start_dt) & (history_df["Time"] <= end_dt)]
    if sliced.empty:
        return history_df
    return sliced.sort_values(by="Time")

def extract_screen_off_chart_data(summary_text, uid_map=None, structured_telemetry=None):
    """Parse screen off/doze standby power consumption from batterystats."""
    if structured_telemetry and isinstance(structured_telemetry, dict):
        data = {"Component": [], "mAh": []}
        for comp, val in (structured_telemetry.get("screen_off_hardware") or {}).items():
            if val and val > 0:
                data["Component"].append(comp)
                data["mAh"].append(float(val))
        for app in (structured_telemetry.get("apps") or [])[:15]:
            so_val = app.get("screen_off_mah", 0)
            if so_val and so_val > 0.5:
                data["Component"].append(app.get("friendly") or app.get("package") or app.get("uid"))
                data["mAh"].append(float(so_val))
        if data["Component"]:
            return clean_chart_dataframe(pd.DataFrame(data), uid_map)

    data = {"Component": [], "mAh": []}
    lines = summary_text.splitlines() if isinstance(summary_text, str) else summary_text
    in_screen_off = False
    comp_regex = re.compile(r'^\s+([a-zA-Z_]+):\s+([\d\.]+)')
    uid_header_regex = re.compile(r'^\s*(?:UID|Uid)\s+([^:]+):')
    
    # 1. First attempt: hardware breakdown under (on battery, screen off/doze)
    for line in lines:
        if "(on battery, screen off/doze)" in line:
            in_screen_off = True
            continue
        elif in_screen_off and ("(not on battery" in line or "(on battery, screen on)" in line or "All partial wake locks:" in line or line.startswith("  UID ") or line.startswith("    ")):
            if not comp_regex.search(line):
                in_screen_off = False
                if line.startswith("  UID "):
                    break
                
        if in_screen_off:
            m = comp_regex.search(line)
            if m and m.group(1).lower() not in ['capacity', 'computed', 'total', 'starts']:
                data["Component"].append(m.group(1))
                data["mAh"].append(float(m.group(2)))
                
    # 2. Fallback: if no hardware rows found, aggregate per-UID standby / screen-off drain
    if not data["Component"]:
        cur_uid = None
        uid_drain = {}
        for line in lines:
            m_uid = uid_header_regex.search(line)
            if m_uid:
                cur_uid = m_uid.group(1).strip()
                continue
            if cur_uid and "(on battery, screen off/doze)" in line:
                drain_sum = sum(float(v) for v in re.findall(r'=\s*([\d\.]+)', line))
                if drain_sum > 0.01:
                    uid_drain[cur_uid] = uid_drain.get(cur_uid, 0.0) + drain_sum
                    
        for uid_name, total_mah in uid_drain.items():
            data["Component"].append(uid_name)
            data["mAh"].append(round(total_mah, 2))
            
    df = pd.DataFrame(data)
    mapping = uid_map or summary_text
    return clean_chart_dataframe(df, mapping)


def compute_window_kpis(sliced_df, window_start=None, window_end=None, full_history_df=None):
    """Compute key performance indicators for a sliced timeline window, with carry-forward bounds and charging awareness."""
    if sliced_df is None or sliced_df.empty or "Time" not in sliced_df.columns or "Level" not in sliced_df.columns:
        return {
            "start_time": "N/A", "end_time": "N/A", "duration_hrs": 0.0,
            "start_level": 0, "end_level": 0, "drop_pct": 0,
            "rate_per_hr": 0.0, "status": "No Data", "badge_color": "gray",
            "charging_detected": False, "cumulative_discharge_pct": 0,
            "screen_on_minutes": 0.0, "screen_off_drop_pct": 0, "screen_off_rate_per_hr": 0.0,
        }

    df_sorted = sliced_df.sort_values(by="Time").reset_index(drop=True)
    ref_df = full_history_df.sort_values(by="Time").reset_index(drop=True) if (full_history_df is not None and not full_history_df.empty) else df_sorted

    start_time = df_sorted["Time"].min()
    end_time = df_sorted["Time"].max()
    start_level = int(df_sorted.loc[df_sorted["Time"] == start_time, "Level"].values[0])
    end_level = int(df_sorted.loc[df_sorted["Time"] == end_time, "Level"].values[0])

    # Carry-forward interpolation if explicit window bounds were requested
    if window_start is not None:
        ws = pd.to_datetime(window_start)
        if hasattr(ws, "to_pydatetime"):
            ws = ws.to_pydatetime()
        if ws < start_time:
            before = ref_df[ref_df["Time"] <= ws]
            if not before.empty:
                start_level = int(before.iloc[-1]["Level"])
                start_time = ws

    if window_end is not None:
        we = pd.to_datetime(window_end)
        if hasattr(we, "to_pydatetime"):
            we = we.to_pydatetime()
        if we > end_time:
            up_to = ref_df[ref_df["Time"] <= we]
            if not up_to.empty:
                end_level = int(up_to.iloc[-1]["Level"])
                end_time = we

    duration_secs = max(0.0, (end_time - start_time).total_seconds())
    duration_hrs = max(0.1, duration_secs / 3600.0)
    net_drop_pct = max(0, start_level - end_level)

    # Track charging cycles, cumulative discharge, and screen-on vs screen-off within the window
    charging_detected = False
    cumulative_discharge = 0
    discharging_secs = 0.0
    screen_on_secs = 0.0
    screen_off_secs = 0.0
    screen_off_drop = 0

    has_screen = "Screen" in df_sorted.columns
    has_charging = "Charging" in df_sorted.columns

    for i in range(len(df_sorted) - 1):
        r1 = df_sorted.iloc[i]
        r2 = df_sorted.iloc[i + 1]
        l1 = int(r1["Level"])
        l2 = int(r2["Level"])
        dt = max(0.0, (r2["Time"] - r1["Time"]).total_seconds())
        is_chg = (has_charging and str(r1.get("Charging", "no")).lower() == "yes") or (l2 > l1 + 1)
        if is_chg:
            charging_detected = True
        else:
            discharging_secs += dt
            if l1 > l2:
                cumulative_discharge += (l1 - l2)

        if has_screen:
            scr = str(r1.get("Screen", "off")).lower()
            if scr == "on":
                screen_on_secs += dt
            else:
                screen_off_secs += dt
                if not is_chg and l1 > l2:
                    screen_off_drop += (l1 - l2)

    if charging_detected and cumulative_discharge > net_drop_pct:
        effective_drop = cumulative_discharge
        eff_hrs = max(0.1, discharging_secs / 3600.0) if discharging_secs > 60 else duration_hrs
        rate_per_hr = effective_drop / eff_hrs
    else:
        effective_drop = net_drop_pct
        rate_per_hr = effective_drop / duration_hrs

    screen_off_hrs = max(0.1, screen_off_secs / 3600.0) if screen_off_secs > 60 else duration_hrs
    screen_off_rate = (screen_off_drop / screen_off_hrs) if has_screen else rate_per_hr

    if rate_per_hr <= 0.8:
        status = "🟢 Optimal Idle Standby (< 0.8%/hr)"
        badge_color = "green"
    elif rate_per_hr <= 1.5:
        status = "🟡 Moderate Background Drain (0.8 - 1.5%/hr)"
        badge_color = "orange"
    else:
        status = "🔴 Elevated Standby Drain (> 1.5%/hr)"
        badge_color = "red"

    return {
        "start_time": start_time.strftime("%Y-%m-%d %H:%M"),
        "end_time": end_time.strftime("%Y-%m-%d %H:%M"),
        "duration_hrs": round(duration_hrs, 2),
        "start_level": start_level,
        "end_level": end_level,
        "drop_pct": int(effective_drop),
        "rate_per_hr": round(rate_per_hr, 2),
        "status": status,
        "badge_color": badge_color,
        "charging_detected": charging_detected,
        "cumulative_discharge_pct": int(cumulative_discharge),
        "screen_on_minutes": round(screen_on_secs / 60.0, 1),
        "screen_off_drop_pct": int(screen_off_drop),
        "screen_off_rate_per_hr": round(screen_off_rate, 2),
    }

def compute_screen_off_kpis(history_df):
    """Calculate battery drop and rate occurring strictly when the screen was off."""
    if history_df is None or history_df.empty or "Time" not in history_df.columns or "Level" not in history_df.columns:
        return compute_window_kpis(history_df)

    df_sorted = history_df.sort_values(by="Time").reset_index(drop=True)
    if "Screen" not in df_sorted.columns:
        return compute_window_kpis(df_sorted)

    total_off_seconds = 0.0
    total_off_drop = 0
    has_charging = "Charging" in df_sorted.columns
    charging_detected = False

    for i in range(len(df_sorted) - 1):
        row_curr = df_sorted.iloc[i]
        row_next = df_sorted.iloc[i + 1]
        l1 = int(row_curr.get("Level", 0))
        l2 = int(row_next.get("Level", 0))
        is_chg = (has_charging and str(row_curr.get("Charging", "no")).lower() == "yes") or (l2 > l1 + 1)
        if is_chg:
            charging_detected = True

        # If current interval was screen-off and not charging
        if str(row_curr.get("Screen", "")).lower() == "off" and not is_chg:
            t1 = row_curr["Time"]
            t2 = row_next["Time"]

            dt_secs = max(0.0, (t2 - t1).total_seconds())
            total_off_seconds += dt_secs
            if l1 > l2:
                total_off_drop += (l1 - l2)

    total_off_hrs = max(0.1, total_off_seconds / 3600.0)
    rate_per_hr = total_off_drop / total_off_hrs

    if rate_per_hr <= 0.8:
        status = "🟢 Optimal Idle Standby (< 0.8%/hr)"
        badge_color = "green"
    elif rate_per_hr <= 1.5:
        status = "🟡 Moderate Background Drain (0.8 - 1.5%/hr)"
        badge_color = "orange"
    else:
        status = "🔴 Elevated Standby Drain (> 1.5%/hr)"
        badge_color = "red"

    start_time = df_sorted["Time"].min()
    end_time = df_sorted["Time"].max()

    return {
        "start_time": start_time.strftime("%Y-%m-%d %H:%M"),
        "end_time": end_time.strftime("%Y-%m-%d %H:%M"),
        "duration_hrs": round(total_off_hrs, 1),
        "start_level": int(df_sorted.iloc[0]["Level"]),
        "end_level": int(df_sorted.iloc[-1]["Level"]),
        "drop_pct": int(total_off_drop),
        "rate_per_hr": round(rate_per_hr, 2),
        "status": status,
        "badge_color": badge_color,
        "charging_detected": charging_detected,
        "cumulative_discharge_pct": int(total_off_drop),
    }

def validate_device_inventory(text: str) -> tuple[bool, str]:
    """Validate that text content is a non-empty, genuine Android device inventory capture."""
    if not text or len(text.strip()) < 50:
        return False, "Device profile file is empty or too short (must be at least 50 bytes)."

    upper = text.upper()
    valid_markers = ["DEVICE_HEADER", "BUILD", "GETPROP", "RO.PRODUCT", "SETTINGS", "DEVICEIDLE", "APPOPS", "POWER", "PACKAGE", "DUMPSYS"]
    found = [m for m in valid_markers if m in upper]
    if not found:
        return False, "File is invalid or incomplete: Missing Android profile sections (DEVICE_HEADER, settings, or deviceidle). Check your ADB capture command output."

    return True, ""

def get_filtered_telemetry_for_llm(summary_text, filter_mode, kpis, timeline_activity="", structured_telemetry=None):
    """Inject filter context and isolate screen-off / idle telemetry for the LLM prompt."""
    if filter_mode in ["all", "full"]:
        filter_label = "Full Bugreport Timeline"
        scope_description = "the complete captured bugreport session across all states (screen-on, screen-off, daytime usage, and standby)"
        focus_instructions = """- Evaluate both active screen-on usage and background/standby idle drain across the entire timeline.
- Distinguish clearly between interactive foreground drain (display, CPU, GPU, camera) and background leakages.
- State explicitly that this analysis encompasses the FULL bugreport window."""
    elif filter_mode == "night":
        filter_label = "Night Standby Window (Configured Bedtime Window)"
        scope_description = f"strictly the night/bedtime interval ({kpis.get('start_time')} to {kpis.get('end_time')})"
        focus_instructions = """- Focus EXCLUSIVELY on overnight standby loss occurring between the bedtime start and wake-up timestamps above.
- The bugreport hardware/UID totals below encompass the ENTIRE capture; you MUST EXPLICITLY CLARIFY in your report that while global/screen-off mAh summaries reflect the cumulative session, your root-cause attribution and rate calculations target this specific night window.
- Scrutinize background wakelocks, cellular/Wi-Fi standby polling, and sensor alarms active during sleep hours.
- Disregard active daytime usage unless background services or unreleased wakelocks persisted into this night window.
- TIMELINE VERIFICATION MANDATE: Check the VERIFIED TIMELINE ACTIVITY section below. If an app had ZERO GPS activations, ZERO waking alarms, and ZERO jobs in this night window, DO NOT BLAME IT, even if it had high daytime drain or appears on the Doze whitelist."""
    elif filter_mode == "screen_off":
        filter_label = "Screen-Off Standby Focus"
        scope_description = "cumulative periods when the display was dark/off across the session"
        focus_instructions = """- Focus EXCLUSIVELY on idle standby consumption when the screen was dark/off.
- The hardware and UID breakdowns below represent on-battery screen-off/doze consumption.
- Identify background jobs, partial wakelocks, network pinging, and sensor polling that drained power while the screen was off.
- Disregard interactive screen-on consumption."""
    elif filter_mode == "custom":
        filter_label = "Custom Time Window"
        scope_description = f"the user-specified custom time slice ({kpis.get('start_time')} to {kpis.get('end_time')})"
        focus_instructions = f"""- Focus EXCLUSIVELY on battery behavior within this exact interval ({kpis.get('start_time')} to {kpis.get('end_time')}).
- The bugreport hardware/UID totals below encompass the ENTIRE capture; you MUST EXPLICITLY CLARIFY in your report that your findings target this custom interval while noting any full-capture figures cited.
- Correlate discharge rate during this slice with background wakelocks and radio conditions active during this timeframe.
- TIMELINE VERIFICATION MANDATE: Check the VERIFIED TIMELINE ACTIVITY section below. Base culprit identification strictly on events verified in this interval."""
    else:
        filter_label = f"Targeted Scope ({filter_mode})"
        scope_description = f"scope {filter_mode}"
        focus_instructions = "- Evaluate battery telemetry matching this target scope."

    extra_kpi_lines = []
    if kpis.get("charging_detected"):
        extra_kpi_lines.append(f"• Charging Detected in Session: YES (Cumulative Discharge: {kpis.get('cumulative_discharge_pct', kpis.get('drop_pct', 0))}%)")
    if kpis.get("screen_on_minutes", 0) > 0 and filter_mode in ["night", "custom"]:
        extra_kpi_lines.append(
            f"• Screen-On vs Screen-Off Split in Window: {kpis.get('screen_on_minutes', 0):.1f}m screen-on; "
            f"Screen-Off Drop: {kpis.get('screen_off_drop_pct', 0)}% ({kpis.get('screen_off_rate_per_hr', 0.0):.2f}%/hr)"
        )
    extra_kpi_str = ("\n" + "\n".join(extra_kpi_lines)) if extra_kpi_lines else ""

    battery_delta_line = (
        f"• Battery Drop: Start {kpis.get('start_level', 0)}% -> End {kpis.get('end_level', 0)}% "
        f"(Charging occurred inside window; cumulative discharge drop: {kpis.get('drop_pct', 0)}%, Avg Rate: {kpis.get('rate_per_hr', 0.0):.2f}%/hr — do NOT describe Start->End as a simple downward drop)"
        if kpis.get("charging_detected")
        else f"• Battery Drop: {kpis.get('start_level', 0)}% -> {kpis.get('end_level', 0)}% (Drop: {kpis.get('drop_pct', 0)}%, Avg Rate: {kpis.get('rate_per_hr', 0.0):.2f}%/hr)"
    )

    header = f"""
=== 🎯 ACTIVE FOCUS SCOPE: {filter_label} ===
• Window Time Range: {kpis.get('start_time', 'N/A')} -> {kpis.get('end_time', 'N/A')}
• Duration: {kpis.get('duration_hrs', 0.0):.1f} hours
{battery_delta_line}
• Assessment: {kpis.get('status', 'Unknown')}{extra_kpi_str}

CRITICAL INSTRUCTIONS FOR TARGETED SCOPE:
The user is specifically investigating battery drain for: {scope_description}.
{focus_instructions}
- UNIT INTEGRITY REQUIREMENT: All power figures in Estimated Power Use are in mAh (milliampere-hours), NEVER wakeup counts or session counts. Counts appear explicitly as 'N wakeups', 'N times', or 'N executions'.
- SCOPE CLARITY REQUIREMENT: Because Android dumpsys batterystats reports cumulative totals for the overall capture, whenever citing global or screen-off metrics, clearly state whether a figure belongs to the active {filter_label} or the wider bugreport session.
- Do NOT attribute drain generically to "Android System (UID 1000)" or "Linux Kernel (UID 0)"; identify the specific apps, background jobs, sync routines, or radio conditions operating during this interval.
- Explain whether Doze mode (deep sleep) was prevented, and identify what specific wakelock or alarm was responsible.
=============================================================
"""
    if timeline_activity:
        header = f"{header}\n{timeline_activity}\n"

    # Prefer structured 1x telemetry when available (eliminates truncation & orphaned lines)
    if structured_telemetry and isinstance(structured_telemetry, dict) and (
        structured_telemetry.get("global_hardware") or structured_telemetry.get("apps")
    ):
        sec = []
        cap = structured_telemetry.get("capacity_mah")
        comp = structured_telemetry.get("computed_drain_mah")
        act = structured_telemetry.get("actual_drain_mah")
        stats_cycle = structured_telemetry.get("stats_cycle") or {}
        comp_mah_val = float(comp or 0.0)
        time_on_bat_ms = int(stats_cycle.get("time_on_battery_ms") or 0)
        is_trivial_post_reset = bool(stats_cycle) and (
            (comp_mah_val < 15.0) or (0 < time_on_bat_ms < 300_000)
        ) and ("DATA INTEGRITY WARNING" in (timeline_activity or "") or (0 < time_on_bat_ms < 300_000))

        if is_trivial_post_reset:
            sec.append(
                f"=== ⚠️ POST-RESET POWER TABLES OMITTED ===\n"
                f"Android reset batterystats after charging ({stats_cycle.get('time_on_battery_str', '0s')} on battery, "
                f"computed={comp_mah_val} mAh). Do NOT cite tiny mAh figures or recommend app restrictions from this "
                f"post-reset fragment; base root-cause analysis strictly on Battery History Window Forensics, "
                f"In-Window App Activity, and Kernel Wakeups."
            )
        else:
            if cap:
                sec.append(f"=== ⚡ BATTERYSTATS CUMULATIVE ENERGY (1x EXACT) ===\n• Capacity: {cap} mAh | Computed Drain: {comp} mAh | Actual Drain: {act} mAh")

            hw_source = structured_telemetry.get("screen_off_hardware") if filter_mode in ["night", "screen_off"] else structured_telemetry.get("global_hardware")
            hw_label = "Screen-Off/Doze Hardware Power (mAh)" if filter_mode in ["night", "screen_off"] else "Global Hardware Power (mAh)"
            if hw_source:
                hw_items = sorted(hw_source.items(), key=lambda x: x[1], reverse=True)
                sec.append(f"• {hw_label}: " + ", ".join(f"{get_friendly_label(k)}: {v} mAh" for k, v in hw_items))

            apps = structured_telemetry.get("apps") or []
            if filter_mode in ["night", "screen_off"]:
                apps_sorted = sorted(apps, key=lambda a: (a.get("screen_off_mah", 0), a.get("total_mah", 0)), reverse=True)
            else:
                apps_sorted = sorted(apps, key=lambda a: a.get("total_mah", 0), reverse=True)

            if apps_sorted:
                sec.append("\n=== 📱 TOP APP & SYSTEM CONSUMERS (CUMULATIVE SESSION mAh) ===")
                for a in apps_sorted[:15]:
                    pkg_part = f" [{a['package']}]" if a.get("package") and a["package"] != a["uid"] and a["package"] not in str(a["friendly"]) else ""
                    so_det = a.get("screen_off_breakdown") or {}
                    so_str = ""
                    if so_det:
                        parts = [f"{k}={v} mAh" for k, v in so_det.items() if not k.endswith("_duration") and isinstance(v, (int, float)) and v > 0]
                        if parts:
                            so_str = f" | Screen-Off: {a.get('screen_off_mah', 0)} mAh ({', '.join(parts[:5])})"
                    sec.append(
                        f"• {a['friendly']} ({a['uid']}){pkg_part}: {a['total_mah']} mAh total "
                        f"(fg={a['fg_mah']}, bg={a['bg_mah']}, fgs={a['fgs_mah']}, cached={a['cached_mah']}){so_str}"
                    )

        wls = structured_telemetry.get("partial_wakelocks") or []
        if wls:
            sec.append("\n=== 🔒 TOP PARTIAL WAKELOCKS (CUMULATIVE SESSION) ===")
            for w in wls[:15]:
                sec.append(f"• {w['friendly']} ({w['uid']}) [{w['tag']}]: {w['duration_str']} ({w['count']} times)")

        wrs = structured_telemetry.get("wakeup_reasons") or []
        if wrs:
            if filter_mode in ("night", "screen_off", "custom"):
                sec.append(
                    "\n=== ⏰ TOP KERNEL WAKEUP REASONS (CUMULATIVE CYCLE - NOT WINDOW-CLAMPED; USE IN-WINDOW COUNTS ABOVE FOR THIS SCOPE) ==="
                )
            else:
                sec.append("\n=== ⏰ TOP KERNEL WAKEUP REASONS (CUMULATIVE CYCLE) ===")
            for r in wrs[:10]:
                sec.append(f"• {r['reason']}: {r['duration_str']} ({r['count']} times)")

        return header + "\n".join(sec)

    lines = summary_text.splitlines() if isinstance(summary_text, str) else summary_text
    uid_map = extract_uid_mapping_from_text(summary_text)
    clean_lines = replace_uids_safely(lines, uid_map)

    # Fallback for legacy reports without structured_telemetry
    if filter_mode in ["night", "screen_off"]:
        screen_off_lines = []
        in_global_so = False
        for l in clean_lines[:60]:
            if "(on battery, screen off/doze)" in l:
                in_global_so = True
            elif in_global_so and ("(not on battery" in l or "(on battery, screen on)" in l or l.startswith("  UID ") or (l.startswith("  ") and not l.startswith("      "))):
                in_global_so = False
            if in_global_so:
                screen_off_lines.append(l)

        for l in clean_lines:
            l_lower = l.lower()
            if any(k in l_lower for k in [
                "while screen off", "screen off/doze", "wakelock", "wake_reason", "estimated power use",
                "partial wakelocks", "wake lock ", "cellular", "wifi", "radio", "ambient", "kernel", "alarm"
            ]):
                if l not in screen_off_lines:
                    screen_off_lines.append(l)
            elif l.startswith("    Uid ") or l.startswith("    com.") or " (" in l:
                if l not in screen_off_lines:
                    screen_off_lines.append(l)

        if screen_off_lines:
            return header + "\n".join(screen_off_lines[:220])

    return header + "\n".join(clean_lines[:200])

def parse_device_inventory(text):
    """Parse full_device_inventory.txt or device_profile.txt into structured sections, risks, and highlights."""
    if not text:
        return {}

    lines = [l.rstrip("\r\n") for l in text.splitlines()]
    sections = {}
    current_sec = "HEADER"
    sections[current_sec] = []

    sec_regex = re.compile(r'^===\s+([^=]+?)\s+===$')
    for line in lines:
        m = sec_regex.match(line.strip())
        if m:
            current_sec = m.group(1).strip()
            sections[current_sec] = []
        else:
            sections[current_sec].append(line)

    # Helper to parse key=value lines from multiple possible section aliases
    def parse_kv(sec_names):
        kv = {}
        for name in sec_names:
            for l in sections.get(name, []):
                if "=" in l:
                    k, v = l.split("=", 1)
                    kv[k.strip()] = v.strip()
        return kv

    global_settings = parse_kv(["SETTINGS_GLOBAL", "SETTINGS: GLOBAL"])
    secure_settings = parse_kv(["SETTINGS_SECURE", "SETTINGS: SECURE"])
    system_settings = parse_kv(["SETTINGS_SYSTEM", "SETTINGS: SYSTEM"])

    # 1. Build & OS Header
    header_kv = parse_kv(["DEVICE_HEADER", "HEADER"])
    build_lines = [l.strip() for l in sections.get("BUILD & OS PROPERTIES", []) if l.strip()]

    device_model = (
        header_kv.get("model") or
        header_kv.get("ro.product.model") or
        global_settings.get("device_name") or
        secure_settings.get("bluetooth_name") or
        (build_lines[2] if len(build_lines) > 2 else "Unknown Android Device")
    )
    os_build = (
        header_kv.get("build_id") or
        header_kv.get("ro.build.display.id") or
        (build_lines[0] if len(build_lines) > 0 else "Unknown Build")
    )
    android_version = (
        header_kv.get("android_version") or
        header_kv.get("ro.build.version.release") or
        (build_lines[1] if len(build_lines) > 1 else "Unknown")
    )

    # 2. Doze & Idle Whitelist
    doze_lines = sections.get("DEVICEIDLE", []) or sections.get("DEVICE IDLE / DOZE STATE", [])
    deep_state = "UNKNOWN"
    light_state = "UNKNOWN"
    for l in doze_lines:
        ll = l.lower()
        if "mdeepenabled=true" in ll or "deep-idle" in ll:
            deep_state = "ACTIVE"
        if "mlightenabled=true" in ll or "light-idle" in ll:
            light_state = "ACTIVE"

    doze_settings_kv = {}
    for l in doze_lines:
        s = l.strip()
        if "=" in s and not s.startswith("m") and not s.startswith("com."):
            k, v = s.split("=", 1)
            doze_settings_kv[k.strip()] = v.strip()

    user_whitelisted = []
    system_whitelisted = []
    user_whitelisted_pkgs = []
    system_whitelisted_pkgs = []

    in_user_wl = False
    in_sys_wl = False

    for l in doze_lines:
        s = l.strip()
        if not s:
            continue
        ll = s.lower()
        if "whitelist user apps:" in ll:
            in_user_wl = True
            in_sys_wl = False
            continue
        elif "whitelist system apps:" in ll or "whitelist (except idle) system apps:" in ll:
            in_sys_wl = True
            in_user_wl = False
            continue
        elif "whitelist" in ll and ("app ids:" in ll or "temp" in ll):
            in_user_wl = False
            in_sys_wl = False
            continue
        elif s.startswith("m") and "=" in s:
            in_user_wl = False
            in_sys_wl = False
            continue

        if in_user_wl:
            pkg = s.split()[0]
            if "." in pkg and pkg not in user_whitelisted_pkgs:
                user_whitelisted_pkgs.append(pkg)
                user_whitelisted.append({"package": pkg, "friendly": get_friendly_label(pkg), "type": "user"})
        elif in_sys_wl:
            pkg = s.split()[0]
            if "." in pkg and pkg not in system_whitelisted_pkgs:
                system_whitelisted_pkgs.append(pkg)
                system_whitelisted.append({"package": pkg, "friendly": get_friendly_label(pkg), "type": "system"})

    # Handle comma-separated legacy format: kind,pkg,uid
    for l in doze_lines:
        parts = l.strip().split(",")
        if len(parts) >= 2 and parts[0].strip() in ["user", "system"]:
            kind = parts[0].strip()
            pkg = parts[1].strip()
            friendly = get_friendly_label(pkg)
            item = {"package": pkg, "friendly": friendly, "type": kind}
            if kind == "user" and pkg not in user_whitelisted_pkgs:
                user_whitelisted_pkgs.append(pkg)
                user_whitelisted.append(item)
            elif kind == "system" and pkg not in system_whitelisted_pkgs:
                system_whitelisted_pkgs.append(pkg)
                system_whitelisted.append(item)

    # 3. Disabled packages
    disabled_lines = sections.get("DISABLED PACKAGES", [])
    disabled_packages = set()
    for l in disabled_lines:
        l_str = l.strip()
        if l_str.startswith("package:"):
            disabled_packages.add(l_str.split("package:", 1)[1].strip())
        elif l_str and not l_str.startswith("="):
            disabled_packages.add(l_str)

    for item in user_whitelisted:
        item["is_disabled"] = item["package"] in disabled_packages
    for item in system_whitelisted:
        item["is_disabled"] = item["package"] in disabled_packages

    # 4. AppOps parsing (prefer split *_ALLOW / *_IGNORE sections; preserve legacy fallback)
    def _parse_pkg_list(sec_names):
        items = []
        for sname in sec_names:
            for l in sections.get(sname, []):
                pkg = l.strip().split()[0] if l.strip() else ""
                if "." in pkg and pkg not in items:
                    items.append(pkg)
        return items

    has_split_appops = any(k in sections for k in ("APPOPS_RUN_IN_BG_ALLOW", "APPOPS_RUN_IN_BG_IGNORE", "APPOPS_RUN_ANY_IN_BG_ALLOW", "APPOPS_RUN_ANY_IN_BG_IGNORE"))

    if has_split_appops:
        appops_allow = _parse_pkg_list(["APPOPS_RUN_IN_BG_ALLOW", "BATTERY SAVER / POWER RESTRICTIONS"])
        appops_unrestricted = _parse_pkg_list(["APPOPS_RUN_ANY_IN_BG_ALLOW"])
        appops_wakelock_allowed = _parse_pkg_list(["APPOPS_WAKE_LOCK_ALLOW", "APPOPS WAKELOCK EXEMPTIONS"])
        appops_ignore = _parse_pkg_list(["APPOPS_RUN_IN_BG_IGNORE", "APPOPS_RUN_ANY_IN_BG_IGNORE", "APPOPS RESTRICTED APPS"])
    else:
        appops_allow = _parse_pkg_list(["APPOPS_RUN_IN_BG", "BATTERY SAVER / POWER RESTRICTIONS"])
        appops_unrestricted = _parse_pkg_list(["APPOPS_RUN_ANY_IN_BG"])
        appops_wakelock_allowed = []
        for l in sections.get("APPOPS_WAKE_LOCK", []) + sections.get("APPOPS WAKELOCK EXEMPTIONS", []):
            pkg = l.strip().split()[0] if l.strip() else ""
            if pkg and pkg not in appops_wakelock_allowed:
                appops_wakelock_allowed.append(pkg)
        appops_ignore = _parse_pkg_list(["APPOPS RESTRICTED APPS"])

    appops_location_allowed = _parse_pkg_list(["APPOPS LOCATION PERMISSIONS"])

    appops_allowed_items = [
        {"package": p, "friendly": get_friendly_label(p), "is_disabled": p in disabled_packages}
        for p in appops_allow
    ]

    netpolicy_lines = sections.get("NETWORK POLICY & DATA SAVER", [])
    restrict_background_data = False
    for l in netpolicy_lines:
        if "restrict_background=true" in l.lower() or "mrestrictbackground=true" in l.lower():
            restrict_background_data = True
            break

    # 5. Highlights for DeviceProfileView cards
    packages_lines = sections.get("PACKAGES_ENABLED", []) or sections.get("INSTALLED_PACKAGES", [])
    enabled_packages = []
    for l in packages_lines:
        l = l.strip()
        if l.startswith("package:"):
            enabled_packages.append(l[8:].strip())
        elif l and not l.startswith("="):
            enabled_packages.append(l)

    highlights = {
        "network_radio": {
            "mobile_data_always_on": global_settings.get("mobile_data_always_on", "0"),
            "cell_on": global_settings.get("cell_on", "1"),
            "airplane_mode_radios": global_settings.get("airplane_mode_radios", "cell,bluetooth,uwb,wifi,wimax"),
            "airplane_mode_toggleable_radios": global_settings.get("airplane_mode_toggleable_radios", "bluetooth,wifi"),
            "apn_db_carrier_id": global_settings.get("apn_db_carrier_id", "N/A"),
            "data_roaming": global_settings.get("data_roaming", "0")
        },
        "wifi_scanning": {
            "wifi_scan_always_enabled": global_settings.get("wifi_scan_always_enabled", "0"),
            "ble_scan_always_enabled": global_settings.get("ble_scan_always_enabled", "0"),
            "auto_wifi": global_settings.get("auto_wifi", "1"),
            "adaptive_connectivity_wifi_enabled": secure_settings.get("adaptive_connectivity_wifi_enabled", "1"),
            "wifi_wakeup_available": global_settings.get("wifi_wakeup_available", "0"),
            "wifi_watchdog_poor_network_test_enabled": global_settings.get("wifi_watchdog_poor_network_test_enabled", "0")
        },
        "display_aod": {
            "ambient_tilt_to_wake": secure_settings.get("doze_tilt_gesture") or global_settings.get("ambient_tilt_to_wake", "0"),
            "ambient_touch_to_wake": secure_settings.get("doze_tap_screen_gesture") or global_settings.get("ambient_touch_to_wake", "0"),
            "doze_always_on": secure_settings.get("doze_always_on", "0"),
            "peak_refresh_rate": system_settings.get("peak_refresh_rate", "60.0"),
            "screen_off_timeout": system_settings.get("screen_off_timeout", "15000"),
            "double_tap_to_wake": secure_settings.get("double_tap_to_wake", "0")
        },
        "location_ble": {
            "location_mode": secure_settings.get("location_mode", "3"),
            "location_background_throttle_interval_ms": global_settings.get("location_background_throttle_interval_ms", "600000"),
            "bluetooth_on": global_settings.get("bluetooth_on", "1"),
            "ble_scan_low_power_interval_ms": global_settings.get("ble_scan_low_power_interval_ms", "1400"),
            "assisted_gps_enabled": global_settings.get("assisted_gps_enabled", "1")
        },
        "doze_power": {
            "app_standby_enabled": global_settings.get("app_standby_enabled", "1"),
            "low_power_trigger_level": global_settings.get("low_power_trigger_level", "20"),
            "adaptive_charging_active_state": global_settings.get("adaptive_charging_active_state", "0"),
            "light_idle_to": doze_settings_kv.get("light_idle_to", "+5m0s0ms"),
            "idle_to": doze_settings_kv.get("idle_to", "+1h0m0s0ms"),
            "quick_doze_delay_to": doze_settings_kv.get("quick_doze_delay_to", "+1m0s0ms")
        }
    }

    # 6. Standby risks
    risks = []
    standby_risks = []

    active_user_wl = [u for u in user_whitelisted if not u.get("is_disabled")]
    if active_user_wl:
        names = ", ".join([u["friendly"] for u in active_user_wl])
        first_pkg = active_user_wl[0]["package"]
        risks.append({
            "severity": "HIGH",
            "key": f"{len(active_user_wl)} Doze User Whitelist Exemptions",
            "current_value": f"{len(active_user_wl)} apps",
            "recommended_value": "0 user apps",
            "impact": f"User apps exempt from Doze ({names}) wake CPU and network periodically in deep sleep.",
            "fix_cmd": f"adb shell dumpsys deviceidle whitelist -{first_pkg}",
            "title": f"{len(active_user_wl)} Active User Apps Exempt from Doze",
            "detail": f"The following user apps have full exemption from Android Doze deep sleep: {names}.",
            "setting": "Settings > Apps > Special App Access > Energy/Battery Optimization"
        })
        standby_risks.append(risks[-1])

    wifi_scan = global_settings.get("wifi_scan_always_enabled", "0")
    if wifi_scan == "1":
        risks.append({
            "severity": "MEDIUM",
            "key": "wifi_scan_always_enabled",
            "current_value": "1 (Enabled)",
            "recommended_value": "0 (Disabled)",
            "impact": "Location services continuously scan for Wi-Fi networks in background even when Wi-Fi is toggled off.",
            "fix_cmd": "adb shell settings put global wifi_scan_always_enabled 0",
            "title": "Wi-Fi Scanning Always Enabled",
            "detail": "Location services continuously scan for Wi-Fi networks even when Wi-Fi is turned off.",
            "setting": "Settings > Location > Location Services > Wi-Fi scanning"
        })
        standby_risks.append(risks[-1])

    ble_scan = global_settings.get("ble_scan_always_enabled", "0")
    if ble_scan == "1":
        risks.append({
            "severity": "LOW",
            "key": "ble_scan_always_enabled",
            "current_value": "1 (Enabled)",
            "recommended_value": "0 (Disabled)",
            "impact": "Continuous BLE scanning enabled in background for indoor location enhancement.",
            "fix_cmd": "adb shell settings put global ble_scan_always_enabled 0",
            "title": "Bluetooth Scanning Always Enabled",
            "detail": "Continuous BLE scanning enabled for location enhancement.",
            "setting": "Settings > Location > Location Services > Bluetooth scanning"
        })
        standby_risks.append(risks[-1])

    mobile_data_always = global_settings.get("mobile_data_always_on", "0")
    if mobile_data_always == "1":
        risks.append({
            "severity": "MEDIUM",
            "key": "mobile_data_always_on",
            "current_value": "1 (Always Active)",
            "recommended_value": "0 (Idle off on WiFi)",
            "impact": "Cellular modem keeps active data connection open even when connected to Wi-Fi.",
            "fix_cmd": "adb shell settings put global mobile_data_always_on 0",
            "title": "Mobile Data Always Active",
            "detail": "Cellular data remains active while connected to Wi-Fi, increasing modem idle power drain.",
            "setting": "Developer Options > Mobile data always active"
        })
        standby_risks.append(risks[-1])

    tilt_to_wake = secure_settings.get("doze_tilt_gesture") or global_settings.get("ambient_tilt_to_wake", "0")
    touch_to_wake = secure_settings.get("doze_tap_screen_gesture") or global_settings.get("ambient_touch_to_wake", "0")
    double_tap_wake = secure_settings.get("double_tap_to_wake", "0")
    if tilt_to_wake == "1" or touch_to_wake == "1" or double_tap_wake == "1":
        risks.append({
            "severity": "LOW",
            "key": "ambient_wake_gestures",
            "current_value": f"Tilt={tilt_to_wake}, Tap={touch_to_wake}",
            "recommended_value": "Disabled on high drain",
            "impact": "Hardware motion sensor and touch digitizer polling active during standby.",
            "fix_cmd": "adb shell settings put secure doze_tap_screen_gesture 0 && adb shell settings put secure doze_tilt_gesture 0",
            "title": "Ambient / Touch Wake Gestures Active",
            "detail": f"Hardware sensor polling active during standby (Tilt: {tilt_to_wake}, Touch: {touch_to_wake}).",
            "setting": "Settings > Display > Lock screen > Lift / Tap to check phone"
        })
        standby_risks.append(risks[-1])

    # 7. KPIs
    kpis = {
        "risk_count": len(risks),
        "whitelisted_user_apps": len(user_whitelisted_pkgs),
        "restricted_apps_count": len(appops_ignore),
        "unrestricted_apps_count": len(appops_unrestricted),
        "total_settings_keys": len(global_settings) + len(secure_settings) + len(system_settings)
    }

    return {
        "device_model": device_model,
        "os_build": os_build,
        "android_version": android_version,
        "doze_deep_state": deep_state,
        "doze_light_state": light_state,
        "enabled_packages": enabled_packages,
        "settings": {
            "global": global_settings,
            "secure": secure_settings,
            "system": system_settings
        },
        "highlights": highlights,
        "kpis": kpis,
        "risks": risks,
        "standby_risks": standby_risks,
        "doze_whitelist": {
            "user_apps": user_whitelisted_pkgs,
            "system_apps": system_whitelisted_pkgs
        },
        "appops_summary": {
            "ignore": appops_ignore,
            "unrestricted": appops_unrestricted,
            "foreground": [],
            "allow": appops_allow
        },
        "user_whitelisted": user_whitelisted,
        "system_whitelisted": system_whitelisted,
        "system_whitelisted_count": len(system_whitelisted),
        "disabled_packages": list(disabled_packages),
        "appops_allowed": appops_allowed_items,
        "appops_wakelock_allowed": appops_wakelock_allowed,
        "appops_location_allowed": appops_location_allowed,
        "appops_restricted": appops_ignore,
        "restrict_background_data": restrict_background_data,
        "key_settings": {
            "wifi_scan_always_enabled": wifi_scan,
            "ble_scan_always_enabled": ble_scan,
            "mobile_data_always_on": mobile_data_always,
            "adaptive_connectivity_wifi_enabled": secure_settings.get("adaptive_connectivity_wifi_enabled", "1"),
            "ambient_tilt_to_wake": tilt_to_wake,
            "ambient_touch_to_wake": touch_to_wake,
            "double_tap_to_wake": double_tap_wake,
            "peak_refresh_rate": system_settings.get("peak_refresh_rate", "60.0"),
            "screen_off_timeout_ms": system_settings.get("screen_off_timeout", "15000"),
            "low_power_trigger_level": global_settings.get("low_power_trigger_level", "20")
        },
        "raw_counts": {
            "global_count": len(global_settings),
            "secure_count": len(secure_settings),
            "system_count": len(system_settings)
        },
        "global_settings": global_settings,
        "secure_settings": secure_settings,
        "system_settings": system_settings
    }

def get_inventory_summary_for_llm(parsed_profile):
    """Format parsed device inventory into an executive telemetry block for LLM prompts."""
    if not parsed_profile:
        return ""
    
    user_wl_active = [u for u in parsed_profile.get("user_whitelisted", []) if not u.get("is_disabled")]
    user_wl_disabled = [u for u in parsed_profile.get("user_whitelisted", []) if u.get("is_disabled")]

    wl_str = "None (All user apps subject to Doze)"
    if user_wl_active:
        wl_str = ", ".join([f"{u['friendly']} ({u['package']})" for u in user_wl_active])
        if user_wl_disabled:
            wl_str += f" | (Note: {', '.join([d['package'] for d in user_wl_disabled])} are disabled via PM)"
    elif user_wl_disabled:
        wl_str = f"None active ({len(user_wl_disabled)} packages whitelisted but disabled via PM)"

    k_set = parsed_profile.get("key_settings", {})
    sec_set = parsed_profile.get("secure_settings", {})
    glob_set = parsed_profile.get("global_settings", {})

    wifi_scan_val = k_set.get("wifi_scan_always_enabled", "0")
    ble_scan_val = k_set.get("ble_scan_always_enabled", "0")
    mobile_data_always_val = k_set.get("mobile_data_always_on", "0")
    tilt_val = k_set.get("ambient_tilt_to_wake", "0")
    touch_val = k_set.get("ambient_touch_to_wake", "0")
    screen_to_sec = int(k_set.get("screen_off_timeout_ms", "15000")) // 1000

    # Always-on / ambient display
    aod_val = sec_set.get("doze_always_on", "0")
    doze_enabled_val = sec_set.get("doze_enabled", "0")
    aod_status = "Disabled (Off) ✅" if (aod_val == "0" or doze_enabled_val == "0") else "Enabled (AOD Active) ⚠️"

    # Preferred network
    pref_net = glob_set.get("preferred_network_mode", "Unknown")

    # App battery restrictions & location permissions (handle both str and dict entries safely)
    restricted_apps = parsed_profile.get("appops_restricted", [])
    location_apps = parsed_profile.get("appops_location_allowed", [])

    def _fmt_app_ref(item):
        if isinstance(item, dict):
            pkg = item.get("package", "")
            fr = item.get("friendly") or get_friendly_label(pkg)
            return f"{fr} ({pkg})" if pkg and pkg not in fr else (fr or pkg)
        pkg = str(item)
        fr = get_friendly_label(pkg)
        return f"{fr} ({pkg})" if pkg not in fr else fr

    restr_str = ", ".join(_fmt_app_ref(a) for a in restricted_apps) if restricted_apps else "None explicitly marked"
    loc_str = ", ".join(_fmt_app_ref(a) for a in location_apps[:12]) if location_apps else "Standard system/user permissions"

    lines = [
        "=== 📱 ACTIVE DEVICE CONFIGURATION & AUDITED SETTINGS (GROUND TRUTH FROM LATEST DEVICE PROFILE) ===",
        f"• Device: {parsed_profile.get('device_model', 'Unknown')} | OS Build: {parsed_profile.get('os_build', 'Unknown')} (Android {parsed_profile.get('android_version', '?')})",
        f"• Doze Deep Sleep Whitelist (Exempt User Apps): {wl_str}",
        f"• AppOps Unrestricted Background: " + (
            ", ".join([a["friendly"] for a in parsed_profile.get("appops_allowed", []) if not a.get("is_disabled")])
            if [a for a in parsed_profile.get("appops_allowed", []) if not a.get("is_disabled")] else "Default restricted (All user apps restricted)"
        ),
        f"• Apps ALREADY Explicitly Restricted in Settings/AppOps (RUN_IN_BACKGROUND IGNORED): {restr_str}",
        f"• Apps with Active Location Access (FINE/COARSE LOCATION): {loc_str}",
        f"• Radio & Scanning Settings (ALREADY CONFIGURED ON DEVICE):",
        f"   - Wi-Fi Always-Scan: {'ENABLED ⚠️' if wifi_scan_val == '1' else 'DISABLED (Off) ✅'}",
        f"   - Bluetooth (BLE) Always-Scan: {'ENABLED ⚠️' if ble_scan_val == '1' else 'DISABLED (Off) ✅'}",
        f"   - Mobile Data Always Active: {'ENABLED ⚠️' if mobile_data_always_val == '1' else 'DISABLED (Off) ✅'}",
        f"   - Preferred Network Mode: {pref_net}",
        f"• Display & Lock Screen (ALREADY CONFIGURED ON DEVICE):",
        f"   - Always-On Display (AOD / Ambient): {aod_status}",
        f"   - Lift / Tilt to Wake: {'ENABLED ⚠️' if tilt_val == '1' else 'DISABLED (Off) ✅'}",
        f"   - Tap to Wake: {'ENABLED ⚠️' if touch_val == '1' else 'DISABLED (Off) ✅'}",
        f"   - Screen Timeout: {screen_to_sec}s",
        "• PACKAGE EXISTENCE RULE: Only apps confirmed present in this profile or recorded in telemetry exist on this device. NEVER recommend disabling ('pm disable-user') or freezing unlisted packages.",
        "================================================================================================="
    ]
    return "\n".join(lines)


def format_bugreport_config_for_llm(
    config_snapshot,
    fallback_profile=None,
    report_timestamp=None,
    fallback_profile_timestamp=None,
):
    """Format point-in-time bugreport configuration as primary ground truth, falling back to Device Profile if needed."""
    if config_snapshot and isinstance(config_snapshot, dict) and config_snapshot.get("source") == "bugreport":
        s_glob = (config_snapshot.get("settings") or {}).get("global") or {}
        s_sec = (config_snapshot.get("settings") or {}).get("secure") or {}
        s_sys = (config_snapshot.get("settings") or {}).get("system") or {}
        doze = config_snapshot.get("doze") or {}
        appops = config_snapshot.get("appops") or {}
        buckets = config_snapshot.get("standby_buckets") or {}
        netp = config_snapshot.get("netpolicy") or {}

        wl_users = doze.get("whitelist_user_apps") or []
        wl_str = ", ".join(f"{get_friendly_label(p)} ({p})" for p in wl_users) if wl_users else "None"

        bg_ignore = appops.get("run_in_background_ignore") or []
        any_bg_ignore = appops.get("run_any_in_background_ignore") or []
        wl_ignore = appops.get("wake_lock_ignore") or []
        all_restricted = sorted(set(bg_ignore) | set(any_bg_ignore))

        def _fmt_pkgs(pkgs, limit=25):
            if not pkgs:
                return "None"
            shown = [f"{get_friendly_label(p)} ({p})" for p in pkgs[:limit]]
            suffix = f" ... (+{len(pkgs) - limit} more)" if len(pkgs) > limit else ""
            return ", ".join(shown) + suffix

        wifi_scan = s_glob.get("wifi_scan_always_enabled", "0")
        ble_scan = s_glob.get("ble_scan_always_enabled", "0")
        mob_always = s_glob.get("mobile_data_always_on", "0")
        pref_net = s_glob.get("preferred_network_mode", "Unknown")
        aod_on = s_sec.get("doze_always_on", "0")
        tilt_on = s_sec.get("doze_tilt_gesture") or s_glob.get("ambient_tilt_to_wake", "0")
        tap_on = s_sec.get("doze_tap_screen_gesture") or s_glob.get("ambient_touch_to_wake", "0")
        scr_to = int(s_sys.get("screen_off_timeout", "15000") or "15000") // 1000

        # Show notable restricted/exempted standby buckets
        bucket_highlights = []
        for pkg, info in list(buckets.items())[:25]:
            lbl = info.get("label", "") if isinstance(info, dict) else str(info)
            if lbl in ("EXEMPTED", "RESTRICTED", "RARE"):
                bucket_highlights.append(f"{pkg}={lbl}")

        lines = [
            "=== 📱 ACTIVE DEVICE CONFIGURATION & AUDITED SETTINGS (GROUND TRUTH: POINT-IN-TIME BUGREPORT CAPTURE) ===",
            f"• Doze State: Deep={'ENABLED' if doze.get('deep_enabled') else 'UNKNOWN/OFF'} | Light={'ENABLED' if doze.get('light_enabled') else 'UNKNOWN/OFF'}",
            f"• Doze Deep Sleep Whitelist (Exempt User Apps): {wl_str}",
            f"• Apps ALREADY Explicitly Restricted in Settings/AppOps (RUN_IN_BACKGROUND / RUN_ANY_IN_BACKGROUND = ignore): {_fmt_pkgs(all_restricted)}",
            f"• Apps with WAKE_LOCK = ignore: {_fmt_pkgs(wl_ignore, 15)}",
            f"• Notable App Standby Buckets: {', '.join(bucket_highlights[:12]) if bucket_highlights else 'Standard distribution'}",
            f"• Data Saver (NetPolicy Restrict Background): {'ENABLED' if netp.get('restrict_background') else 'Disabled'}",
            "• Radio & Scanning Settings (POINT-IN-TIME BUGREPORT VALUES):",
            f"   - Wi-Fi Always-Scan: {'ENABLED ⚠️' if wifi_scan == '1' else 'DISABLED (Off) ✅'}",
            f"   - Bluetooth (BLE) Always-Scan: {'ENABLED ⚠️' if ble_scan == '1' else 'DISABLED (Off) ✅'}",
            f"   - Mobile Data Always Active: {'ENABLED ⚠️' if mob_always == '1' else 'DISABLED (Off) ✅'}",
            f"   - Preferred Network Mode: {pref_net}",
            "• Display & Lock Screen (POINT-IN-TIME BUGREPORT VALUES):",
            f"   - Always-On Display (AOD / Ambient): {'ENABLED ⚠️' if aod_on == '1' else 'DISABLED (Off) ✅'}",
            f"   - Lift / Tilt to Wake: {'ENABLED ⚠️' if tilt_on == '1' else 'DISABLED (Off) ✅'}",
            f"   - Tap to Wake: {'ENABLED ⚠️' if tap_on == '1' else 'DISABLED (Off) ✅'}",
            f"   - Screen Timeout: {scr_to}s",
            "• CRITICAL RULE: For any package listed under 'Apps ALREADY Explicitly Restricted', DO NOT recommend running 'cmd appops set ... RUN_IN_BACKGROUND ignore' or 'RUN_ANY_IN_BACKGROUND ignore' again — it is ALREADY active in this bugreport.",
            "=================================================================================================",
        ]
        return "\n".join(lines)

    if fallback_profile:
        base_summary = get_inventory_summary_for_llm(fallback_profile)
        if report_timestamp and fallback_profile_timestamp:
            try:
                r_dt = pd.to_datetime(str(report_timestamp).replace(" ", "-", 2) if len(str(report_timestamp)) == 19 and " " in str(report_timestamp)[:11] else str(report_timestamp), errors="coerce")
                p_dt = pd.to_datetime(str(fallback_profile_timestamp), errors="coerce")
                if pd.notna(r_dt) and pd.notna(p_dt):
                    age_days = abs((r_dt - p_dt).days)
                    if age_days > 7:
                        warn = f"⚠️ STALENESS WARNING: Manual Device Profile was captured {age_days} days apart from this bugreport ({fallback_profile_timestamp} vs {report_timestamp}). Treat settings as approximate.\n"
                        return warn + base_summary
            except Exception:
                pass
        return base_summary
    return ""


def format_router_context_for_llm(active_routers):
    """Format active WiFi router profiles into an executive hardware context block for LLM prompts."""
    if not active_routers:
        return ""
    
    lines = [
        "=== 📡 KNOWN WIFI ROUTER ENVIRONMENT (USER NETWORK CONFIGURATION) ===",
        "The user has registered the following specific WiFi router(s) in their environment. When Wi-Fi standby energy, DTIM intervals, beacon wakeups, or AP power management are relevant, refer directly to this hardware and explain how to apply optimizations in that manufacturer's firmware interface:"
    ]
    
    for idx, r in enumerate(active_routers, 1):
        specs = r.get("specs", {})
        dtim_info = specs.get("dtim_support") or "Unspecified"
        dtim_val = specs.get("dtim_period") or specs.get("dtim_default")
        beacon_val = specs.get("beacon_interval")
        twt_val = specs.get("twt_support") or "Unspecified"
        uapsd_val = specs.get("uapsd_support")
        fw_path = specs.get("firmware_path", "Wireless > Advanced / Professional settings")
        wifi_gen = specs.get("wifi_standard") or specs.get("wifi_generation") or "Unspecified"
        bands_val = specs.get("bands")
        fast_roaming = specs.get("fast_roaming", "").lower().strip()
        band_steering = specs.get("band_steering", "").lower().strip()
        
        lines.append(f"\n[Router {idx}: {r['router_name']} ({r['brand']} {r['model']}) - Location: {r.get('location_tag', 'Home')}]")
        lines.append(f"• Hardware & Standard: {r['brand']} {r['model']} | {wifi_gen}")
        if bands_val:
            lines.append(f"• Supported Bands: {bands_val}")
        lines.append(f"• Firmware OS Family: {specs.get('firmware_family', 'Vendor Default')}")
        
        # Active power & roaming configurations
        if fast_roaming == "disabled":
            lines.append("• Fast Roaming (802.11r/k/v): DISABLED / OFF (User confirmed disabled in router settings - DO NOT recommend turning this off).")
        elif fast_roaming == "enabled":
            lines.append("• Fast Roaming (802.11r/k/v): ENABLED / ON (Consider advising to disable if mesh roaming scans cause standby wakeups).")
        elif fast_roaming == "unsupported":
            lines.append("• Fast Roaming (802.11r/k/v): UNSUPPORTED on this router.")
        elif fast_roaming:
            lines.append(f"• Fast Roaming: {specs.get('fast_roaming')}")

        if band_steering == "split_ssids":
            lines.append("• Band Steering: SPLIT SSIDs (Separate 2.4 GHz & 5 GHz networks - recommended for battery testing).")
        elif band_steering == "combined_ssid":
            lines.append("• Band Steering: COMBINED SSID (Unified 2.4 GHz / 5 GHz network).")
        elif band_steering == "unsupported":
            lines.append("• Band Steering: UNSUPPORTED.")
        elif band_steering:
            lines.append(f"• Band Steering / Roaming: {specs.get('band_steering')}")
        else:
            lines.append(f"• Band Steering / Roaming: {specs.get('band_steering', 'Supported')}")

        if dtim_val:
            lines.append(f"• Configured DTIM Period: {dtim_val}")
        lines.append(f"• DTIM Tuning Capability: {dtim_info}")
        if beacon_val:
            lines.append(f"• Configured Beacon Interval: {beacon_val}")
        lines.append(f"• Target Wake Time (TWT): {twt_val}")
        if uapsd_val:
            lines.append(f"• U-APSD / WMM Power Save: {uapsd_val}")

        # Generic custom properties
        custom_props = specs.get("custom_properties")
        if isinstance(custom_props, list):
            for prop in custom_props:
                if isinstance(prop, dict) and prop.get("key"):
                    lines.append(f"• Custom Config [{prop.get('key')}]: {prop.get('value', '')}")
        elif isinstance(custom_props, dict):
            for k, v in custom_props.items():
                if k:
                    lines.append(f"• Custom Config [{k}]: {v}")

        lines.append(f"• Firmware Navigation Path for Power Tuning: `{fw_path}`")
        if r.get("notes"):
            lines.append(f"• User Environment Notes: {r['notes']}")
            
    lines.append("===================================================================\n")
    return "\n".join(lines)

def compute_profile_diff(prof_a, prof_b):
    """Compute deterministic differences between two parsed device profiles (prof_a = baseline, prof_b = target)."""
    p_a = prof_a.get("parsed_data", {}) if isinstance(prof_a, dict) else {}
    p_b = prof_b.get("parsed_data", {}) if isinstance(prof_b, dict) else {}

    # 1. OS & Build differences
    build_a = p_a.get("os_build", "Unknown")
    build_b = p_b.get("os_build", "Unknown")
    build_changed = build_a != build_b

    model_a = p_a.get("device_model", "Unknown")
    model_b = p_b.get("device_model", "Unknown")

    # 2. Doze whitelist deltas
    wl_a_pkgs = {u["package"]: u for u in p_a.get("user_whitelisted", [])}
    wl_b_pkgs = {u["package"]: u for u in p_b.get("user_whitelisted", [])}
    
    wl_added = [wl_b_pkgs[k] for k in wl_b_pkgs if k not in wl_a_pkgs]
    wl_removed = [wl_a_pkgs[k] for k in wl_a_pkgs if k not in wl_b_pkgs]

    # 3. AppOps RUN_IN_BACKGROUND deltas
    ao_a_pkgs = {a["package"]: a for a in p_a.get("appops_allowed", [])}
    ao_b_pkgs = {a["package"]: a for a in p_b.get("appops_allowed", [])}

    ao_bg_added = [ao_b_pkgs[k] for k in ao_b_pkgs if k not in ao_a_pkgs]
    ao_bg_removed = [ao_a_pkgs[k] for k in ao_a_pkgs if k not in ao_b_pkgs]

    # 4. Settings deltas across Global, Secure, System
    settings_diff = []
    for scope in ["global_settings", "secure_settings", "system_settings"]:
        s_a = p_a.get(scope, {})
        s_b = p_b.get(scope, {})
        all_keys = set(s_a.keys()) | set(s_b.keys())
        scope_name = scope.replace("_settings", "").capitalize()
        for k in sorted(all_keys):
            val_a = s_a.get(k)
            val_b = s_b.get(k)
            if val_a != val_b:
                settings_diff.append({
                    "scope": scope_name,
                    "key": k,
                    "val_a": val_a if val_a is not None else "(Not set)",
                    "val_b": val_b if val_b is not None else "(Not set)"
                })

    # 5. Key Radio & Power Toggles delta
    ks_a = p_a.get("key_settings", {})
    ks_b = p_b.get("key_settings", {})
    key_toggles = {}
    for k in set(ks_a.keys()) | set(ks_b.keys()):
        va = ks_a.get(k)
        vb = ks_b.get(k)
        if va != vb:
            key_toggles[k] = {"baseline": va, "target": vb}

    return {
        "model_a": model_a,
        "model_b": model_b,
        "build_a": build_a,
        "build_b": build_b,
        "build_changed": build_changed,
        "wl_added": wl_added,
        "wl_removed": wl_removed,
        "ao_bg_added": ao_bg_added,
        "ao_bg_removed": ao_bg_removed,
        "settings_diff": settings_diff,
        "key_toggles": key_toggles,
        "has_changes": bool(build_changed or wl_added or wl_removed or ao_bg_added or ao_bg_removed or settings_diff)
    }

def format_profile_diff_for_llm(prof_a, prof_b, diff):
    """Format configuration diff into an executive payload for LLM analysis."""
    lines = [
        f"=== 📱 DEVICE CONFIGURATION DELTA SUMMARY ===",
        f"Baseline: {prof_a.get('profile_name', 'Profile A')} | Device: {diff['model_a']} | Build: {diff['build_a']}",
        f"Target:   {prof_b.get('profile_name', 'Profile B')} | Device: {diff['model_b']} | Build: {diff['build_b']}",
        f"OS Build Changed: {'YES (' + diff['build_a'] + ' -> ' + diff['build_b'] + ')' if diff['build_changed'] else 'NO (Same build)'}",
        "",
        "--- 🛡️ DOZE WHITELIST DELTAS ---",
    ]
    if diff["wl_added"]:
        lines.append(f"• User Apps ADDED to Doze Whitelist (Exempted): " + ", ".join([f"{u['friendly']} ({u['package']})" for u in diff["wl_added"]]))
    else:
        lines.append("• User Apps ADDED: None")

    if diff["wl_removed"]:
        lines.append(f"• User Apps REMOVED from Doze Whitelist (Now Subject to Doze): " + ", ".join([f"{u['friendly']} ({u['package']})" for u in diff["wl_removed"]]))
    else:
        lines.append("• User Apps REMOVED: None")

    lines.append("\n--- ⚡ APPOPS RUN_IN_BACKGROUND DELTAS ---")
    if diff["ao_bg_added"]:
        lines.append(f"• Apps Granted Background Permission: " + ", ".join([f"{a['friendly']} ({a['package']})" for a in diff["ao_bg_added"]]))
    else:
        lines.append("• Apps Granted Background Permission: None")

    if diff["ao_bg_removed"]:
        lines.append(f"• Apps Revoked/Restricted Background Permission: " + ", ".join([f"{a['friendly']} ({a['package']})" for a in diff["ao_bg_removed"]]))
    else:
        lines.append("• Apps Revoked Background Permission: None")

    lines.append("\n--- 📡 KEY POWER & SENSOR TOGGLES CHANGED ---")
    if diff["key_toggles"]:
        for k, v in diff["key_toggles"].items():
            lines.append(f"• {k}: {v['baseline']} -> {v['target']}")
    else:
        lines.append("• Key sensor/radio toggles: No change")

    lines.append(f"\n--- 🔍 ALL SETTINGS MODIFIED ({len(diff['settings_diff'])} total) ---")
    for s in diff["settings_diff"][:40]:  # Cap at top 40 to avoid context bloat
        lines.append(f"• [{s['scope']}] {s['key']}: '{s['val_a']}' -> '{s['val_b']}'")
    if len(diff["settings_diff"]) > 40:
        lines.append(f"... and {len(diff['settings_diff']) - 40} additional settings modified.")

    return "\n".join(lines)




