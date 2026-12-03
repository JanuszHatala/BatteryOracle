import os
import sqlite3
import json
import io
import threading
from typing import Optional
import pandas as pd
from datetime import datetime

_ARTIFACT_LOCK = threading.Lock()

def _resolve_db_path() -> str:
    env_path = os.environ.get("BATTERY_ORACLE_DB_PATH")
    if env_path:
        return env_path
    if os.path.exists(os.path.join("data", "battery_oracle.db")):
        return os.path.join("data", "battery_oracle.db")
    if os.path.exists("data"):
        return os.path.join("data", "battery_oracle.db")
    return "battery_oracle.db"

DB_PATH = _resolve_db_path()

def get_connection():
    db_dir = os.path.dirname(DB_PATH)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    cursor = conn.cursor()
    
    # 1. Reports table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_hash TEXT UNIQUE NOT NULL,
            filename TEXT NOT NULL,
            custom_name TEXT NOT NULL,
            description TEXT DEFAULT '',
            timestamp_str TEXT,
            device_info TEXT,
            summary_text TEXT NOT NULL,
            chart_data_json TEXT NOT NULL,
            history_data_json TEXT NOT NULL,
            initial_analysis TEXT NOT NULL,
            reasoning_trace TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Safe migrations for reports if custom night window or analysis_updated_at columns are missing
    cursor.execute("PRAGMA table_info(reports)")
    r_cols = [col["name"] for col in cursor.fetchall()]
    if "custom_night_start" not in r_cols:
        cursor.execute("ALTER TABLE reports ADD COLUMN custom_night_start TEXT DEFAULT NULL")
    if "custom_night_end" not in r_cols:
        cursor.execute("ALTER TABLE reports ADD COLUMN custom_night_end TEXT DEFAULT NULL")
    if "analysis_updated_at" not in r_cols:
        cursor.execute("ALTER TABLE reports ADD COLUMN analysis_updated_at TEXT DEFAULT NULL")
    if "analyses_json" not in r_cols:
        cursor.execute("ALTER TABLE reports ADD COLUMN analyses_json TEXT DEFAULT '{}'")
    if "config_snapshot_json" not in r_cols:
        cursor.execute("ALTER TABLE reports ADD COLUMN config_snapshot_json TEXT DEFAULT '{}'")
    if "structured_telemetry_json" not in r_cols:
        cursor.execute("ALTER TABLE reports ADD COLUMN structured_telemetry_json TEXT DEFAULT '{}'")
    if "timeline_events_json" not in r_cols:
        cursor.execute("ALTER TABLE reports ADD COLUMN timeline_events_json TEXT DEFAULT '[]'")
    
    # 2. Chat Threads table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS chat_threads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER,
            title TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(report_id) REFERENCES reports(id) ON DELETE CASCADE
        )
    """)
    
    # 3. Chat Messages table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER,
            thread_id INTEGER,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            filter_context TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(report_id) REFERENCES reports(id) ON DELETE CASCADE,
            FOREIGN KEY(thread_id) REFERENCES chat_threads(id) ON DELETE CASCADE
        )
    """)
    
    # Safe migrations for chat_messages if columns missing
    cursor.execute("PRAGMA table_info(chat_messages)")
    columns = [col["name"] for col in cursor.fetchall()]
    if "thread_id" not in columns:
        cursor.execute("ALTER TABLE chat_messages ADD COLUMN thread_id INTEGER")
    if "filter_context" not in columns:
        cursor.execute("ALTER TABLE chat_messages ADD COLUMN filter_context TEXT DEFAULT ''")
    if "is_collapsed" not in columns:
        cursor.execute("ALTER TABLE chat_messages ADD COLUMN is_collapsed INTEGER DEFAULT 0")
    
    # 4. Token Ledger table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS token_ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER,
            thread_id INTEGER,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            prompt_tokens INTEGER NOT NULL,
            completion_tokens INTEGER NOT NULL,
            cached_tokens INTEGER DEFAULT 0,
            total_tokens INTEGER NOT NULL,
            cost_usd REAL DEFAULT 0.0,
            action_type TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # 5. Settings table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)
    
    # 6. Combined analyses table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS combined_analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_ids_key TEXT UNIQUE NOT NULL,
            analysis_text TEXT NOT NULL,
            reasoning_trace TEXT DEFAULT '',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 7. Device Profiles table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS device_profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_name TEXT NOT NULL,
            device_model TEXT,
            os_build TEXT,
            raw_content TEXT NOT NULL,
            parsed_json TEXT NOT NULL,
            ai_analysis TEXT DEFAULT '',
            ai_analysis_trace TEXT DEFAULT '',
            ai_analysis_updated_at TEXT DEFAULT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("PRAGMA table_info(device_profiles)")
    p_cols = [col["name"] for col in cursor.fetchall()]
    if "ai_analysis_updated_at" not in p_cols:
        cursor.execute("ALTER TABLE device_profiles ADD COLUMN ai_analysis_updated_at TEXT DEFAULT NULL")

    # 8. WiFi Routers table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS wifi_routers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            router_name TEXT NOT NULL,
            brand TEXT NOT NULL,
            model TEXT NOT NULL,
            location_tag TEXT DEFAULT 'Home',
            is_active INTEGER DEFAULT 1,
            specs_json TEXT NOT NULL,
            notes TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 9. Interactive Agent Sessions table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS agent_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER NOT NULL,
            scope TEXT NOT NULL DEFAULT 'night',
            custom_start TEXT DEFAULT NULL,
            custom_end TEXT DEFAULT NULL,
            status TEXT NOT NULL DEFAULT 'investigating',
            provider_used TEXT DEFAULT '',
            model_used TEXT DEFAULT '',
            tool_policies_json TEXT DEFAULT '{}',
            trace_json TEXT DEFAULT '[]',
            qa_history_json TEXT DEFAULT '[]',
            pending_questions_json TEXT DEFAULT '[]',
            pending_tool_approval_json TEXT DEFAULT '{}',
            working_digest TEXT DEFAULT '',
            findings_summary TEXT DEFAULT '',
            context_stats_json TEXT DEFAULT '{}',
            final_report_md TEXT DEFAULT '',
            memory_updates_json TEXT DEFAULT '[]',
            messages_json TEXT DEFAULT '[]',
            hypotheses_json TEXT DEFAULT '[]',
            compactor_provider_used TEXT DEFAULT '',
            compactor_model_used TEXT DEFAULT '',
            last_error_json TEXT DEFAULT '{}',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(report_id) REFERENCES reports(id) ON DELETE CASCADE
        )
    """)
    cursor.execute("PRAGMA table_info(agent_sessions)")
    as_cols = [col["name"] for col in cursor.fetchall()]
    if "findings_summary" not in as_cols:
        cursor.execute("ALTER TABLE agent_sessions ADD COLUMN findings_summary TEXT DEFAULT ''")
    if "messages_json" not in as_cols:
        cursor.execute("ALTER TABLE agent_sessions ADD COLUMN messages_json TEXT DEFAULT '[]'")
    if "hypotheses_json" not in as_cols:
        cursor.execute("ALTER TABLE agent_sessions ADD COLUMN hypotheses_json TEXT DEFAULT '[]'")
    if "compactor_provider_used" not in as_cols:
        cursor.execute("ALTER TABLE agent_sessions ADD COLUMN compactor_provider_used TEXT DEFAULT ''")
    if "compactor_model_used" not in as_cols:
        cursor.execute("ALTER TABLE agent_sessions ADD COLUMN compactor_model_used TEXT DEFAULT ''")
    if "last_error_json" not in as_cols:
        cursor.execute("ALTER TABLE agent_sessions ADD COLUMN last_error_json TEXT DEFAULT '{}'")

    # 10. Tier-2 Long-Term Agent Brain Memory table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS agent_memory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            device_key TEXT NOT NULL,
            category TEXT NOT NULL,
            entity_key TEXT NOT NULL,
            summary TEXT NOT NULL,
            evidence_json TEXT DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'active',
            confidence REAL DEFAULT 0.85,
            occurrence_count INTEGER DEFAULT 1,
            pinned INTEGER DEFAULT 0,
            first_seen_report_id INTEGER DEFAULT NULL,
            last_seen_report_id INTEGER DEFAULT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(device_key, category, entity_key)
        )
    """)

    # 11. Tier-1 Compact Core Device Brain Cards table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS device_brain_cards (
            device_key TEXT PRIMARY KEY,
            card_markdown TEXT NOT NULL DEFAULT '',
            token_estimate INTEGER DEFAULT 0,
            active_memory_count INTEGER DEFAULT 0,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 12. Versioned Report Artifacts table (Canvas & Artifacts Library)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS report_artifacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER NOT NULL,
            scope TEXT NOT NULL DEFAULT 'all',
            version INTEGER NOT NULL,
            title TEXT NOT NULL,
            mode TEXT NOT NULL DEFAULT 'interactive',
            session_id INTEGER DEFAULT NULL,
            content_md TEXT NOT NULL,
            summary_snippet TEXT DEFAULT '',
            metadata_json TEXT DEFAULT '{}',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(report_id) REFERENCES reports(id) ON DELETE CASCADE,
            FOREIGN KEY(session_id) REFERENCES agent_sessions(id) ON DELETE SET NULL
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_report_artifacts_rep_scope
        ON report_artifacts(report_id, scope, version DESC)
    """)

    conn.commit()
    conn.close()

# --- Report CRUD ---

def save_report(file_hash, filename, custom_name, description, timestamp_str, device_info,
                summary_text, chart_df, history_df, initial_analysis, reasoning_trace="", analysis_updated_at=None,
                analyses_json=None, config_snapshot=None, structured_telemetry=None, timeline_events=None):
    conn = get_connection()
    cursor = conn.cursor()
    
    chart_json = chart_df.to_json(orient='split') if chart_df is not None and not chart_df.empty else "{}"
    hist_json = history_df.to_json(orient='split', date_format='iso') if history_df is not None and not history_df.empty else "{}"
    now_str = analysis_updated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cfg_json = json.dumps(config_snapshot or {}, default=str)
    st_json = json.dumps(structured_telemetry or {}, default=str)
    tl_json = json.dumps(timeline_events or [], default=str)

    if not analyses_json:
        init_map = {
            "all": {
                "text": initial_analysis or "",
                "trace": reasoning_trace or "",
                "updated_at": now_str
            }
        }
        analyses_json_str = json.dumps(init_map)
    else:
        analyses_json_str = analyses_json if isinstance(analyses_json, str) else json.dumps(analyses_json)

    cursor.execute("""
        INSERT INTO reports (
            file_hash, filename, custom_name, description, timestamp_str, device_info,
            summary_text, chart_data_json, history_data_json, initial_analysis, reasoning_trace,
            analysis_updated_at, analyses_json, config_snapshot_json, structured_telemetry_json, timeline_events_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        file_hash, filename, custom_name, description, timestamp_str, device_info,
        summary_text, chart_json, hist_json, initial_analysis, reasoning_trace,
        now_str, analyses_json_str, cfg_json, st_json, tl_json
    ))
    
    report_id = cursor.lastrowid
    conn.commit()
    conn.close()
    
    invalidate_report_cache()
    # Create default initial thread for this report
    create_thread(report_id, "General Diagnostics")
    return report_id


