import functools
import io
import json
import os
import re
import zipfile
from typing import Any, Dict, Iterator, List, Optional

import db

_SERVICE_HDR_RE = re.compile(
    r"^(?:------\s+)?DUMP OF SERVICE(?:\s+CRITICAL|\s+HIGH)?\s+([a-zA-Z0-9_\.\-]+)"
)
DEFAULT_RETENTION_PER_DEVICE = 10


def get_archives_dir() -> str:
    """Return the persistent directory for raw bugreport archives."""
    db_dir = os.path.dirname(os.path.abspath(db.DB_PATH))
    arch_dir = os.path.join(db_dir, "archives")
    os.makedirs(arch_dir, exist_ok=True)
    return arch_dir


def get_retention_limit() -> int:
    """Return per-device archive retention limit (0 = unlimited, 1..100)."""
    raw = db.get_setting("raw_archive_retention_per_device", str(DEFAULT_RETENTION_PER_DEVICE))
    try:
        val = int(raw)
        if val <= 0:
            return 0
        return max(1, min(100, val))
    except Exception:
        return DEFAULT_RETENTION_PER_DEVICE


def _is_within_dir(candidate_path: str, base_dir: str) -> bool:
    try:
        real_cand = os.path.realpath(candidate_path)
        real_base = os.path.realpath(base_dir)
        return real_cand == real_base or real_cand.startswith(real_base + os.sep)
    except Exception:
        return False


def _sanitize_hash(file_hash: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_\-]", "", str(file_hash or ""))
    return cleaned or "archive"


def _archive_extension(filename: str, file_bytes: bytes) -> str:
    lower = (filename or "").lower()
    if lower.endswith(".zip") or file_bytes[:4] == b"PK\x03\x04":
        return ".zip"
    return ".txt"


def save_archive(file_hash: str, filename: str, file_bytes: bytes, device_key: str, prune: bool = False) -> str:
    """Persist raw bugreport archive under data/archives/<file_hash>.<ext>."""
    arch_dir = get_archives_dir()
    safe_hash = _sanitize_hash(file_hash)
    ext = _archive_extension(filename, file_bytes)
    target_path = os.path.join(arch_dir, f"{safe_hash}{ext}")
    if not _is_within_dir(target_path, arch_dir):
        raise ValueError("Invalid archive target path.")

    if not os.path.exists(target_path):
        with open(target_path, "wb") as f:
            f.write(file_bytes)

    if prune:
        prune_device_archives(device_key)
    return target_path


def delete_archive_if_unreferenced(archive_path: Optional[str]) -> bool:
    """Delete an archive file inside data/archives if no report row still references it."""
    if not archive_path:
        return False
    arch_dir = get_archives_dir()
    if not _is_within_dir(archive_path, arch_dir):
        return False

    conn = db.get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) AS cnt FROM reports WHERE archive_path = ?", (archive_path,))
    row = cursor.fetchone()
    conn.close()
    if row and int(row["cnt"]) > 0:
        return False

    removed = False
    for p in (archive_path, f"{archive_path}.services.json"):
        if os.path.isfile(p) and _is_within_dir(p, arch_dir):
            try:
                os.remove(p)
                removed = True
            except OSError:
                pass
    return removed


