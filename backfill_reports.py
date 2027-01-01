import argparse
import os
import re
import shutil
import tempfile
import zipfile
from datetime import datetime
from typing import Dict, Any, List, Optional

import db
import parser


def _find_archive_for_report(report: Dict[str, Any], search_dir: str) -> Optional[str]:
    fname = report.get("filename") or ""
    if not fname:
        return None
    basename = os.path.basename(fname)
    direct = os.path.join(search_dir, basename)
    if os.path.exists(direct):
        return direct
    fallback = os.path.join("bugreports", basename)
    if os.path.exists(fallback):
        return fallback
    if os.path.exists(fname):
        return fname
    return None


def _reparse_report_file(filepath: str, filename: str, timestamp_str: str) -> Dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmpdir:
        target_txt = filepath
        if filename.endswith(".zip"):
            with zipfile.ZipFile(filepath, "r") as z:
                txt_name = None
                for name in z.namelist():
                    if (name.startswith("bugreport-") or "bugreport" in name) and name.endswith(".txt"):
                        txt_name = name
                        break
                if not txt_name:
                    for name in z.namelist():
                        if name.endswith(".txt"):
                            txt_name = name
                            break
                if not txt_name:
                    raise ValueError(f"No bugreport .txt inside {filename}")
                z.extract(txt_name, tmpdir)
                target_txt = os.path.join(tmpdir, txt_name)

        uid_map = parser.extract_uid_mapping(target_txt)
        power_lines, wake_lines, device_info_str = parser.extract_batterystats(target_txt)
        wakeup_reason_lines = parser.extract_wakeup_reasons(target_txt)
        extras = parser.extract_batterystats_extras(target_txt, uid_map=uid_map)
        year_match = re.search(r"(\d{4})", timestamp_str or "")
        base_year = year_match.group(1) if year_match else str(datetime.now().year)
        timeline_rollups = parser.extract_timeline_rollups(
            target_txt, base_year=base_year, uid_map=uid_map, reference_ts=timestamp_str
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

        clean_power = parser.replace_uids_safely(power_lines, uid_map)
        clean_wake = parser.replace_uids_safely(wake_lines, uid_map)
        summary_text = "Estimated Power Use:\n" + "".join(clean_power)
        summary_text += "\n\nPartial Wakelocks:\n" + "".join(clean_wake)
        chart_df = parser.extract_chart_data(clean_power, uid_map, structured_telemetry=structured_telemetry)

        history_df = parser.extract_battery_history(target_txt, base_year=base_year, reference_ts=timestamp_str)
        raw_events = parser.extract_timeline_events(target_txt, base_year=base_year, reference_ts=timestamp_str)
        timeline_events = parser.compact_timeline_events(raw_events)

        return {
            "summary_text": summary_text,
            "chart_df": chart_df,
            "history_df": history_df,
            "config_snapshot": config_snapshot,
            "structured_telemetry": structured_telemetry,
            "timeline_events": timeline_events,
            "device_info": device_info_str,
        }


def backfill_existing_reports(
    search_dir: str = "bugreports",
    report_ids: Optional[List[int]] = None,
    limit: Optional[int] = None,
    backup: bool = False,
    dry_run: bool = False,
    fix_profiles: bool = True,
    only_missing: bool = False,
) -> Dict[str, Any]:
    """Idempotently re-parse existing DB reports from local bugreport archives without altering user metadata or analyses."""
    db.init_db()

    backup_path = None
    if backup and not dry_run and os.path.exists(db.DB_PATH):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = f"{db.DB_PATH}.bak.{ts}"
        shutil.copy2(db.DB_PATH, backup_path)

    populated_ids = set()
    if only_missing:
        conn = db.get_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT id FROM reports
            WHERE structured_telemetry_json IS NOT NULL
              AND structured_telemetry_json != ''
              AND structured_telemetry_json != '{}'
              AND timeline_events_json IS NOT NULL
              AND timeline_events_json != ''
              AND timeline_events_json != '[]'
        """)
        populated_ids = {row[0] for row in cur.fetchall()}
        conn.close()

    summaries = db.get_all_reports_summary()
    if report_ids:
        id_set = set(report_ids)
        summaries = [s for s in summaries if s["id"] in id_set]
    if limit and limit > 0:
        summaries = summaries[:limit]

    scanned = 0
    updated = 0
    skipped = 0
    failed = 0
    details: List[Dict[str, Any]] = []

    total_count = len(summaries)
    for idx, s in enumerate(summaries, 1):
        scanned += 1
        rid = s["id"]
        if only_missing and rid in populated_ids:
            skipped += 1
            details.append({"id": rid, "filename": s.get("filename"), "status": "skipped", "reason": "already_populated"})
            print(f"[{idx}/{total_count}] #{rid} {s.get('filename')}: skipped (already_populated)", flush=True)
            continue
        archive_path = _find_archive_for_report(s, search_dir)
        if not archive_path:
            skipped += 1
            details.append({"id": rid, "filename": s.get("filename"), "status": "skipped", "reason": "archive_not_found"})
            print(f"[{idx}/{total_count}] #{rid} {s.get('filename')}: skipped (archive_not_found)", flush=True)
            continue

        try:
            with open(archive_path, "rb") as f:
                actual_hash = parser.calculate_sha256(f.read())
            if s.get("file_hash") and actual_hash != s["file_hash"]:
                skipped += 1
                details.append({"id": rid, "filename": s.get("filename"), "status": "skipped", "reason": "hash_mismatch"})
                continue

            parsed = _reparse_report_file(archive_path, s.get("filename", ""), s.get("timestamp_str", ""))
            if not dry_run:
                db.update_report_parsed_data(
                    report_id=rid,
                    summary_text=parsed["summary_text"],
                    chart_df=parsed["chart_df"],
                    history_df=parsed["history_df"],
                    config_snapshot=parsed["config_snapshot"],
                    structured_telemetry=parsed["structured_telemetry"],
                    timeline_events=parsed["timeline_events"],
                    device_info=parsed["device_info"],
                )
            updated += 1
            details.append({
                "id": rid,
                "filename": s.get("filename"),
                "status": "dry_run" if dry_run else "updated",
                "timeline_events_count": len(parsed["timeline_events"]),
                "has_config": bool(parsed["config_snapshot"]),
            })
            print(f"[{idx}/{total_count}] #{rid} {s.get('filename')}: {'dry_run' if dry_run else 'updated'} (events={len(parsed['timeline_events'])})", flush=True)
        except Exception as e:
            failed += 1
            details.append({"id": rid, "filename": s.get("filename"), "status": "failed", "reason": str(e)})
            print(f"[{idx}/{total_count}] #{rid} {s.get('filename')}: failed ({e})", flush=True)

    profiles_updated = 0
    if fix_profiles:
        for p in db.get_all_device_profiles():
            full_p = db.get_device_profile(p["id"])
            if full_p and full_p.get("raw_content"):
                try:
                    new_parsed = parser.parse_device_inventory(full_p["raw_content"])
                    if not dry_run:
                        db.save_device_profile(
                            full_p["profile_name"],
                            full_p["raw_content"],
                            new_parsed,
                            profile_id=full_p["id"],
                        )
                    profiles_updated += 1
                except Exception:
                    pass

    return {
        "backup_path": backup_path,
        "scanned": scanned,
        "updated": updated,
        "skipped": skipped,
        "failed": failed,
        "profiles_updated": profiles_updated,
        "details": details,
    }


def main():
    ap = argparse.ArgumentParser(description="Backfill BatteryOracle SQLite reports from local bugreport archives.")
    ap.add_argument("--dir", default="bugreports", help="Directory containing bugreport .zip/.txt files")
    ap.add_argument("--limit", type=int, default=None, help="Maximum number of recent reports to process")
    ap.add_argument("--backup", action="store_true", help="Create timestamped DB backup before updating")
    ap.add_argument("--dry-run", action="store_true", help="Inspect without writing to DB")
    ap.add_argument("--no-fix-profiles", action="store_true", help="Skip re-parsing stored device profiles")
    ap.add_argument("--only-missing", action="store_true", help="Skip reports that already have structured telemetry and timeline events")
    args = ap.parse_args()

    res = backfill_existing_reports(
        search_dir=args.dir,
        limit=args.limit,
        backup=args.backup,
        dry_run=args.dry_run,
        fix_profiles=not args.no_fix_profiles,
        only_missing=args.only_missing,
    )
    print(f"Backup: {res['backup_path']}")
    print(f"Scanned: {res['scanned']} | Updated: {res['updated']} | Skipped: {res['skipped']} | Failed: {res['failed']} | Profiles Fixed: {res['profiles_updated']}")
    for d in res["details"]:
        print(" ", d)


if __name__ == "__main__":
    main()