def update_report_parsed_data(report_id, summary_text, chart_df, history_df,
                              config_snapshot=None, structured_telemetry=None,
                              timeline_events=None, device_info=None):
    """Safely update parsed telemetry columns on an existing report without touching user metadata, analyses, or chats."""
    conn = get_connection()
    cursor = conn.cursor()
    chart_json = chart_df.to_json(orient='split') if chart_df is not None and not chart_df.empty else "{}"
    hist_json = history_df.to_json(orient='split', date_format='iso') if history_df is not None and not history_df.empty else "{}"
    cfg_json = json.dumps(config_snapshot or {}, default=str)
    st_json = json.dumps(structured_telemetry or {}, default=str)
    tl_json = json.dumps(timeline_events or [], default=str)

    if device_info:
        cursor.execute("""
            UPDATE reports
            SET summary_text = ?, chart_data_json = ?, history_data_json = ?,
                config_snapshot_json = ?, structured_telemetry_json = ?, timeline_events_json = ?,
                device_info = ?
            WHERE id = ?
        """, (summary_text, chart_json, hist_json, cfg_json, st_json, tl_json, device_info, report_id))
    else:
        cursor.execute("""
            UPDATE reports
            SET summary_text = ?, chart_data_json = ?, history_data_json = ?,
                config_snapshot_json = ?, structured_telemetry_json = ?, timeline_events_json = ?
            WHERE id = ?
        """, (summary_text, chart_json, hist_json, cfg_json, st_json, tl_json, report_id))
    conn.commit()
    conn.close()
    invalidate_report_cache(report_id)

# In-memory report cache to prevent redundant heavy JSON parsing
_REPORT_CACHE = {}

def invalidate_report_cache(report_id=None):
    global _REPORT_CACHE
    if report_id is not None:
        _REPORT_CACHE.pop(report_id, None)
    else:
        _REPORT_CACHE.clear()

def get_report_by_hash(file_hash):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM reports WHERE file_hash = ?", (file_hash,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return _deserialize_report(dict(row))
    return None

def get_report_by_id(report_id):
    if report_id in _REPORT_CACHE:
        return _REPORT_CACHE[report_id]
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM reports WHERE id = ?", (report_id,))
    row = cursor.fetchone()
    conn.close()
    if row:
        rep = _deserialize_report(dict(row))
        _REPORT_CACHE[report_id] = rep
        return rep
    return None

def get_all_reports_summary():
    """Retrieve metadata summary for all reports without deserializing heavy JSON data."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, file_hash, filename, custom_name, description, timestamp_str, 
               device_info, created_at, analysis_updated_at, custom_night_start, custom_night_end 
        FROM reports 
        ORDER BY created_at DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_all_reports():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM reports ORDER BY created_at DESC")
    rows = cursor.fetchall()
    conn.close()
    return [get_report_by_id(r["id"]) for r in rows]

def update_report_metadata(report_id, custom_name, description):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE reports 
        SET custom_name = ?, description = ? 
        WHERE id = ?
    """, (custom_name, description, report_id))
    conn.commit()
    conn.close()
    invalidate_report_cache(report_id)

def update_report_night_window(report_id, start_dt, end_dt):
    """Persist custom night window boundaries for a report, or reset to NULL."""
    conn = get_connection()
    cursor = conn.cursor()
    s_val = start_dt.isoformat() if hasattr(start_dt, "isoformat") else (str(start_dt) if start_dt is not None else None)
    e_val = end_dt.isoformat() if hasattr(end_dt, "isoformat") else (str(end_dt) if end_dt is not None else None)
    cursor.execute("""
        UPDATE reports
        SET custom_night_start = ?, custom_night_end = ?
        WHERE id = ?
    """, (s_val, e_val, report_id))
    conn.commit()
    conn.close()
    invalidate_report_cache(report_id)