def prune_device_archives(device_key: str) -> int:
    """Enforce per-device raw archive retention limit, keeping parsed DB telemetry intact."""
    limit = get_retention_limit()
    if limit <= 0 or not device_key:
        return 0

    conn = db.get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, archive_path
        FROM reports
        WHERE device_key = ? AND archive_path IS NOT NULL AND archive_path != ''
        ORDER BY created_at DESC, id DESC
    """, (device_key,))
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()

    if len(rows) <= limit:
        return 0

    pruned = 0
    for r in rows[limit:]:
        old_path = r.get("archive_path")
        db.update_report_archive_path(r["id"], None)
        if old_path:
            delete_archive_if_unreferenced(old_path)
            pruned += 1
    return pruned


def resolve_report_archive_path(report: Dict[str, Any]) -> Optional[str]:
    """Safely resolve an existing raw bugreport archive (.zip or .txt) for a report."""
    arch_dir = get_archives_dir()
    raw_arch = report.get("archive_path")
    if raw_arch and isinstance(raw_arch, str) and os.path.isfile(raw_arch):
        if _is_within_dir(raw_arch, arch_dir):
            return os.path.realpath(raw_arch)

    # Fallback for local bugreports/ directory by basename
    filename = os.path.basename(str(report.get("filename") or "").strip())
    if filename:
        local_dir = os.path.abspath("bugreports")
        if os.path.isdir(local_dir):
            cand = os.path.join(local_dir, filename)
            if os.path.isfile(cand) and _is_within_dir(cand, local_dir):
                return os.path.realpath(cand)
    return None


def _select_zip_bugreport_member(zf: zipfile.ZipFile) -> Optional[str]:
    txt_infos = [info for info in zf.infolist() if not info.is_dir() and info.filename.lower().endswith(".txt")]
    if not txt_infos:
        return None
    bug_named = [info for info in txt_infos if "bugreport" in os.path.basename(info.filename).lower()]
    pool = bug_named if bug_named else txt_infos
    best = max(pool, key=lambda info: info.file_size)
    return best.filename


def _iter_bugreport_lines(archive_path: str) -> Iterator[str]:
    """Stream lines from a .zip or .txt bugreport without loading the whole dump into memory."""
    if archive_path.lower().endswith(".zip") or zipfile.is_zipfile(archive_path):
        with zipfile.ZipFile(archive_path, "r") as zf:
            member = _select_zip_bugreport_member(zf)
            if not member:
                return
            with zf.open(member, "r") as raw_f:
                wrapper = io.TextIOWrapper(raw_f, encoding="utf-8", errors="replace")
                for line in wrapper:
                    yield line.rstrip("\r\n")
    else:
        with open(archive_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                yield line.rstrip("\r\n")


@functools.lru_cache(maxsize=16)
def _scan_services_cached(real_path: str, mtime_ns: int) -> List[Dict[str, Any]]:
    services: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    for line_no, line in enumerate(_iter_bugreport_lines(real_path), start=1):
        m = _SERVICE_HDR_RE.match(line)
        if m:
            if current is not None:
                current["line_count"] = line_no - current["start_line"]
                services.append(current)
            current = {
                "service": m.group(1),
                "start_line": line_no,
                "line_count": 0,
            }
    if current is not None:
        # Approximate final count on last section
        services.append(current)
    return services


def list_services(archive_path: str, filter_text: Optional[str] = None) -> List[Dict[str, Any]]:
    """List available DUMP OF SERVICE sections inside a bugreport archive."""
    real_path = os.path.realpath(archive_path)
    arch_dir = get_archives_dir()
    sidecar = f"{real_path}.services.json"

    services: Optional[List[Dict[str, Any]]] = None
    if _is_within_dir(real_path, arch_dir) and os.path.isfile(sidecar):
        try:
            with open(sidecar, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, list):
                    services = loaded
        except Exception:
            services = None

    if services is None:
        stat = os.stat(real_path)
        services = list(_scan_services_cached(real_path, stat.st_mtime_ns))
        if _is_within_dir(real_path, arch_dir):
            try:
                with open(sidecar, "w", encoding="utf-8") as f:
                    json.dump(services, f)
            except Exception:
                pass

    q = (filter_text or "").strip().lower()
    if q:
        services = [s for s in services if q in s["service"].lower()]
    return services


def _compile_optional_regex(pattern: Optional[str]) -> Optional[re.Pattern]:
    if not pattern or not str(pattern).strip():
        return None
    raw = str(pattern).strip()
    try:
        return re.compile(raw, re.IGNORECASE)
    except re.error:
        return re.compile(re.escape(raw), re.IGNORECASE)


def inspect_service(
    archive_path: str,
    service_name: str,
    filter_regex: Optional[str] = None,
    max_lines: int = 80,
    offset_lines: int = 0,
) -> Dict[str, Any]:
    """Stream and filter a specific DUMP OF SERVICE section from the raw bugreport."""
    target = (service_name or "").strip()
    if not target:
        return {"error": "service_name is required."}

    all_svcs = list_services(archive_path)
    exact = [s for s in all_svcs if s["service"].lower() == target.lower()]
    if not exact:
        suggestions = [s["service"] for s in all_svcs if target.lower() in s["service"].lower()][:12]
        return {
            "error": f"Service '{target}' not found in bugreport.",
            "suggestions": suggestions,
        }

    resolved_name = exact[0]["service"]
    eff_max = max(1, min(150, int(max_lines or 80)))
    eff_offset = max(0, int(offset_lines or 0))
    rx = _compile_optional_regex(filter_regex)

    in_target = False
    total_lines = 0
    matched_lines = 0
    collected: List[str] = []
    truncated = False

    for line in _iter_bugreport_lines(archive_path):
        m = _SERVICE_HDR_RE.match(line)
        if m:
            sec_name = m.group(1)
            if in_target and sec_name.lower() != resolved_name.lower():
                break
            if sec_name.lower() == resolved_name.lower():
                in_target = True
                continue
        if not in_target:
            continue

        total_lines += 1
        if rx is not None and not rx.search(line):
            continue
        matched_lines += 1
        if matched_lines <= eff_offset:
            continue
        if len(collected) < eff_max:
            collected.append(line[:400])
        else:
            truncated = True

    return {
        "service": resolved_name,
        "total_lines": total_lines,
        "matched_lines": matched_lines,
        "offset_lines": eff_offset,
        "returned_lines": len(collected),
        "truncated": truncated,
        "lines": collected,
    }


def search_bugreport(
    archive_path: str,
    pattern: str,
    service_hint: Optional[str] = None,
    max_matches: int = 40,
) -> Dict[str, Any]:
    """Targeted regex grep across a raw bugreport archive with bounded output."""
    pat = (pattern or "").strip()
    if not pat:
        return {"error": "pattern is required."}

    rx = _compile_optional_regex(pat)
    hint = (service_hint or "").strip().lower()
    eff_max = max(1, min(80, int(max_matches or 40)))

    current_service = "(header)"
    matches: List[Dict[str, Any]] = []
    truncated = False

    for line_no, line in enumerate(_iter_bugreport_lines(archive_path), start=1):
        m = _SERVICE_HDR_RE.match(line)
        if m:
            current_service = m.group(1)
        if hint and hint not in current_service.lower():
            continue
        if rx and rx.search(line):
            if len(matches) < eff_max:
                matches.append({
                    "service": current_service,
                    "line_no": line_no,
                    "text": line[:320],
                })
            else:
                truncated = True
                break

    return {
        "pattern": pat,
        "service_hint": service_hint or "",
        "match_count": len(matches),
        "truncated": truncated,
        "matches": matches,
    }