def update_report_analysis(report_id, analysis_text, reasoning_trace="", updated_at=None, scope="all", meta=None):
    conn = get_connection()
    cursor = conn.cursor()
    now_str = updated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Fetch existing analyses_json and fallback info
    cursor.execute("SELECT analyses_json, initial_analysis, reasoning_trace, analysis_updated_at FROM reports WHERE id = ?", (report_id,))
    row = cursor.fetchone()
    analyses = {}
    if row:
        raw_json = row["analyses_json"]
        if raw_json:
            try:
                analyses = json.loads(raw_json)
            except Exception:
                analyses = {}
        if not analyses and row["initial_analysis"]:
            analyses["all"] = {
                "text": row["initial_analysis"],
                "trace": row["reasoning_trace"] or "",
                "updated_at": row["analysis_updated_at"] or now_str
            }

    norm_scope = (scope or "all").lower().strip()
    entry = {
        "text": analysis_text,
        "trace": reasoning_trace or "",
        "updated_at": now_str
    }
    if meta and isinstance(meta, dict):
        for mk, mv in meta.items():
            if mv is not None:
                entry[mk] = mv
    analyses[norm_scope] = entry
    new_analyses_json = json.dumps(analyses)

    if norm_scope == "all" or not row["initial_analysis"] or "pending" in str(row["initial_analysis"]).lower():
        cursor.execute("""
            UPDATE reports 
            SET initial_analysis = ?, reasoning_trace = ?, analysis_updated_at = ?, analyses_json = ?
            WHERE id = ?
        """, (analysis_text, reasoning_trace, now_str, new_analyses_json, report_id))
    else:
        cursor.execute("""
            UPDATE reports 
            SET analyses_json = ?, analysis_updated_at = ?
            WHERE id = ?
        """, (new_analyses_json, now_str, report_id))

    conn.commit()
    conn.close()
    invalidate_report_cache(report_id)


def delete_report(report_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM chat_messages WHERE report_id = ?", (report_id,))
    cursor.execute("DELETE FROM chat_threads WHERE report_id = ?", (report_id,))
    cursor.execute("DELETE FROM token_ledger WHERE report_id = ?", (report_id,))
    cursor.execute("DELETE FROM reports WHERE id = ?", (report_id,))
    conn.commit()
    conn.close()
    invalidate_report_cache(report_id)

# --- Thread Management ---

def create_thread(report_id, title="New Investigation"):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO chat_threads (report_id, title)
        VALUES (?, ?)
    """, (report_id, title))
    thread_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return thread_id

def get_threads_for_report(report_id, sort_by="updated_at"):
    conn = get_connection()
    cursor = conn.cursor()
    
    order_clause = "updated_at DESC"
    if sort_by == "created_at":
        order_clause = "created_at ASC"
    elif sort_by == "title":
        order_clause = "title ASC"
        
    if report_id is None:
        cursor.execute(f"SELECT * FROM chat_threads WHERE report_id IS NULL ORDER BY {order_clause}")
    else:
        cursor.execute(f"SELECT * FROM chat_threads WHERE report_id = ? ORDER BY {order_clause}", (report_id,))
        
    rows = cursor.fetchall()
    conn.close()
    
    threads = [dict(r) for r in rows]
    # Ensure at least one thread exists
    if not threads:
        if report_id is None:
            default_title = "Comparative Investigation"
        elif isinstance(report_id, int) and report_id == -999999:
            default_title = "Master Retrospective Discussion"
        elif isinstance(report_id, int) and report_id < 0:
            default_title = "Profile Consultation"
        else:
            default_title = "General Diagnostics"
        new_id = create_thread(report_id, default_title)
        threads = [{"id": new_id, "report_id": report_id, "title": default_title, "created_at": datetime.now().isoformat(), "updated_at": datetime.now().isoformat()}]
    return threads

def get_thread_by_id(thread_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM chat_threads WHERE id = ?", (thread_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def rename_thread(thread_id, new_title):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE chat_threads 
        SET title = ?, updated_at = CURRENT_TIMESTAMP 
        WHERE id = ?
    """, (new_title, thread_id))
    conn.commit()
    conn.close()

def delete_thread(thread_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM chat_threads WHERE id = ?", (thread_id,))
    conn.commit()
    conn.close()

def clear_thread_messages(thread_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM chat_messages WHERE thread_id = ?", (thread_id,))
    conn.commit()
    conn.close()

def fork_thread(source_thread_id, from_message_id, new_title="Forked Investigation"):
    """
    Fork an existing thread up to a given message into a new branch thread.
    Copies all messages up to and including from_message_id.
    """
    conn = get_connection()
    cursor = conn.cursor()
    
    # 1. Get original thread details
    cursor.execute("SELECT report_id FROM chat_threads WHERE id = ?", (source_thread_id,))
    th_row = cursor.fetchone()
    report_id = th_row["report_id"] if th_row else None
    
    # 2. Create new thread
    cursor.execute("""
        INSERT INTO chat_threads (report_id, title)
        VALUES (?, ?)
    """, (report_id, new_title))
    new_thread_id = cursor.lastrowid
    
    # 3. Get messages up to the target message
    cursor.execute("""
        SELECT * FROM chat_messages 
        WHERE thread_id = ? AND id <= ?
        ORDER BY id ASC
    """, (source_thread_id, from_message_id))
    messages_to_copy = cursor.fetchall()
    
    # 4. Copy messages into the new thread
    for m in messages_to_copy:
        cursor.execute("""
            INSERT INTO chat_messages (report_id, thread_id, role, content, filter_context)
            VALUES (?, ?, ?, ?, ?)
        """, (m["report_id"], new_thread_id, m["role"], m["content"], m["filter_context"]))
        
    conn.commit()
    conn.close()
    return new_thread_id

def get_message_count_for_thread(thread_id: int) -> int:
    """Return total number of messages in a thread without fetching their full content."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM chat_messages WHERE thread_id = ?", (thread_id,))
    row = cursor.fetchone()
    conn.close()
    return row[0] if row else 0

# --- Chat Messages ---

def save_chat_message(report_id, role, content, thread_id=None, filter_context=""):
    conn = get_connection()
    cursor = conn.cursor()
    
    # Ensure thread_id exists or assign default
    if thread_id is None and report_id is not None:
        threads = get_threads_for_report(report_id)
        thread_id = threads[0]["id"]
    elif thread_id is None and report_id is None:
        threads = get_threads_for_report(None)
        thread_id = threads[0]["id"]
        
    cursor.execute("""
        INSERT INTO chat_messages (report_id, thread_id, role, content, filter_context)
        VALUES (?, ?, ?, ?, ?)
    """, (report_id, thread_id, role, content, filter_context))
    msg_id = cursor.lastrowid
    
    # Touch updated_at on thread
    if thread_id:
        cursor.execute("UPDATE chat_threads SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (thread_id,))
        
    conn.commit()
    conn.close()
    return msg_id

def get_chat_messages(report_id, thread_id=None):
    conn = get_connection()
    cursor = conn.cursor()
    
    if thread_id is not None:
        cursor.execute("""
            SELECT id, report_id, thread_id, role, content, filter_context, is_collapsed, created_at 
            FROM chat_messages 
            WHERE thread_id = ? 
            ORDER BY id ASC
        """, (thread_id,))
    elif report_id is None:
        cursor.execute("""
            SELECT id, report_id, thread_id, role, content, filter_context, is_collapsed, created_at 
            FROM chat_messages 
            WHERE report_id IS NULL 
            ORDER BY id ASC
        """)
    else:
        cursor.execute("""
            SELECT id, report_id, thread_id, role, content, filter_context, is_collapsed, created_at 
            FROM chat_messages 
            WHERE report_id = ? 
            ORDER BY id ASC
        """, (report_id,))
        
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def toggle_message_collapsed(message_id, is_collapsed):
    """Update the persistent collapsed state of a specific chat message."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE chat_messages
        SET is_collapsed = ?
        WHERE id = ?
    """, (1 if is_collapsed else 0, message_id))
    conn.commit()
    conn.close()

def set_thread_messages_collapsed(thread_id, is_collapsed):
    """Update the persistent collapsed state for all messages in a specific thread."""
    conn = get_connection()
    cursor = conn.cursor()
    val = 1 if is_collapsed else 0
    if thread_id is not None:
        cursor.execute("""
            UPDATE chat_messages
            SET is_collapsed = ?
            WHERE thread_id = ?
        """, (val, thread_id))
    else:
        cursor.execute("""
            UPDATE chat_messages
            SET is_collapsed = ?
            WHERE thread_id IS NULL
        """, (val,))
    conn.commit()
    conn.close()

def clear_thread_messages(thread_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM chat_messages WHERE thread_id = ?", (thread_id,))
    cursor.execute("UPDATE chat_threads SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (thread_id,))
    conn.commit()
    conn.close()

def delete_chat_message(message_id):
    """Delete a single chat message by ID."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM chat_messages WHERE id = ?", (message_id,))
    conn.commit()
    conn.close()

# --- Token & Cost Ledger ---

def log_token_usage(report_id, thread_id, provider, model, prompt_tokens,
                    completion_tokens, cached_tokens, total_tokens, cost_usd, action_type):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO token_ledger (
            report_id, thread_id, provider, model, prompt_tokens,
            completion_tokens, cached_tokens, total_tokens, cost_usd, action_type
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        report_id, thread_id, provider, model, prompt_tokens,
        completion_tokens, cached_tokens, total_tokens, cost_usd, action_type
    ))
    conn.commit()
    conn.close()

def get_token_totals():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT 
            COUNT(*) as request_count,
            COALESCE(SUM(prompt_tokens), 0) as total_prompt,
            COALESCE(SUM(completion_tokens), 0) as total_completion,
            COALESCE(SUM(cached_tokens), 0) as total_cached,
            COALESCE(SUM(total_tokens), 0) as total_tokens,
            COALESCE(SUM(cost_usd), 0.0) as total_cost
        FROM token_ledger
    """)
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else {
        "request_count": 0, "total_prompt": 0, "total_completion": 0,
        "total_cached": 0, "total_tokens": 0, "total_cost": 0.0
    }

def get_token_summary_by_report():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT 
            tl.report_id,
            COALESCE(r.custom_name, 'Global / Comparative') as report_name,
            COUNT(*) as request_count,
            SUM(tl.prompt_tokens) as prompt_tokens,
            SUM(tl.completion_tokens) as completion_tokens,
            SUM(tl.cached_tokens) as cached_tokens,
            SUM(tl.total_tokens) as total_tokens,
            SUM(tl.cost_usd) as total_cost
        FROM token_ledger tl
        LEFT JOIN reports r ON tl.report_id = r.id
        GROUP BY tl.report_id, r.custom_name
        ORDER BY COALESCE(NULLIF(r.timestamp_str, ''), r.created_at, MAX(tl.created_at)) DESC, MAX(tl.created_at) DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_token_summary_by_thread():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT 
            tl.thread_id,
            COALESCE(ct.title, 'System / Non-Threaded') as thread_title,
            COALESCE(r.custom_name, 'Global') as report_name,
            COUNT(*) as request_count,
            SUM(tl.total_tokens) as total_tokens,
            SUM(tl.cost_usd) as total_cost
        FROM token_ledger tl
        LEFT JOIN chat_threads ct ON tl.thread_id = ct.id
        LEFT JOIN reports r ON tl.report_id = r.id
        GROUP BY tl.thread_id, ct.title, r.custom_name
        ORDER BY COALESCE(NULLIF(r.timestamp_str, ''), r.created_at, MAX(tl.created_at)) DESC, MAX(tl.created_at) DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_token_summary_over_time():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT 
            DATE(created_at) as date,
            model,
            COUNT(*) as request_count,
            SUM(prompt_tokens) as prompt_tokens,
            SUM(completion_tokens) as completion_tokens,
            SUM(cached_tokens) as cached_tokens,
            SUM(total_tokens) as total_tokens,
            SUM(cost_usd) as total_cost
        FROM token_ledger
        GROUP BY DATE(created_at), model
        ORDER BY date DESC, MAX(created_at) DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

# --- Settings ---

def get_setting(key, default=None):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return row["value"]
    return default

def set_setting(key, value):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO settings (key, value)
        VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
    """, (key, str(value)))
    conn.commit()
    conn.close()

def get_all_settings():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT key, value FROM settings")
    rows = cursor.fetchall()
    conn.close()
    return {r["key"]: r["value"] for r in rows}

# --- Combined Analysis ---

def save_combined_analysis(report_ids_key, analysis_text, reasoning_trace="", scope_key=None):
    key = f"{report_ids_key}_scope_{scope_key}" if scope_key else report_ids_key
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO combined_analyses (report_ids_key, analysis_text, reasoning_trace, updated_at)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(report_ids_key) DO UPDATE SET
            analysis_text = excluded.analysis_text,
            reasoning_trace = excluded.reasoning_trace,
            updated_at = CURRENT_TIMESTAMP
    """, (key, analysis_text, reasoning_trace))
    conn.commit()
    conn.close()

def get_combined_analysis(report_ids_key, scope_key=None):
    key = f"{report_ids_key}_scope_{scope_key}" if scope_key else report_ids_key
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT analysis_text, reasoning_trace, updated_at FROM combined_analyses WHERE report_ids_key = ?", (key,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return {
            "analysis_text": row["analysis_text"],
            "reasoning_trace": row["reasoning_trace"],
            "updated_at": row["updated_at"]
        }
    return None

# --- Master Experiment Synthesis ---

def save_master_synthesis(synthesis_text, reasoning_trace=""):
    set_setting("master_experiment_synthesis", synthesis_text)
    set_setting("master_experiment_synthesis_updated_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    if reasoning_trace:
        set_setting("master_experiment_synthesis_trace", reasoning_trace)

def get_master_synthesis():
    text = get_setting("master_experiment_synthesis", "")
    trace = get_setting("master_experiment_synthesis_trace", "")
    updated_at = get_setting("master_experiment_synthesis_updated_at", "")
    if text and not updated_at:
        updated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        set_setting("master_experiment_synthesis_updated_at", updated_at)
    return {"text": text, "trace": trace, "updated_at": updated_at} if text else None

# --- Device Profiles CRUD ---

def save_device_profile(profile_name, raw_content, parsed_data, profile_id=None):
    """Insert or update a device configuration inventory profile."""
    conn = get_connection()
    cursor = conn.cursor()
    parsed_json = json.dumps(parsed_data, default=str)
    device_model = parsed_data.get("device_model", "Unknown Device")
    os_build = parsed_data.get("os_build", "Unknown OS")
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if profile_id:
        cursor.execute("""
            UPDATE device_profiles
            SET profile_name = ?, device_model = ?, os_build = ?, raw_content = ?, parsed_json = ?, updated_at = ?
            WHERE id = ?
        """, (profile_name, device_model, os_build, raw_content, parsed_json, now_str, profile_id))
        saved_id = profile_id
    else:
        cursor.execute("""
            INSERT INTO device_profiles (profile_name, device_model, os_build, raw_content, parsed_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (profile_name, device_model, os_build, raw_content, parsed_json, now_str, now_str))
        saved_id = cursor.lastrowid
        cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('active_device_profile_id', ?)", (str(saved_id),))

    conn.commit()
    conn.close()
    return saved_id

def get_active_device_profile_id():
    """Get the profile ID explicitly designated or defaulted as active context for AI."""
    active_str = get_setting("active_device_profile_id")
    if active_str:
        try:
            return int(active_str)
        except Exception:
            pass
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM device_profiles ORDER BY updated_at DESC LIMIT 1")
    row = cursor.fetchone()
    conn.close()
    return row["id"] if row else None

def set_active_device_profile(profile_id: int):
    """Set specific device profile as default global context for bugreport analyses."""
    set_setting("active_device_profile_id", str(profile_id))

def get_all_device_profiles():
    """Retrieve all device inventory profiles ordered by update time descending."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM device_profiles ORDER BY updated_at DESC")
    rows = cursor.fetchall()
    conn.close()
    profiles = []
    for r in rows:
        p = dict(r)
        try:
            p["parsed_data"] = json.loads(p.get("parsed_json") or "{}")
        except Exception:
            p["parsed_data"] = {}
        profiles.append(p)
    return profiles

def get_device_profile(profile_id):
    """Retrieve single device profile by ID."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM device_profiles WHERE id = ?", (profile_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    p = dict(row)
    try:
        p["parsed_data"] = json.loads(p.get("parsed_json") or "{}")
    except Exception:
        p["parsed_data"] = {}
    return p

def get_latest_device_profile():
    """Retrieve the designated active or most recently updated device profile."""
    conn = get_connection()
    cursor = conn.cursor()
    active_id_str = get_setting("active_device_profile_id")
    row = None
    if active_id_str:
        try:
            cursor.execute("SELECT * FROM device_profiles WHERE id = ?", (int(active_id_str),))
            row = cursor.fetchone()
        except Exception:
            row = None
    if not row:
        cursor.execute("SELECT * FROM device_profiles ORDER BY updated_at DESC LIMIT 1")
        row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    p = dict(row)
    try:
        p["parsed_data"] = json.loads(p.get("parsed_json") or "{}")
    except Exception:
        p["parsed_data"] = {}
    return p

def update_device_profile_name(profile_id, new_name):
    """Rename a device profile."""
    conn = get_connection()
    cursor = conn.cursor()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("""
        UPDATE device_profiles
        SET profile_name = ?, updated_at = ?
        WHERE id = ?
    """, (new_name.strip(), now_str, profile_id))
    conn.commit()
    conn.close()

def update_device_profile_analysis(profile_id, analysis_text, reasoning_trace=""):
    """Update persisted AI analysis for a device profile."""
    conn = get_connection()
    cursor = conn.cursor()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("""
        UPDATE device_profiles
        SET ai_analysis = ?, ai_analysis_trace = ?, ai_analysis_updated_at = ?, updated_at = ?
        WHERE id = ?
    """, (analysis_text, reasoning_trace, now_str, now_str, profile_id))
    conn.commit()
    conn.close()

def delete_device_profile(profile_id):
    """Delete a device profile by ID and clean up associated threads, messages, and token logs."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM device_profiles WHERE id = ?", (profile_id,))
    # Profile threads are indexed by report_id = -profile_id
    prof_rep_id = -profile_id
    cursor.execute("DELETE FROM chat_messages WHERE report_id = ?", (prof_rep_id,))
    cursor.execute("DELETE FROM chat_threads WHERE report_id = ?", (prof_rep_id,))
    cursor.execute("DELETE FROM token_ledger WHERE report_id = ?", (prof_rep_id,))
    conn.commit()
    conn.close()

# --- WiFi Routers CRUD ---

def save_wifi_router(router_name, brand, model, specs_json, location_tag="Home", is_active=1, notes="", router_id=None):
    """Insert or update a WiFi router environment profile."""
    conn = get_connection()
    cursor = conn.cursor()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(specs_json, dict):
        specs_json = json.dumps(specs_json, indent=2)

    if router_id:
        cursor.execute("""
            UPDATE wifi_routers
            SET router_name = ?, brand = ?, model = ?, location_tag = ?, is_active = ?, specs_json = ?, notes = ?, updated_at = ?
            WHERE id = ?
        """, (router_name, brand, model, location_tag, is_active, specs_json, notes, now_str, router_id))
        saved_id = router_id
    else:
        cursor.execute("""
            INSERT INTO wifi_routers (router_name, brand, model, location_tag, is_active, specs_json, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (router_name, brand, model, location_tag, is_active, specs_json, notes, now_str, now_str))
        saved_id = cursor.lastrowid

    conn.commit()
    conn.close()
    return saved_id

def get_all_wifi_routers():
    """Retrieve all configured WiFi router profiles."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM wifi_routers ORDER BY is_active DESC, updated_at DESC")
    rows = cursor.fetchall()
    conn.close()
    res = []
    for r in rows:
        d = dict(r)
        try:
            d["specs"] = json.loads(d["specs_json"])
        except Exception:
            d["specs"] = {}
        res.append(d)
    return res

def get_active_wifi_routers():
    """Retrieve all currently active WiFi router profiles for AI context injection."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM wifi_routers WHERE is_active = 1 ORDER BY updated_at DESC")
    rows = cursor.fetchall()
    conn.close()
    res = []
    for r in rows:
        d = dict(r)
        try:
            d["specs"] = json.loads(d["specs_json"])
        except Exception:
            d["specs"] = {}
        res.append(d)
    return res

def get_wifi_router(router_id):
    """Retrieve a single WiFi router by ID."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM wifi_routers WHERE id = ?", (router_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    try:
        d["specs"] = json.loads(d["specs_json"])
    except Exception:
        d["specs"] = {}
    return d

def update_wifi_router_active(router_id, is_active):
    """Toggle whether a router profile is active in current AI context."""
    conn = get_connection()
    cursor = conn.cursor()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("""
        UPDATE wifi_routers
        SET is_active = ?, updated_at = ?
        WHERE id = ?
    """, (1 if is_active else 0, now_str, router_id))
    conn.commit()
    conn.close()

def delete_wifi_router(router_id):
    """Delete a WiFi router profile."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM wifi_routers WHERE id = ?", (router_id,))
    conn.commit()
    conn.close()




# --- Helpers ---

def _deserialize_report(report_dict):
    try:
        if report_dict.get("chart_data_json") and report_dict["chart_data_json"] != "{}":
            df_c = pd.read_json(io.StringIO(report_dict["chart_data_json"]), orient='split')
            try:
                import parser
                report_dict["chart_data"] = parser.clean_chart_dataframe(df_c, report_dict.get("summary_text", ""))
            except Exception:
                report_dict["chart_data"] = df_c
        else:
            report_dict["chart_data"] = pd.DataFrame()
    except Exception:
        report_dict["chart_data"] = pd.DataFrame()

    try:
        if report_dict.get("history_data_json") and report_dict["history_data_json"] != "{}":
            df_hist = pd.read_json(io.StringIO(report_dict["history_data_json"]), orient='split')
            if not df_hist.empty and "Time" in df_hist.columns:
                df_hist["Time"] = pd.to_datetime(df_hist["Time"])
            report_dict["history_data"] = df_hist
        else:
            report_dict["history_data"] = pd.DataFrame()
    except Exception:
        report_dict["history_data"] = pd.DataFrame()

    # Parse custom night window if stored
    if report_dict.get("custom_night_start"):
        try:
            report_dict["custom_night_start"] = pd.to_datetime(report_dict["custom_night_start"]).to_pydatetime()
        except Exception:
            report_dict["custom_night_start"] = None
    else:
        report_dict["custom_night_start"] = None

    if report_dict.get("custom_night_end"):
        try:
            report_dict["custom_night_end"] = pd.to_datetime(report_dict["custom_night_end"]).to_pydatetime()
        except Exception:
            report_dict["custom_night_end"] = None
    else:
        report_dict["custom_night_end"] = None

    if not report_dict.get("analysis_updated_at"):
        report_dict["analysis_updated_at"] = report_dict.get("created_at") or report_dict.get("timestamp_str") or ""

    raw_analyses = report_dict.get("analyses_json")
    analyses = {}
    if raw_analyses:
        try:
            analyses = json.loads(raw_analyses)
        except Exception:
            analyses = {}

    if not analyses and report_dict.get("initial_analysis"):
        analyses["all"] = {
            "text": report_dict.get("initial_analysis") or "",
            "trace": report_dict.get("reasoning_trace") or "",
            "updated_at": report_dict.get("analysis_updated_at") or ""
        }
    report_dict["analyses"] = analyses

    for src_col, dst_key, default_val in [
        ("config_snapshot_json", "config_snapshot", {}),
        ("structured_telemetry_json", "structured_telemetry", {}),
        ("timeline_events_json", "timeline_events", []),
    ]:
        raw_v = report_dict.get(src_col)
        if raw_v:
            try:
                report_dict[dst_key] = json.loads(raw_v)
            except Exception:
                report_dict[dst_key] = default_val
        else:
            report_dict[dst_key] = default_val

    return report_dict


# --- Agent Sessions & Two-Tier Agent Brain CRUD ---

def create_agent_session(
    report_id,
    scope="night",
    custom_start=None,
    custom_end=None,
    provider_used="",
    model_used="",
    tool_policies=None,
    compactor_provider_used="",
    compactor_model_used="",
):
    conn = get_connection()
    cursor = conn.cursor()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("""
        INSERT INTO agent_sessions (
            report_id, scope, custom_start, custom_end, status,
            provider_used, model_used, tool_policies_json,
            compactor_provider_used, compactor_model_used,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, 'investigating', ?, ?, ?, ?, ?, ?, ?)
    """, (
        report_id, scope, custom_start, custom_end,
        provider_used or "", model_used or "",
        json.dumps(tool_policies or {}),
        compactor_provider_used or "", compactor_model_used or "",
        now_str, now_str
    ))
    sid = cursor.lastrowid
    conn.commit()
    conn.close()
    return get_agent_session(sid)


def _deserialize_agent_session(row_dict):
    for jcol, key, default_val in [
        ("tool_policies_json", "tool_policies", {}),
        ("trace_json", "trace", []),
        ("qa_history_json", "qa_history", []),
        ("pending_questions_json", "pending_questions", []),
        ("pending_tool_approval_json", "pending_tool_approval", {}),
        ("context_stats_json", "context_stats", {}),
        ("memory_updates_json", "memory_updates", []),
        ("messages_json", "messages", []),
        ("hypotheses_json", "hypotheses", []),
        ("last_error_json", "last_error", {}),
    ]:
        raw = row_dict.get(jcol)
        try:
            row_dict[key] = json.loads(raw) if raw else default_val
        except Exception:
            row_dict[key] = default_val
    return row_dict


def get_agent_session(session_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM agent_sessions WHERE id = ?", (session_id,))
    row = cursor.fetchone()
    conn.close()
    return _deserialize_agent_session(dict(row)) if row else None


def get_agent_sessions_for_report(report_id, scope=None):
    conn = get_connection()
    cursor = conn.cursor()
    if scope:
        cursor.execute(
            "SELECT * FROM agent_sessions WHERE report_id = ? AND scope = ? ORDER BY updated_at DESC, id DESC",
            (report_id, (scope or "all").lower().strip()),
        )
    else:
        cursor.execute(
            "SELECT * FROM agent_sessions WHERE report_id = ? ORDER BY updated_at DESC, id DESC",
            (report_id,),
        )
    rows = cursor.fetchall()
    conn.close()
    return [_deserialize_agent_session(dict(r)) for r in rows]


def update_agent_session(session_id, **fields):
    conn = get_connection()
    cursor = conn.cursor()
    json_map = {
        "tool_policies": "tool_policies_json",
        "trace": "trace_json",
        "qa_history": "qa_history_json",
        "pending_questions": "pending_questions_json",
        "pending_tool_approval": "pending_tool_approval_json",
        "context_stats": "context_stats_json",
        "memory_updates": "memory_updates_json",
        "messages": "messages_json",
        "hypotheses": "hypotheses_json",
        "last_error": "last_error_json",
    }
    sets = []
    vals = []
    for k, v in fields.items():
        if k in json_map:
            sets.append(f"{json_map[k]} = ?")
            vals.append(json.dumps(v, default=str))
        elif k in (
            "status", "provider_used", "model_used",
            "compactor_provider_used", "compactor_model_used",
            "working_digest", "findings_summary", "final_report_md",
            "scope", "custom_start", "custom_end",
        ):
            sets.append(f"{k} = ?")
            vals.append(v)
    if sets:
        sets.append("updated_at = ?")
        vals.append(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        vals.append(session_id)
        cursor.execute(f"UPDATE agent_sessions SET {', '.join(sets)} WHERE id = ?", vals)
        conn.commit()
    conn.close()
    return get_agent_session(session_id)


def delete_agent_session(session_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM agent_sessions WHERE id = ?", (session_id,))
    conn.commit()
    conn.close()


def list_agent_memory(device_key=None, category=None, status="active"):
    conn = get_connection()
    cursor = conn.cursor()
    clauses = []
    params = []
    if device_key:
        clauses.append("device_key = ?")
        params.append(device_key)
    if category:
        clauses.append("category = ?")
        params.append(category)
    if status and status != "all":
        clauses.append("status = ?")
        params.append(status)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    cursor.execute(f"SELECT * FROM agent_memory {where} ORDER BY pinned DESC, occurrence_count DESC, updated_at DESC", params)
    rows = cursor.fetchall()
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["evidence"] = json.loads(d.get("evidence_json") or "{}")
        except Exception:
            d["evidence"] = {}
        out.append(d)
    return out


def get_agent_memory_by_id(memory_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM agent_memory WHERE id = ?", (memory_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    try:
        d["evidence"] = json.loads(d.get("evidence_json") or "{}")
    except Exception:
        d["evidence"] = {}
    return d


def upsert_agent_memory_row(
    device_key,
    category,
    entity_key,
    summary,
    evidence=None,
    status="active",
    confidence=0.85,
    pinned=None,
    report_id=None,
    protect_pinned_summary=False,
):
    conn = get_connection()
    cursor = conn.cursor()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        "SELECT * FROM agent_memory WHERE device_key = ? AND category = ? AND entity_key = ?",
        (device_key, category, entity_key),
    )
    existing = cursor.fetchone()
    if existing:
        ex = dict(existing)
        try:
            old_ev = json.loads(ex.get("evidence_json") or "{}")
        except Exception:
            old_ev = {}
        merged_ev = dict(old_ev)
        if evidence and isinstance(evidence, dict):
            for k, v in evidence.items():
                if k == "report_ids":
                    continue
                merged_ev[k] = v
        rep_ids = list(old_ev.get("report_ids") or [])
        if report_id and report_id not in rep_ids:
            rep_ids.append(report_id)
        if evidence and isinstance(evidence, dict) and evidence.get("report_ids"):
            for rid in evidence["report_ids"]:
                if rid not in rep_ids:
                    rep_ids.append(rid)
        if rep_ids:
            merged_ev["report_ids"] = rep_ids[-5:]

        new_count = int(ex.get("occurrence_count", 1)) + 1
        new_pinned = int(ex.get("pinned", 0)) if pinned is None else (1 if pinned else 0)
        new_last_rep = report_id if report_id is not None else ex.get("last_seen_report_id")
        final_summary = ex["summary"] if (protect_pinned_summary and int(ex.get("pinned", 0)) == 1 and ex.get("summary")) else summary
        cursor.execute("""
            UPDATE agent_memory
            SET summary = ?, evidence_json = ?, status = ?, confidence = ?,
                occurrence_count = ?, pinned = ?, last_seen_report_id = ?, updated_at = ?
            WHERE id = ?
        """, (
            final_summary, json.dumps(merged_ev, default=str), status, confidence,
            new_count, new_pinned, new_last_rep, now_str, ex["id"]
        ))
        mem_id = ex["id"]
    else:
        ev = dict(evidence or {})
        if report_id:
            rep_ids = list(ev.get("report_ids") or [])
            if report_id not in rep_ids:
                rep_ids.append(report_id)
            ev["report_ids"] = rep_ids[-5:]
        cursor.execute("""
            INSERT INTO agent_memory (
                device_key, category, entity_key, summary, evidence_json, status,
                confidence, occurrence_count, pinned, first_seen_report_id, last_seen_report_id,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
        """, (
            device_key, category, entity_key, summary, json.dumps(ev, default=str),
            status, confidence, 1 if pinned else 0, report_id, report_id, now_str, now_str
        ))
        mem_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return get_agent_memory_by_id(mem_id)


def update_agent_memory_row(memory_id, summary=None, status=None, pinned=None):
    conn = get_connection()
    cursor = conn.cursor()
    sets = []
    vals = []
    if summary is not None:
        sets.append("summary = ?")
        vals.append(summary)
    if status is not None:
        sets.append("status = ?")
        vals.append(status)
    if pinned is not None:
        sets.append("pinned = ?")
        vals.append(1 if pinned else 0)
    if sets:
        sets.append("updated_at = ?")
        vals.append(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        vals.append(memory_id)
        cursor.execute(f"UPDATE agent_memory SET {', '.join(sets)} WHERE id = ?", vals)
        conn.commit()
    conn.close()
    return get_agent_memory_by_id(memory_id)


def delete_agent_memory_row(memory_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM agent_memory WHERE id = ?", (memory_id,))
    conn.commit()
    conn.close()


def save_device_brain_card(device_key, card_markdown, token_estimate, active_memory_count):
    conn = get_connection()
    cursor = conn.cursor()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("""
        INSERT INTO device_brain_cards (device_key, card_markdown, token_estimate, active_memory_count, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(device_key) DO UPDATE SET
            card_markdown = excluded.card_markdown,
            token_estimate = excluded.token_estimate,
            active_memory_count = excluded.active_memory_count,
            updated_at = excluded.updated_at
    """, (device_key, card_markdown, int(token_estimate), int(active_memory_count), now_str))
    conn.commit()
    conn.close()


def get_device_brain_card(device_key=None):
    conn = get_connection()
    cursor = conn.cursor()
    if device_key:
        cursor.execute("SELECT * FROM device_brain_cards WHERE device_key = ?", (device_key,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None
    cursor.execute("SELECT * FROM device_brain_cards ORDER BY updated_at DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


# --- Versioned Report Artifacts ---

def _extract_artifact_title_and_snippet(content_md: str, scope: str, version: int) -> tuple[str, str]:
    title = ""
    body_lines = []
    for raw_line in (content_md or "").splitlines():
        line = raw_line.strip()
        if not title and line.startswith("#"):
            title = line.lstrip("#").strip(" *`")[:120]
            continue
        if line and not line.startswith("#") and not line.startswith("```"):
            cleaned = line.lstrip("-*>0123456789. ").replace("**", "").replace("`", "").strip()
            if cleaned:
                body_lines.append(cleaned)
    if not title:
        title = f"Battery Diagnostic Report ({scope}) v{version}"
    snippet = " ".join(body_lines)[:240].strip()
    return title, snippet


def _deserialize_report_artifact(row_dict: dict) -> dict:
    try:
        row_dict["metadata"] = json.loads(row_dict.get("metadata_json") or "{}")
    except Exception:
        row_dict["metadata"] = {}
    return row_dict


def build_descriptive_artifact_title(
    scope: str,
    kpis: Optional[dict] = None,
    content_md: str = "",
    mode: str = "interactive",
    custom_headline: Optional[str] = None,
) -> str:
    """Build a concise, informative artifact title: '<Scope> (<Rate>/hr, -<Drop>%) · <Focus>'."""
    scope_map = {
        "all": "Full Timeline",
        "night": "Night Drain",
        "screen_off": "Screen Off",
        "custom": "Custom Window",
    }
    norm_scope = (scope or "all").lower().strip()
    scope_label = scope_map.get(norm_scope, norm_scope.title())

    kpi_part = ""
    if isinstance(kpis, dict) and kpis.get("rate_per_hr") is not None:
        rate = float(kpis.get("rate_per_hr") or 0)
        drop = kpis.get("drop_pct")
        if drop is not None:
            kpi_part = f" ({rate:.2f}%/hr, -{drop}%)"
        else:
            kpi_part = f" ({rate:.2f}%/hr)"

    headline = (custom_headline or "").strip()
    if not headline:
        generic_prefixes = (
            "executive summary",
            "drain profile",
            "batteryoracle diagnostic report",
            "batteryoracle telemetry",
            "1. executive summary",
        )
        for raw_line in (content_md or "").splitlines():
            line = raw_line.strip()
            if not line.startswith("#"):
                continue
            cand = line.lstrip("#").strip(" *`0123456789.:-")
            # Strip leading emoji/non-alphanumeric symbols
            while cand and not cand[0].isalnum():
                cand = cand[1:].strip()
            low = cand.lower()
            if cand and not any(low.startswith(g) for g in generic_prefixes):
                headline = cand[:56]
                break

    if not headline:
        headline = "One-Shot Baseline" if mode == "one_shot" else "Agent Investigation"

    return f"{scope_label}{kpi_part} · {headline}"[:120]


def ensure_legacy_artifacts_seeded(report_id: int) -> None:
    """Seed v1 report_artifacts from existing analyses_json / initial_analysis if not yet seeded."""
    with _ARTIFACT_LOCK:
        _ensure_legacy_artifacts_seeded_locked(report_id)


def _ensure_legacy_artifacts_seeded_locked(report_id: int) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT analyses_json, initial_analysis, reasoning_trace, analysis_updated_at FROM reports WHERE id = ?",
        (report_id,),
    )
    rep = cursor.fetchone()
    if not rep:
        conn.close()
        return

    analyses = {}
    if rep["analyses_json"]:
        try:
            parsed = json.loads(rep["analyses_json"])
            if isinstance(parsed, dict):
                analyses = parsed
        except Exception:
            analyses = {}

    if not analyses and rep["initial_analysis"] and "pending" not in str(rep["initial_analysis"]).lower():
        analyses["all"] = {
            "text": rep["initial_analysis"],
            "trace": rep["reasoning_trace"] or "",
            "updated_at": rep["analysis_updated_at"] or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "mode": "one_shot",
        }

    changed_analyses = False
    for raw_scope, entry in list(analyses.items()):
        if not isinstance(entry, dict):
            continue
        text = (entry.get("text") or "").strip()
        if not text or "pending" in text.lower():
            continue
        norm_scope = (raw_scope or "all").lower().strip()
        cursor.execute(
            "SELECT id, version FROM report_artifacts WHERE report_id = ? AND scope = ? ORDER BY version DESC LIMIT 1",
            (report_id, norm_scope),
        )
        existing = cursor.fetchone()
        if existing:
            if not entry.get("artifact_id"):
                entry["artifact_id"] = existing["id"]
                entry["version"] = existing["version"]
                changed_analyses = True
            continue

        mode = entry.get("mode") or "one_shot"
        session_id = entry.get("session_id")
        created_at = entry.get("updated_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        title, snippet = _extract_artifact_title_and_snippet(text, norm_scope, 1)
        meta = {"seeded_from_legacy": True}
        if entry.get("qa_rounds") is not None:
            meta["qa_rounds"] = entry.get("qa_rounds")
        cursor.execute(
            """
            INSERT INTO report_artifacts (
                report_id, scope, version, title, mode, session_id,
                content_md, summary_snippet, metadata_json, created_at
            ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                report_id,
                norm_scope,
                title,
                mode,
                session_id,
                text,
                snippet,
                json.dumps(meta, default=str),
                created_at,
            ),
        )
        entry["artifact_id"] = cursor.lastrowid
        entry["version"] = 1
        changed_analyses = True

    if changed_analyses:
        cursor.execute(
            "UPDATE reports SET analyses_json = ? WHERE id = ?",
            (json.dumps(analyses), report_id),
        )
        invalidate_report_cache(report_id)

    conn.commit()
    conn.close()


def create_report_artifact(
    report_id: int,
    scope: str,
    content_md: str,
    mode: str = "interactive",
    session_id: Optional[int] = None,
    title: Optional[str] = None,
    metadata: Optional[dict] = None,
) -> dict:
    norm_scope = (scope or "all").lower().strip()
    with _ARTIFACT_LOCK:
        _ensure_legacy_artifacts_seeded_locked(report_id)

        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COALESCE(MAX(version), 0) AS max_ver FROM report_artifacts WHERE report_id = ? AND scope = ?",
            (report_id, norm_scope),
        )
        row = cursor.fetchone()
        next_ver = int(row["max_ver"] if row else 0) + 1

        extracted_title, snippet = _extract_artifact_title_and_snippet(content_md, norm_scope, next_ver)
        final_title = (title or extracted_title)[:120]
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute(
            """
            INSERT INTO report_artifacts (
                report_id, scope, version, title, mode, session_id,
                content_md, summary_snippet, metadata_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                report_id,
                norm_scope,
                next_ver,
                final_title,
                mode or "interactive",
                session_id,
                content_md or "",
                snippet,
                json.dumps(metadata or {}, default=str),
                now_str,
            ),
        )
        aid = cursor.lastrowid
        conn.commit()
        conn.close()
    return get_report_artifact(aid)


def list_report_artifacts(report_id: int, scope: Optional[str] = None) -> list:
    ensure_legacy_artifacts_seeded(report_id)
    conn = get_connection()
    cursor = conn.cursor()
    if scope:
        norm_scope = (scope or "all").lower().strip()
        cursor.execute(
            "SELECT * FROM report_artifacts WHERE report_id = ? AND scope = ? ORDER BY version DESC, id DESC",
            (report_id, norm_scope),
        )
    else:
        cursor.execute(
            "SELECT * FROM report_artifacts WHERE report_id = ? ORDER BY scope ASC, version DESC, id DESC",
            (report_id,),
        )
    rows = cursor.fetchall()
    conn.close()
    return [_deserialize_report_artifact(dict(r)) for r in rows]


def get_report_artifact(artifact_id: int) -> Optional[dict]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM report_artifacts WHERE id = ?", (artifact_id,))
    row = cursor.fetchone()
    conn.close()
    return _deserialize_report_artifact(dict(row)) if row else None


def get_latest_report_artifact(report_id: int, scope: str) -> Optional[dict]:
    ensure_legacy_artifacts_seeded(report_id)
    norm_scope = (scope or "all").lower().strip()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM report_artifacts WHERE report_id = ? AND scope = ? ORDER BY version DESC, id DESC LIMIT 1",
        (report_id, norm_scope),
    )
    row = cursor.fetchone()
    conn.close()
    return _deserialize_report_artifact(dict(row)) if row else None


def delete_report_artifact(artifact_id: int) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM report_artifacts WHERE id = ?", (artifact_id,))
    target = cursor.fetchone()
    if not target:
        conn.close()
        return False

    rep_id = target["report_id"]
    norm_scope = target["scope"]
    cursor.execute("DELETE FROM report_artifacts WHERE id = ?", (artifact_id,))

    # Find new latest remaining artifact for (rep_id, norm_scope)
    cursor.execute(
        "SELECT * FROM report_artifacts WHERE report_id = ? AND scope = ? ORDER BY version DESC, id DESC LIMIT 1",
        (rep_id, norm_scope),
    )
    new_latest = cursor.fetchone()

    cursor.execute("SELECT analyses_json FROM reports WHERE id = ?", (rep_id,))
    rep_row = cursor.fetchone()
    if rep_row:
        try:
            analyses = json.loads(rep_row["analyses_json"] or "{}")
        except Exception:
            analyses = {}
        if new_latest:
            analyses[norm_scope] = {
                "text": new_latest["content_md"],
                "trace": f"Artifact v{new_latest['version']} ({new_latest['mode']})",
                "updated_at": new_latest["created_at"],
                "mode": new_latest["mode"],
                "artifact_id": new_latest["id"],
                "version": new_latest["version"],
            }
            if new_latest["session_id"]:
                analyses[norm_scope]["session_id"] = new_latest["session_id"]
        else:
            analyses.pop(norm_scope, None)

        if norm_scope == "all":
            new_init = new_latest["content_md"] if new_latest else ""
            cursor.execute(
                "UPDATE reports SET analyses_json = ?, initial_analysis = ? WHERE id = ?",
                (json.dumps(analyses), new_init, rep_id),
            )
        else:
            cursor.execute(
                "UPDATE reports SET analyses_json = ? WHERE id = ?",
                (json.dumps(analyses), rep_id),
            )
        invalidate_report_cache(rep_id)

    conn.commit()
    conn.close()
    return True
