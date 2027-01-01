import os
import json
import asyncio
from contextlib import asynccontextmanager
from typing import List, Optional, Dict, Any
from datetime import datetime

from fastapi import Depends, FastAPI, UploadFile, File, Form, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import PlainTextResponse, FileResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import auth
import db
import parser
import llm_manager
import telemetry_service
import schemas
import backfill_reports
import agent_brain
import agent_tools
import agent_service
import bugreport_archive
import adb_service


APP_VERSION = "2.0.70"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Non-destructive database initialization
    db.init_db()
    adb_service.start_background_auto_reconnect()
    yield


app = FastAPI(
    title="BatteryOracle API",
    version=APP_VERSION,
    description="High-performance Android bugreport telemetry diagnostics and AI consultation backend",
    lifespan=lifespan
)

# CORS configuration
_cors_origins = ["*"]
if auth.is_cf_access_enabled():
    _public_hosts = auth.get_public_hosts()
    if _public_hosts:
        _cors_origins = [f"https://{h}" for h in _public_hosts]

_SSE_PATH_SUFFIXES = (
    "/upload-stream",
    "/agent/start",
    "/answer",
    "/approve-tool",
    "/message",
    "/retry",
)


class _SafeGZipMiddleware:
    """Apply GZip compression to JSON/static responses while bypassing SSE streams."""

    def __init__(self, app, minimum_size: int = 1000):
        self.app = app
        self.gzip_app = GZipMiddleware(app, minimum_size=minimum_size)

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            path = scope.get("path") or ""
            if path.endswith(_SSE_PATH_SUFFIXES):
                await self.app(scope, receive, send)
                return
        await self.gzip_app(scope, receive, send)


app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(_SafeGZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def cloudflare_access_middleware(request: Request, call_next):
    if request.method == "OPTIONS" or request.url.path == "/api/v1/health":
        return await call_next(request)
    try:
        request.state.auth = auth.authenticate_request(request)
    except HTTPException as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    return await call_next(request)


# --- System Health & Auth ---

@app.get("/api/v1/health")
def get_health():
    return {"status": "ok", "version": APP_VERSION}


@app.get("/api/v1/auth/me", response_model=schemas.AuthMeResponse)
def get_auth_me(request: Request):
    ctx = auth.get_auth_context(request)
    return schemas.AuthMeResponse(
        enabled=ctx.enabled,
        authenticated=ctx.authenticated,
        email=ctx.email,
        role=ctx.role,
        auth_source=ctx.auth_source,
        logout_url=ctx.logout_url,
    )


# --- Helper Serializers ---

def _to_iso(val: Optional[Any]) -> Optional[str]:
    if val is None:
        return None
    if hasattr(val, "isoformat"):
        return val.isoformat()
    return str(val)


def _parse_json(val: Any) -> Dict[str, Any]:
    if isinstance(val, dict):
        return val
    if isinstance(val, str) and val.strip():
        try:
            return json.loads(val)
        except Exception:
            return {}
    return {}


def _format_wifi_router(r: dict) -> schemas.WifiRouterResponse:
    return schemas.WifiRouterResponse(
        id=r["id"],
        router_name=r["router_name"],
        brand=r["brand"],
        model=r["model"],
        specs_json=_parse_json(r.get("specs_json", {})),
        location_tag=r.get("location_tag", "Home"),
        is_active=r.get("is_active", 1),
        notes=r.get("notes", ""),
        created_at=_to_iso(r.get("created_at"))
    )


def _format_report_detail(rep: dict) -> schemas.ReportDetail:
    raw_analyses = rep.get("analyses") or {}
    formatted_analyses = {}
    summary_text = rep.get("summary_text", "")
    uid_map = parser.extract_uid_mapping_from_text(summary_text)
    for scope_key, data in raw_analyses.items():
        if isinstance(data, dict):
            formatted_analyses[scope_key] = schemas.ScopeAnalysisDetail(
                text=parser.sanitize_ai_output(data.get("text", ""), uid_map),
                trace=data.get("trace", ""),
                updated_at=_to_iso(data.get("updated_at")),
                mode=data.get("mode", "one_shot"),
                session_id=data.get("session_id"),
                qa_rounds=data.get("qa_rounds"),
                artifact_id=data.get("artifact_id"),
                version=data.get("version"),
            )
    dev_key = rep.get("device_key") or agent_brain.normalize_device_key(rep.get("device_info", ""))
    has_arch = bool(bugreport_archive.resolve_report_archive_path(rep))
    return schemas.ReportDetail(
        id=rep["id"],
        file_hash=rep["file_hash"],
        filename=rep["filename"],
        custom_name=rep["custom_name"],
        description=rep.get("description", ""),
        timestamp_str=rep.get("timestamp_str", ""),
        device_info=rep.get("device_info", ""),
        device_key=dev_key,
        has_archive=has_arch,
        summary_text=summary_text,
        initial_analysis=parser.sanitize_ai_output(rep.get("initial_analysis", ""), uid_map),
        reasoning_trace=rep.get("reasoning_trace", ""),
        custom_night_start=_to_iso(rep.get("custom_night_start")),
        custom_night_end=_to_iso(rep.get("custom_night_end")),
        analysis_updated_at=_to_iso(rep.get("analysis_updated_at")),
        created_at=_to_iso(rep.get("created_at")),
        analyses=formatted_analyses
    )


# --- Reports Management ---

@app.get("/api/v1/reports", response_model=List[schemas.ReportSummary])
def list_reports(device_key: Optional[str] = None):
    summaries = db.get_all_reports_summary(device_key=device_key)
    results = []
    for s in summaries:
        results.append(schemas.ReportSummary(
            id=s["id"],
            filename=s["filename"],
            custom_name=s["custom_name"],
            description=s.get("description", ""),
            timestamp_str=s.get("timestamp_str", ""),
            device_info=s.get("device_info", ""),
            device_key=s.get("device_key") or agent_brain.normalize_device_key(s.get("device_info", "")),
            has_archive=bool(s.get("has_archive") or bugreport_archive.resolve_report_archive_path(s)),
            rate_per_hr=s.get("rate_per_hr"),
            status=s.get("status"),
            created_at=s.get("created_at")
        ))
    return results


@app.post("/api/v1/reports/upload", response_model=schemas.ReportDetail)
async def upload_report(
    file: UploadFile = File(...),
    auto_diagnose: bool = Form(False),
    timezone: Optional[str] = Form(None),
    custom_name: Optional[str] = Form(None)
):
    effective_tz = timezone or db.get_setting("device_timezone", "Europe/Warsaw")
    try:
        content = await file.read()
        processed = telemetry_service.process_bugreport_upload(
            filename=file.filename or "unknown_bugreport.zip",
            file_bytes=content,
            timezone=effective_tz,
            auto_diagnose=auto_diagnose
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to process upload: {e}")

    existing = db.get_report_by_hash(processed["file_hash"])
    if existing:
        if not existing.get("archive_path"):
            try:
                dk_ex = existing.get("device_key") or agent_brain.normalize_device_key(existing.get("device_info", ""))
                arch_path = bugreport_archive.save_archive(existing["file_hash"], existing["filename"], content, dk_ex)
                db.update_report_archive_path(existing["id"], arch_path)
                bugreport_archive.prune_device_archives(dk_ex)
                existing = db.get_report_by_id(existing["id"]) or existing
            except Exception:
                pass
        return _format_report_detail(existing)

    resolved_name = custom_name.strip() if custom_name and custom_name.strip() else processed["custom_name"]
    dev_key = agent_brain.normalize_device_key(processed["device_info"])
    report_id = db.save_report(
        file_hash=processed["file_hash"],
        filename=processed["filename"],
        custom_name=resolved_name,
        description=processed["description"],
        timestamp_str=processed["timestamp_str"],
        device_info=processed["device_info"],
        summary_text=processed["summary_text"],
        chart_df=processed["chart_df"],
        history_df=processed["history_df"],
        initial_analysis=processed["initial_analysis"],
        reasoning_trace=processed["reasoning_trace"],
        config_snapshot=processed.get("config_snapshot"),
        structured_telemetry=processed.get("structured_telemetry"),
        timeline_events=processed.get("timeline_events"),
        device_key=dev_key,
    )
    try:
        arch_path = bugreport_archive.save_archive(processed["file_hash"], processed["filename"], content, dev_key)
        db.update_report_archive_path(report_id, arch_path)
        bugreport_archive.prune_device_archives(dev_key)
    except Exception:
        pass

    created = db.get_report_by_id(report_id)
    if not created:
        raise HTTPException(status_code=500, detail="Failed to retrieve persisted report.")
    return _format_report_detail(created)


@app.post("/api/v1/reports/upload-stream")
async def upload_report_stream(
    file: UploadFile = File(...),
    auto_diagnose: bool = Form(False),
    timezone: Optional[str] = Form(None),
    custom_name: Optional[str] = Form(None)
):
    effective_tz = timezone or db.get_setting("device_timezone", "Europe/Warsaw")
    filename = file.filename or "unknown_bugreport.zip"
    try:
        content = await file.read()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to read file: {e}")

    async def event_generator():
        queue: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def progress_callback(phase: str, progress: int, message: str):
            loop.call_soon_threadsafe(
                queue.put_nowait,
                {"type": "progress", "phase": phase, "progress": progress, "message": message}
            )

        def run_processing():
            try:
                progress_callback("unpacking", 10, "Preparing and unpacking bugreport...")
                processed = telemetry_service.process_bugreport_upload(
                    filename=filename,
                    file_bytes=content,
                    timezone=effective_tz,
                    auto_diagnose=auto_diagnose,
                    progress_callback=progress_callback
                )
                progress_callback("saving", 95, "Saving report to database...")
                existing = db.get_report_by_hash(processed["file_hash"])
                if existing:
                    if not existing.get("archive_path"):
                        try:
                            dk_ex = existing.get("device_key") or agent_brain.normalize_device_key(existing.get("device_info", ""))
                            arch_path = bugreport_archive.save_archive(existing["file_hash"], existing["filename"], content, dk_ex)
                            db.update_report_archive_path(existing["id"], arch_path)
                            bugreport_archive.prune_device_archives(dk_ex)
                            existing = db.get_report_by_id(existing["id"]) or existing
                        except Exception:
                            pass
                    rep_detail = _format_report_detail(existing)
                else:
                    resolved_name = custom_name.strip() if custom_name and custom_name.strip() else processed["custom_name"]
                    dev_key = agent_brain.normalize_device_key(processed["device_info"])
                    report_id = db.save_report(
                        file_hash=processed["file_hash"],
                        filename=processed["filename"],
                        custom_name=resolved_name,
                        description=processed["description"],
                        timestamp_str=processed["timestamp_str"],
                        device_info=processed["device_info"],
                        summary_text=processed["summary_text"],
                        chart_df=processed["chart_df"],
                        history_df=processed["history_df"],
                        initial_analysis=processed["initial_analysis"],
                        reasoning_trace=processed["reasoning_trace"],
                        config_snapshot=processed.get("config_snapshot"),
                        structured_telemetry=processed.get("structured_telemetry"),
                        timeline_events=processed.get("timeline_events"),
                        device_key=dev_key,
                    )
                    try:
                        arch_path = bugreport_archive.save_archive(processed["file_hash"], processed["filename"], content, dev_key)
                        db.update_report_archive_path(report_id, arch_path)
                        bugreport_archive.prune_device_archives(dev_key)
                    except Exception:
                        pass
                    created = db.get_report_by_id(report_id)
                    if not created:
                        raise ValueError("Failed to retrieve persisted report.")
                    rep_detail = _format_report_detail(created)

                detail_dict = rep_detail.model_dump() if hasattr(rep_detail, "model_dump") else rep_detail.dict()
                loop.call_soon_threadsafe(
                    queue.put_nowait,
                    {
                        "type": "done",
                        "phase": "completed",
                        "progress": 100,
                        "message": "Import complete!",
                        "report": detail_dict
                    }
                )
            except Exception as e:
                loop.call_soon_threadsafe(
                    queue.put_nowait,
                    {"type": "error", "phase": "error", "message": str(e)}
                )

        worker_task = asyncio.to_thread(run_processing)
        fut = asyncio.create_task(worker_task)

        try:
            while True:
                item = await queue.get()
                yield f"data: {json.dumps(item)}\n\n"
                if item.get("type") in ("done", "error"):
                    break
            await fut
        except asyncio.CancelledError:
            pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )


@app.get("/api/v1/reports/{report_id}", response_model=schemas.ReportDetail)
def get_report(report_id: int):
    db.ensure_legacy_artifacts_seeded(report_id)
    rep = db.get_report_by_id(report_id)
    if not rep:
        raise HTTPException(status_code=404, detail="Report not found.")
    return _format_report_detail(rep)


@app.put("/api/v1/reports/{report_id}", response_model=schemas.ReportDetail)
def update_report(report_id: int, req: schemas.ReportUpdateRequest):
    rep = db.get_report_by_id(report_id)
    if not rep:
        raise HTTPException(status_code=404, detail="Report not found.")

    if req.custom_name is not None or req.description is not None:
        new_name = req.custom_name if req.custom_name is not None else rep["custom_name"]
        new_desc = req.description if req.description is not None else rep.get("description", "")
        db.update_report_metadata(report_id, new_name, new_desc)

    if req.reset_night_window or (req.custom_night_start == "" and req.custom_night_end == ""):
        db.update_report_night_window(report_id, None, None)
    elif req.custom_night_start is not None and req.custom_night_end is not None:
        try:
            s_dt = datetime.fromisoformat(req.custom_night_start)
            e_dt = datetime.fromisoformat(req.custom_night_end)
            db.update_report_night_window(report_id, s_dt, e_dt)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid timestamp format: {e}")

    updated = db.get_report_by_id(report_id)
    return _format_report_detail(updated)


@app.delete("/api/v1/reports/{report_id}")
def delete_report(report_id: int):
    rep = db.get_report_by_id(report_id)
    if not rep:
        raise HTTPException(status_code=404, detail="Report not found.")
    arch_path = rep.get("archive_path")
    db.delete_report(report_id)
    bugreport_archive.delete_archive_if_unreferenced(arch_path)
    return {"deleted": True, "id": report_id}


@app.get("/api/v1/reports/{report_id}/export-md")
def export_report_markdown(report_id: int, scope: str = "night"):
    rep = db.get_report_by_id(report_id)
    if not rep:
        raise HTTPException(status_code=404, detail="Report not found.")

    payload = telemetry_service.build_telemetry_payload(rep, scope=scope)
    analyses = rep.get("analyses") or {}
    scope_detail = analyses.get(scope) or {}
    diagnosis_text = scope_detail.get("text") or (rep.get("initial_analysis") if scope == "all" else (rep.get("initial_analysis") or ""))
    gen_timestamp = scope_detail.get("updated_at") or rep.get("analysis_updated_at")

    md = telemetry_service.build_single_report_markdown(
        report=rep,
        filter_mode=scope,
        kpis=payload["kpis"],
        diagnosis_text=diagnosis_text,
        gen_timestamp=gen_timestamp
    )

    clean_filename = f"{rep['custom_name']}_{scope}_diagnostic.md".replace(" ", "_")
    return PlainTextResponse(
        content=md,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{clean_filename}"'}
    )


# --- Telemetry Slicing & Metrics ---

@app.get("/api/v1/reports/{report_id}/telemetry", response_model=schemas.TelemetryResponse)
def get_report_telemetry(
    report_id: int,
    scope: str = "night",
    start: Optional[str] = None,
    end: Optional[str] = None
):
    rep = db.get_report_by_id(report_id)
    if not rep:
        raise HTTPException(status_code=404, detail="Report not found.")

    payload = telemetry_service.build_telemetry_payload(
        report=rep,
        scope=scope,
        custom_start=start,
        custom_end=end
    )
    return schemas.TelemetryResponse(
        scope=payload["scope"],
        kpis=schemas.KpiMetrics(**payload["kpis"]),
        timeline=[schemas.TimelinePoint(**p) for p in payload["timeline"]],
        components=[schemas.PowerComponent(**c) for c in payload["components"]],
        night_bounds=payload.get("night_bounds"),
        session_bounds=payload.get("session_bounds"),
        data_integrity_warning=payload.get("data_integrity_warning"),
        window_forensics=payload.get("window_forensics"),
    )


# --- AI Diagnosis Generation ---

@app.post("/api/v1/reports/{report_id}/diagnose", response_model=schemas.DiagnosisResponse)
def diagnose_report(report_id: int, req: schemas.DiagnosisRequest):
    rep = db.get_report_by_id(report_id)
    if not rep:
        raise HTTPException(status_code=404, detail="Report not found.")

    try:
        analysis, trace = telemetry_service.run_single_diagnosis(
            report=rep,
            scope=req.scope,
            custom_start=req.custom_start,
            custom_end=req.custom_end
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=llm_manager.parse_llm_error(e))

    now_iso = db.utc_now_iso()
    cfg = llm_manager.get_role_config(role="primary")
    tel_payload = telemetry_service.build_telemetry_payload(
        rep, scope=req.scope, custom_start=req.custom_start, custom_end=req.custom_end
    )
    art_title = db.build_descriptive_artifact_title(
        scope=req.scope,
        kpis=tel_payload.get("kpis"),
        content_md=analysis,
        mode="one_shot",
    )
    artifact = db.create_report_artifact(
        report_id=report_id,
        scope=req.scope,
        content_md=analysis,
        mode="one_shot",
        title=art_title,
        metadata={"provider": cfg.get("provider", ""), "model": cfg.get("model", "")},
    )
    db.update_report_analysis(
        report_id,
        analysis,
        trace,
        now_iso,
        scope=req.scope,
        meta={"mode": "one_shot", "artifact_id": artifact["id"], "version": artifact["version"]},
    )

    updated_rep = db.get_report_by_id(report_id)
    raw_analyses = updated_rep.get("analyses") or {} if updated_rep else {}
    formatted_analyses = {
        k: schemas.ScopeAnalysisDetail(
            text=v.get("text", ""),
            trace=v.get("trace", ""),
            updated_at=_to_iso(v.get("updated_at")),
            mode=v.get("mode", "one_shot"),
            session_id=v.get("session_id"),
            qa_rounds=v.get("qa_rounds"),
            artifact_id=v.get("artifact_id"),
            version=v.get("version"),
        )
        for k, v in raw_analyses.items() if isinstance(v, dict)
    }

    return schemas.DiagnosisResponse(
        report_id=report_id,
        scope=req.scope,
        diagnosis=analysis,
        reasoning_trace=trace,
        updated_at=now_iso,
        analyses=formatted_analyses,
        artifact=artifact,
    )


# --- Comparative Multi-Report Analysis ---

@app.post("/api/v1/comparative/analyze", response_model=schemas.ComparativeResponse)
def analyze_comparative(req: schemas.ComparativeRequest):
    if not req.report_ids:
        raise HTTPException(status_code=400, detail="No report IDs provided.")

    comp_key = "_".join(str(i) for i in sorted(req.report_ids))
    cached = db.get_combined_analysis(comp_key, scope_key=req.scope)
    if cached and cached.get("analysis_text"):
        return schemas.ComparativeResponse(
            report_ids=req.report_ids,
            scope=req.scope,
            analysis=cached["analysis_text"],
            reasoning_trace=cached.get("reasoning_trace", ""),
            cached=True
        )

    all_reps = [db.get_report_by_id(rid) for rid in req.report_ids]
    valid_reps = [r for r in all_reps if r]
    if len(valid_reps) < len(req.report_ids):
        raise HTTPException(status_code=404, detail="One or more specified reports were not found.")

    try:
        combined_text, trace = telemetry_service.run_comparative_analysis(
            reports=valid_reps,
            scope=req.scope
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=llm_manager.parse_llm_error(e))

    db.save_combined_analysis(comp_key, combined_text, reasoning_trace=trace, scope_key=req.scope)

    return schemas.ComparativeResponse(
        report_ids=req.report_ids,
        scope=req.scope,
        analysis=combined_text,
        reasoning_trace=trace,
        cached=False
    )


@app.get("/api/v1/comparative/export-md")
def export_comparative_markdown(report_ids: str, scope: str = "night"):
    try:
        rids = [int(x.strip()) for x in report_ids.split(",") if x.strip()]
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid report_ids format. Expected comma-separated integers.")

    if not rids:
        raise HTTPException(status_code=400, detail="No report IDs supplied.")

    reports = [db.get_report_by_id(rid) for rid in rids]
    valid_reps = [r for r in reports if r]
    if not valid_reps:
        raise HTTPException(status_code=404, detail="None of the specified reports were found.")

    comp_key = "_".join(str(i) for i in sorted(rids))
    cached = db.get_combined_analysis(comp_key, scope_key=scope)
    analysis_text = cached.get("analysis_text", "") if cached else ""

    md = telemetry_service.build_comparative_markdown(
        reports=valid_reps,
        filter_mode=scope,
        analysis_text=analysis_text
    )

    clean_filename = f"comparative_{scope}_{comp_key}.md"
    return PlainTextResponse(
        content=md,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{clean_filename}"'}
    )


# --- Chat Consultation Threads & Messages ---

def _format_thread_response(th: dict) -> schemas.ThreadResponse:
    count = db.get_message_count_for_thread(th["id"])
    return schemas.ThreadResponse(
        id=th["id"],
        report_id=th.get("report_id"),
        title=th["title"],
        message_count=count,
        created_at=_to_iso(th.get("created_at")),
        updated_at=_to_iso(th.get("updated_at"))
    )


def _format_message_response(m: dict) -> schemas.MessageResponse:
    return schemas.MessageResponse(
        id=m["id"],
        report_id=m.get("report_id"),
        thread_id=m.get("thread_id"),
        role=m["role"],
        content=m["content"],
        filter_context=m.get("filter_context", ""),
        is_collapsed=bool(m.get("is_collapsed", 0)),
        created_at=_to_iso(m.get("created_at"))
    )


@app.get("/api/v1/reports/{report_id}/threads", response_model=List[schemas.ThreadResponse])
def get_report_threads(report_id: int):
    threads = db.get_threads_for_report(report_id)
    return [_format_thread_response(th) for th in threads]


@app.post("/api/v1/reports/{report_id}/threads", response_model=schemas.ThreadResponse)
def create_report_thread(report_id: int, req: schemas.ThreadCreateRequest):
    if report_id > 0:
        rep = db.get_report_by_id(report_id)
        if not rep:
            raise HTTPException(status_code=404, detail="Report not found.")
    elif report_id != -999999 and report_id < 0:
        prof = db.get_device_profile(-report_id)
        if not prof:
            raise HTTPException(status_code=404, detail="Device profile not found.")

    th_id = db.create_thread(report_id=report_id, title=req.title)
    th = db.get_thread_by_id(th_id)
    return _format_thread_response(th)


@app.put("/api/v1/threads/{thread_id}", response_model=schemas.ThreadResponse)
def rename_thread(thread_id: int, req: schemas.ThreadRenameRequest):
    th = db.get_thread_by_id(thread_id)
    if not th:
        raise HTTPException(status_code=404, detail="Thread not found.")

    db.rename_thread(thread_id, req.title)
    updated = db.get_thread_by_id(thread_id)
    return _format_thread_response(updated)


@app.delete("/api/v1/threads/{thread_id}")
def delete_thread(thread_id: int):
    th = db.get_thread_by_id(thread_id)
    if not th:
        raise HTTPException(status_code=404, detail="Thread not found.")

    db.delete_thread(thread_id)
    return {"deleted": True, "id": thread_id}


@app.post("/api/v1/threads/{thread_id}/clear")
def clear_thread(thread_id: int):
    th = db.get_thread_by_id(thread_id)
    if not th:
        raise HTTPException(status_code=404, detail="Thread not found.")

    db.clear_thread_messages(thread_id)
    return {"cleared": True, "id": thread_id}


@app.get("/api/v1/threads/{thread_id}/messages", response_model=List[schemas.MessageResponse])
def get_thread_messages(thread_id: int):
    th = db.get_thread_by_id(thread_id)
    if not th:
        raise HTTPException(status_code=404, detail="Thread not found.")

    msgs = db.get_chat_messages(report_id=th.get("report_id"), thread_id=thread_id)
    return [_format_message_response(m) for m in msgs]


@app.post("/api/v1/threads/{thread_id}/messages", response_model=schemas.MessageResponse)
def post_thread_message(thread_id: int, req: schemas.MessageCreateRequest):
    th = db.get_thread_by_id(thread_id)
    if not th:
        raise HTTPException(status_code=404, detail="Thread not found.")

    rep_id = th.get("report_id")

    # 1. Save user prompt
    user_msg_id = db.save_chat_message(
        report_id=rep_id,
        role="user",
        content=req.content,
        thread_id=thread_id,
        filter_context=req.filter_context or ""
    )

    # 2. Auto-title if it's the first message
    existing_msgs = db.get_chat_messages(report_id=rep_id, thread_id=thread_id)
    if len(existing_msgs) <= 1 and any(tag in th.get("title", "") for tag in ["New", "Main", "Untitled", "Initial", "General"]):
        auto_title = req.content[:30].strip() + ("..." if len(req.content) > 30 else "")
        db.rename_thread(thread_id, auto_title)

    # 3. Build system prompt & history
    action_type = "chat"
    if rep_id == -999999:
        action_type = "master_experiment_chat"
        current_synth = db.get_master_synthesis()
        synth_ctx = current_synth["text"] if current_synth else "No master synthesis generated yet."
        all_rep = db.get_all_reports()
        chronicle_lines = []
        active_inv_profile = db.get_latest_device_profile()
        profile_summary = parser.get_inventory_summary_for_llm(active_inv_profile.get("parsed_data", {})) if active_inv_profile else ""
        if profile_summary:
            chronicle_lines.append(profile_summary + "\n")
        active_routers = db.get_active_wifi_routers()
        router_summary = parser.format_router_context_for_llm(active_routers)
        if router_summary:
            chronicle_lines.append(router_summary + "\n")
        n_s = int(db.get_setting("night_start_hour", "23"))
        n_e = int(db.get_setting("night_end_hour", "7"))
        for idx, r in enumerate(all_rep):
            chronicle_lines.append(f"SESSION {idx+1}: {r['custom_name']} ({r.get('timestamp_str', '')}) - {r.get('description', '')}")
            chronicle_lines.append(telemetry_service.build_compact_summary(r, filter_mode="night", n_start=n_s, n_end=n_e))
        sys_prompt = (
            "You are a Principal Android Battery & Performance Architect.\n"
            "You are consulting with the user regarding their overarching multi-day battery experiment synthesis and long-term optimization blueprint.\n\n"
            "=== EXECUTIVE MASTER SYNTHESIS ===\n"
            f"{synth_ctx}\n\n"
            "=== COMPLETE MULTI-DAY TEST RUN CHRONICLE ===\n"
            + "\n".join(chronicle_lines)
        )
    elif rep_id is not None and rep_id < 0:
        action_type = "profile_chat"
        prof = db.get_device_profile(-rep_id)
        p_data = prof.get("parsed_data", {}) if prof else {}
        prof_telemetry_summary = parser.get_inventory_summary_for_llm(p_data)
        active_routers = db.get_active_wifi_routers()
        router_summary = parser.format_router_context_for_llm(active_routers)
        if router_summary:
            prof_telemetry_summary = f"{router_summary}\n\n{prof_telemetry_summary}"
        prof_chat_tmpl = llm_manager.get_prompt_template("profile_chat")
        try:
            sys_prompt = prof_chat_tmpl.format(
                device_model=p_data.get("device_model", "Unknown Device"),
                os_build=p_data.get("os_build", "Unknown Build"),
                android_version=p_data.get("android_version", "Unknown"),
                doze_deep=p_data.get("doze_deep_state", "UNKNOWN"),
                doze_light=p_data.get("doze_light_state", "UNKNOWN"),
                audit_report=prof.get("ai_analysis", "") if prof else "",
                profile_telemetry=prof_telemetry_summary
            )
        except Exception:
            sys_prompt = f"Device Profile Context:\n{prof_telemetry_summary}"
    else:
        rep = db.get_report_by_id(rep_id) if rep_id else None
        if rep:
            scope_filter = (req.filter_context or "all").lower().strip()
            valid_scope = scope_filter if scope_filter in ["night", "screen_off", "custom", "all"] else "all"
            n_s = int(db.get_setting("night_start_hour", "23"))
            n_e = int(db.get_setting("night_end_hour", "7"))
            summary_compact = telemetry_service.build_compact_summary(
                rep,
                filter_mode=valid_scope,
                n_start=n_s,
                n_end=n_e
            )
            active_inv = db.get_latest_device_profile()
            inv_sum = parser.format_bugreport_config_for_llm(
                rep.get("config_snapshot"),
                fallback_profile=active_inv.get("parsed_data", {}) if active_inv else None,
                report_timestamp=rep.get("timestamp_str"),
                fallback_profile_timestamp=active_inv.get("updated_at") if active_inv else None,
            )
            active_routers = db.get_active_wifi_routers()
            r_sum = parser.format_router_context_for_llm(active_routers)
            full_tel = summary_compact
            if inv_sum:
                full_tel = f"{inv_sum}\n\n{full_tel}"
            if r_sum:
                full_tel = f"{r_sum}\n\n{full_tel}"

            rep_analyses = rep.get("analyses") or {}
            active_diag = rep_analyses.get(valid_scope) or rep_analyses.get("all")
            if active_diag and isinstance(active_diag, dict) and active_diag.get("text"):
                diag_block = f"\n\n=== PRIOR AI DIAGNOSTIC FOR ACTIVE SCOPE ({valid_scope.upper()}) ===\n{active_diag['text']}"
                full_tel = f"{full_tel}{diag_block}"

            chat_tmpl = llm_manager.get_prompt_template("chat_assistant")
            try:
                sys_prompt = chat_tmpl.format(
                    filter_context=valid_scope,
                    report_name=rep.get("custom_name", rep.get("filename", "")),
                    device_info=rep.get("device_info", "Android Device"),
                    timestamp_str=rep.get("timestamp_str", ""),
                    description=rep.get("description", ""),
                    telemetry_data=full_tel
                )
            except Exception:
                sys_prompt = f"You are Battery Oracle.\nActive Report: {rep.get('custom_name')}\nFilter Context: {valid_scope}\n{full_tel}"
        else:
            sys_prompt = "You are Battery Oracle, an expert Android battery telemetry and drain regression AI consultant."

    llm_messages = [{"role": "system", "content": sys_prompt}]
    for m in existing_msgs:
        llm_messages.append({"role": m["role"], "content": m["content"]})

    # 4. Invoke LLM
    try:
        reply = llm_manager.call_llm_tracked(
            messages=llm_messages,
            report_id=rep_id,
            thread_id=thread_id,
            action_type=action_type
        )
    except Exception as e:
        if user_msg_id:
            db.delete_chat_message(user_msg_id)
        raise HTTPException(status_code=502, detail=llm_manager.parse_llm_error(e))

    # 5. Persist assistant reply
    asst_id = db.save_chat_message(
        report_id=th.get("report_id"),
        role="assistant",
        content=reply,
        thread_id=thread_id,
        filter_context=req.filter_context or ""
    )

    # Return newly generated assistant message
    asst_msgs = db.get_chat_messages(report_id=th.get("report_id"), thread_id=thread_id)
    target_msg = next((m for m in asst_msgs if m["id"] == asst_id), None)
    if not target_msg:
        target_msg = {
            "id": asst_id,
            "report_id": th.get("report_id"),
            "thread_id": thread_id,
            "role": "assistant",
            "content": reply,
            "filter_context": req.filter_context or "",
            "is_collapsed": 0,
            "created_at": db.utc_now_iso()
        }
    return _format_message_response(target_msg)


@app.put("/api/v1/messages/{message_id}/collapse", response_model=schemas.MessageResponse)
def toggle_message_collapse(message_id: int):
    conn = db.get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM chat_messages WHERE id = ?", (message_id,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        raise HTTPException(status_code=404, detail="Message not found.")

    msg = dict(row)
    new_state = not bool(msg.get("is_collapsed", 0))
    db.toggle_message_collapsed(message_id, new_state)
    msg["is_collapsed"] = 1 if new_state else 0
    return _format_message_response(msg)


@app.delete("/api/v1/messages/{message_id}")
def delete_message(message_id: int):
    conn = db.get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM chat_messages WHERE id = ?", (message_id,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        raise HTTPException(status_code=404, detail="Message not found.")

    db.delete_chat_message(message_id)
    return {"deleted": True, "id": message_id}


@app.post("/api/v1/threads/{thread_id}/fork", response_model=schemas.ThreadResponse)
def fork_thread_endpoint(thread_id: int, req: schemas.ThreadForkRequest):
    th = db.get_thread_by_id(thread_id)
    if not th:
        raise HTTPException(status_code=404, detail="Thread not found.")

    new_th_id = db.fork_thread(
        source_thread_id=thread_id,
        from_message_id=req.from_message_id,
        new_title=req.new_title or "Forked Investigation"
    )
    new_th = db.get_thread_by_id(new_th_id)
    return _format_thread_response(new_th)


@app.get("/api/v1/threads/{thread_id}/export-md")
def export_thread_markdown(thread_id: int):
    th = db.get_thread_by_id(thread_id)
    if not th:
        raise HTTPException(status_code=404, detail="Thread not found.")

    msgs = db.get_chat_messages(report_id=th.get("report_id"), thread_id=thread_id)

    md = [f"# 💬 Battery Oracle Investigation Transcript: {th.get('title', 'Investigation')}\n"]
    if th.get("created_at"):
        md.append(f"- **Thread Created:** `{th['created_at']}`")
    try:
        from zoneinfo import ZoneInfo
        tz_name = db.get_setting("device_timezone", "Europe/Warsaw")
        exported_str = datetime.now(ZoneInfo(tz_name)).strftime("%Y-%m-%d %H:%M %Z")
    except Exception:
        exported_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    md.append(f"- **Exported:** `{exported_str}`")
    md.append(f"- **Messages Count:** `{len(msgs)}`\n\n---\n")

    for m in msgs:
        role_label = "🧑 User" if m["role"] == "user" else "🔮 Oracle AI"
        ts = f" *({m.get('created_at', '')})*" if m.get("created_at") else ""
        ctx = f" `[{m['filter_context']}]`" if m.get("filter_context") else ""
        md.append(f"### {role_label}{ctx}{ts}\n")
        md.append(f"{m['content']}\n\n---\n")

    clean_filename = f"chat_thread_{thread_id}.md"
    return PlainTextResponse(
        content="\n".join(md),
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{clean_filename}"'}
    )


# --- System Settings, Providers, Models & Prompts ---

@app.get("/api/v1/settings", response_model=schemas.SettingsResponse, dependencies=[Depends(auth.require_admin)])
def get_settings():
    cfg = llm_manager.get_active_config()
    prov = db.get_setting("llm_provider") or db.get_setting("active_llm_provider") or cfg["provider"]
    mod = db.get_setting("llm_model") or db.get_setting("active_llm_model") or cfg["model"]
    api_key = db.get_setting("llm_api_key") or cfg["api_key"] or ""
    api_base = db.get_setting("llm_api_base") or cfg["api_base"] or ""

    providers_list = []
    for k, v in llm_manager.PROVIDER_PRESETS.items():
        providers_list.append(
            schemas.ProviderPresetInfo(
                name=k,
                default_model=v.get("default_model", ""),
                default_base=v.get("default_base"),
                requires_key=bool(v.get("requires_key", True))
            )
        )

    return schemas.SettingsResponse(
        device_timezone=db.get_setting("device_timezone", "Europe/Warsaw"),
        night_start_hour=int(db.get_setting("night_start_hour", "23")),
        night_end_hour=int(db.get_setting("night_end_hour", "7")),
        chat_enter_mode=db.get_setting("chat_enter_mode", "newline"),
        app_theme=db.get_setting("app_theme", "dark"),
        auto_diagnose_on_import=db.get_setting("auto_diagnose_on_import", "false").lower() == "true",
        auto_start_agent=db.get_setting("auto_start_agent", "false").lower() == "true",
        active_llm_provider=prov,
        active_llm_model=mod,
        llm_api_key=api_key,
        llm_api_base=api_base,
        gemini_key_set=bool(os.getenv("GEMINI_API_KEY") or db.get_setting("gemini_api_key") or (prov == "Google Gemini" and api_key)),
        openrouter_key_set=bool(os.getenv("OPENROUTER_API_KEY") or db.get_setting("openrouter_api_key") or (prov == "OpenRouter" and api_key)),
        openai_key_set=bool(os.getenv("OPENAI_API_KEY") or db.get_setting("openai_api_key") or (prov == "OpenAI" and api_key)),
        anthropic_key_set=bool(os.getenv("ANTHROPIC_API_KEY") or db.get_setting("anthropic_api_key") or (prov == "Anthropic" and api_key)),
        groq_key_set=bool(os.getenv("GROQ_API_KEY") or db.get_setting("groq_api_key") or (prov == "Groq" and api_key)),
        agent_llm_provider=db.get_setting("agent_llm_provider", ""),
        agent_llm_model=db.get_setting("agent_llm_model", ""),
        compactor_llm_provider=db.get_setting("compactor_llm_provider", ""),
        compactor_llm_model=db.get_setting("compactor_llm_model", ""),
        agent_autonomy_mode=agent_tools.get_autonomy_mode(),
        agent_tool_policies=agent_tools.get_saved_tool_policies(),
        agent_context_soft_budget=int(db.get_setting("agent_context_soft_budget", "16000")),
        raw_archive_retention_per_device=bugreport_archive.get_retention_limit(),
        sidebar_collapsed=db.get_setting("sidebar_collapsed", "false").lower() == "true",
        sidebar_width=int(db.get_setting("sidebar_width", "320")),
        providers=providers_list
    )


@app.post("/api/v1/settings", response_model=schemas.SettingsResponse, dependencies=[Depends(auth.require_admin)])
def update_settings(req: schemas.SettingsUpdateRequest):
    if req.device_timezone is not None:
        db.set_setting("device_timezone", req.device_timezone)
    if req.night_start_hour is not None:
        db.set_setting("night_start_hour", str(req.night_start_hour))
    if req.night_end_hour is not None:
        db.set_setting("night_end_hour", str(req.night_end_hour))
    if req.chat_enter_mode is not None:
        db.set_setting("chat_enter_mode", req.chat_enter_mode)
    if req.app_theme in ("dark", "light"):
        db.set_setting("app_theme", req.app_theme)
    if req.auto_diagnose_on_import is not None:
        db.set_setting("auto_diagnose_on_import", "true" if req.auto_diagnose_on_import else "false")
    if req.auto_start_agent is not None:
        db.set_setting("auto_start_agent", "true" if req.auto_start_agent else "false")
    if req.sidebar_collapsed is not None:
        db.set_setting("sidebar_collapsed", "true" if req.sidebar_collapsed else "false")
    if req.sidebar_width is not None:
        db.set_setting("sidebar_width", str(req.sidebar_width))
    if req.active_llm_provider is not None:
        db.set_setting("llm_provider", req.active_llm_provider)
        db.set_setting("active_llm_provider", req.active_llm_provider)
    if req.active_llm_model is not None:
        prov = req.active_llm_provider or db.get_setting("llm_provider", "Google Gemini")
        norm_mod = llm_manager.save_custom_model(prov, req.active_llm_model) or req.active_llm_model
        db.set_setting("llm_model", norm_mod)
        db.set_setting("active_llm_model", norm_mod)
    if req.llm_api_key is not None:
        db.set_setting("llm_api_key", req.llm_api_key)
    if req.llm_api_base is not None:
        db.set_setting("llm_api_base", req.llm_api_base)
    if req.gemini_api_key is not None:
        db.set_setting("gemini_api_key", req.gemini_api_key)
        if (req.active_llm_provider or db.get_setting("llm_provider", "Google Gemini")) == "Google Gemini":
            db.set_setting("llm_api_key", req.gemini_api_key)
    if req.openrouter_api_key is not None:
        db.set_setting("openrouter_api_key", req.openrouter_api_key)
        if (req.active_llm_provider or db.get_setting("llm_provider")) == "OpenRouter":
            db.set_setting("llm_api_key", req.openrouter_api_key)
    if req.openai_api_key is not None:
        db.set_setting("openai_api_key", req.openai_api_key)
        if (req.active_llm_provider or db.get_setting("llm_provider")) == "OpenAI":
            db.set_setting("llm_api_key", req.openai_api_key)
    if req.anthropic_api_key is not None:
        db.set_setting("anthropic_api_key", req.anthropic_api_key)
        if (req.active_llm_provider or db.get_setting("llm_provider")) == "Anthropic":
            db.set_setting("llm_api_key", req.anthropic_api_key)
    if req.groq_api_key is not None:
        db.set_setting("groq_api_key", req.groq_api_key)
        if (req.active_llm_provider or db.get_setting("llm_provider")) == "Groq":
            db.set_setting("llm_api_key", req.groq_api_key)

    if req.agent_llm_provider is not None:
        db.set_setting("agent_llm_provider", req.agent_llm_provider)
    if req.agent_llm_model is not None:
        a_prov = req.agent_llm_provider if req.agent_llm_provider is not None else (db.get_setting("agent_llm_provider", "") or db.get_setting("llm_provider", "Google Gemini"))
        norm_a = llm_manager.save_custom_model(a_prov, req.agent_llm_model) if req.agent_llm_model.strip() else ""
        db.set_setting("agent_llm_model", norm_a)
    if req.compactor_llm_provider is not None:
        db.set_setting("compactor_llm_provider", req.compactor_llm_provider)
    if req.compactor_llm_model is not None:
        c_prov = req.compactor_llm_provider if req.compactor_llm_provider is not None else (db.get_setting("compactor_llm_provider", "") or db.get_setting("llm_provider", "Google Gemini"))
        norm_c = llm_manager.save_custom_model(c_prov, req.compactor_llm_model) if req.compactor_llm_model.strip() else ""
        db.set_setting("compactor_llm_model", norm_c)
    if req.agent_autonomy_mode is not None and req.agent_autonomy_mode in ("supervised", "balanced", "full_auto"):
        db.set_setting("agent_autonomy_mode", req.agent_autonomy_mode)
    if req.agent_tool_policies is not None:
        cur = agent_tools.get_saved_tool_policies()
        for k, v in req.agent_tool_policies.items():
            if k in agent_tools.TOOL_REGISTRY and v in ("auto", "ask", "disabled"):
                cur[k] = v
        db.set_setting("agent_tool_policies", json.dumps(cur))
    if req.agent_context_soft_budget is not None:
        db.set_setting("agent_context_soft_budget", str(max(4000, min(200000, req.agent_context_soft_budget))))
    if req.raw_archive_retention_per_device is not None:
        val = int(req.raw_archive_retention_per_device)
        clamped = 0 if val <= 0 else max(1, min(100, val))
        db.set_setting("raw_archive_retention_per_device", str(clamped))

    return get_settings()


@app.get("/api/v1/models", response_model=schemas.ModelsResponse)
def get_models(provider: str = "Google Gemini"):
    models = llm_manager.get_all_models_for_provider(provider)
    custom_models = llm_manager.get_custom_models(provider)
    preset = llm_manager.PROVIDER_PRESETS.get(provider, {})
    raw_default = preset.get("default_model", models[0] if models else "")

    # Include both full IDs and short IDs in `models` list for backward compatibility with existing tests
    combined_list = list(models)
    for m in models:
        short = m.replace("gemini/", "").replace("openrouter/", "")
        if short not in combined_list:
            combined_list.append(short)

    probe_map = llm_manager.probe_models_availability(
        provider="Ollama" if provider == "Ollama / Local" else provider,
        models=models,
        cache_only=True,
    )

    details = [
        schemas.ModelItemDetail(
            id=m,
            pricing=llm_manager.get_model_pricing(m),
            is_custom=(m in custom_models),
            status=probe_map.get(m, {}).get("status"),
            status_detail=probe_map.get(m, {}).get("detail"),
        )
        for m in models
    ]

    return schemas.ModelsResponse(
        provider=provider,
        models=combined_list,
        model_details=details,
        custom_models=custom_models,
        default_model=raw_default
    )


@app.post("/api/v1/models/fetch-live", response_model=schemas.FetchLiveModelsResponse)
def fetch_live_models_endpoint(req: schemas.FetchLiveModelsRequest):
    prov_arg = "Ollama" if req.provider == "Ollama / Local" else req.provider
    discovered, msg = llm_manager.fetch_available_models(
        provider=prov_arg,
        api_key=req.api_key,
        api_base=req.api_base
    )
    probe_map = llm_manager.probe_models_availability(
        provider=prov_arg,
        models=discovered,
        api_key=req.api_key,
        api_base=req.api_base,
        force_refresh=req.force_refresh,
        cache_only=not req.verify_access,
    )
    if probe_map:
        status_rank = {"available": 0, "rate_limited": 1, None: 2, "no_quota": 3, "unavailable": 4}
        discovered = sorted(
            discovered,
            key=lambda m: status_rank.get(probe_map.get(m, {}).get("status"), 2),
        )
        if req.verify_access:
            avail_cnt = sum(1 for v in probe_map.values() if v.get("status") == "available")
            busy_cnt = sum(1 for v in probe_map.values() if v.get("status") == "rate_limited")
            locked_cnt = sum(1 for v in probe_map.values() if v.get("status") in ("no_quota", "unavailable"))
            msg = f"✅ Verified {len(probe_map)} models: {avail_cnt} available, {busy_cnt} busy, {locked_cnt} no quota/unavailable."

    custom_models = llm_manager.get_custom_models(req.provider)
    details = [
        schemas.ModelItemDetail(
            id=m,
            pricing=llm_manager.get_model_pricing(m),
            is_custom=(m in custom_models),
            status=probe_map.get(m, {}).get("status"),
            status_detail=probe_map.get(m, {}).get("detail"),
        )
        for m in discovered
    ]
    return schemas.FetchLiveModelsResponse(
        provider=req.provider,
        models=discovered,
        model_details=details,
        message=msg
    )


@app.post("/api/v1/models/custom", response_model=schemas.ModelsResponse)
def add_custom_model_endpoint(req: schemas.CustomModelRequest):
    llm_manager.save_custom_model(req.provider, req.model_name)
    return get_models(req.provider)


@app.delete("/api/v1/models/custom", response_model=schemas.ModelsResponse)
def delete_custom_model_endpoint(provider: str, model_name: str):
    llm_manager.delete_custom_model(provider, model_name)
    return get_models(provider)


@app.post("/api/v1/settings/test-connection", dependencies=[Depends(auth.require_admin)])
def test_connection_endpoint(req: schemas.ConnectionTestRequest):
    ok, msg = llm_manager.test_connection(
        model=req.model,
        api_key=req.api_key,
        api_base=req.api_base,
        provider=req.provider
    )
    return {"success": ok, "message": msg}


@app.get("/api/v1/prompts")
def get_all_prompts():
    res = {}
    for k in llm_manager.DEFAULT_PROMPTS.keys():
        res[k] = llm_manager.get_prompt_template(k)
    return {"prompts": res, "defaults": llm_manager.DEFAULT_PROMPTS}


@app.put("/api/v1/prompts")
def update_prompts_endpoint(req: schemas.PromptsUpdateRequest):
    data = req.model_dump(exclude_none=True)
    for k, val in data.items():
        if k in llm_manager.DEFAULT_PROMPTS:
            llm_manager.set_prompt_template(k, val)
    return get_all_prompts()


@app.post("/api/v1/prompts/reset")
def reset_prompts_endpoint():
    llm_manager.reset_prompt_templates()
    return get_all_prompts()


# --- Device Profiles ---

def _format_device_profile_detail(p: dict) -> schemas.DeviceProfileDetail:
    active_id = db.get_active_device_profile_id()
    return schemas.DeviceProfileDetail(
        id=p["id"],
        profile_name=p["profile_name"],
        device_model=p.get("device_model") or p.get("parsed_data", {}).get("device_model", "Unknown Device"),
        os_build=p.get("os_build") or p.get("parsed_data", {}).get("os_build", "Unknown OS"),
        device_key=p.get("device_key") or "",
        is_active_context=(p["id"] == active_id),
        raw_content=p["raw_content"],
        parsed_data=p.get("parsed_data", {}),
        analysis_text=p.get("ai_analysis") or p.get("analysis_text") or "",
        reasoning_trace=p.get("ai_analysis_trace") or p.get("reasoning_trace") or "",
        analysis_updated_at=_to_iso(p.get("ai_analysis_updated_at") or p.get("updated_at")),
        created_at=_to_iso(p.get("created_at")),
        updated_at=_to_iso(p.get("updated_at"))
    )


@app.get("/api/v1/device-profiles", response_model=List[schemas.DeviceProfileSummary])
def list_device_profiles(device_key: Optional[str] = None):
    profiles = db.get_all_device_profiles(device_key=device_key)
    active_id = db.get_active_device_profile_id()
    return [
        schemas.DeviceProfileSummary(
            id=p["id"],
            profile_name=p["profile_name"],
            device_model=p.get("device_model") or p.get("parsed_data", {}).get("device_model", "Unknown Device"),
            os_build=p.get("os_build") or p.get("parsed_data", {}).get("os_build", "Unknown OS"),
            device_key=p.get("device_key") or "",
            is_active_context=(p["id"] == active_id),
            created_at=_to_iso(p.get("created_at")),
            updated_at=_to_iso(p.get("updated_at"))
        )
        for p in profiles
    ]


@app.post("/api/v1/device-profiles/upload", response_model=schemas.DeviceProfileDetail)
async def upload_device_profile(
    file: UploadFile = File(...),
    profile_name: Optional[str] = Form(None),
    profile_id: Optional[int] = Form(None)
):
    content = await file.read()
    raw_text = content.decode("utf-8", errors="replace")

    # Upfront validation of device profile content
    is_valid, err_msg = parser.validate_device_inventory(raw_text)
    if not is_valid:
        raise HTTPException(status_code=400, detail=err_msg)

    parsed_data = parser.parse_device_inventory(raw_text)

    name = profile_name or (file.filename or "Device Profile").replace(".txt", "")
    pid = db.save_device_profile(
        profile_name=name,
        raw_content=raw_text,
        parsed_data=parsed_data,
        profile_id=profile_id
    )
    created = db.get_device_profile(pid)
    return _format_device_profile_detail(created)


@app.put("/api/v1/device-profiles/{profile_id}/set-active", response_model=schemas.DeviceProfileDetail)
def set_active_device_profile_endpoint(profile_id: int):
    p = db.get_device_profile(profile_id)
    if not p:
        raise HTTPException(status_code=404, detail="Device profile not found.")
    db.set_active_device_profile(profile_id)
    return _format_device_profile_detail(p)


@app.get("/api/v1/device-profiles/compare")
def compare_device_profiles(profile_a: int, profile_b: int):
    pa = db.get_device_profile(profile_a)
    pb = db.get_device_profile(profile_b)
    if not pa or not pb:
        raise HTTPException(status_code=404, detail="One or both device profiles not found.")

    diff = parser.compute_profile_diff(pa, pb)
    cmp_cache_key = f"profile_cmp_ai_{min(profile_a, profile_b)}_{max(profile_a, profile_b)}_{profile_a}"
    cached_analysis = db.get_setting(cmp_cache_key, "")
    cached_ts = db.get_setting(f"{cmp_cache_key}_ts", "")

    return {
        "profile_a": _format_device_profile_detail(pa),
        "profile_b": _format_device_profile_detail(pb),
        "diff": diff,
        "ai_analysis": cached_analysis,
        "updated_at": cached_ts
    }


@app.post("/api/v1/device-profiles/compare/audit")
def audit_device_profile_comparison(req: schemas.ProfileCompareRequest):
    pa = db.get_device_profile(req.profile_a_id)
    pb = db.get_device_profile(req.profile_b_id)
    if not pa or not pb:
        raise HTTPException(status_code=404, detail="One or both device profiles not found.")

    diff = parser.compute_profile_diff(pa, pb)
    diff_summary_str = parser.format_profile_diff_for_llm(pa, pb, diff)
    cmp_prompt_tmpl = llm_manager.get_prompt_template("profile_comparison")
    formatted_cmp_prompt = cmp_prompt_tmpl.format(
        baseline_name=pa["profile_name"],
        baseline_model=diff["model_a"],
        baseline_build=diff["build_a"],
        target_name=pb["profile_name"],
        target_model=diff["model_b"],
        target_build=diff["build_b"],
        diff_summary=diff_summary_str
    )

    try:
        cmp_res = llm_manager.call_llm_tracked(
            messages=[{"role": "system", "content": formatted_cmp_prompt}],
            action_type="profile_comparison"
        )
        cmp_res = parser.sanitize_ai_output(cmp_res)
    except Exception as e:
        raise HTTPException(status_code=502, detail=llm_manager.parse_llm_error(e))

    cmp_cache_key = f"profile_cmp_ai_{min(req.profile_a_id, req.profile_b_id)}_{max(req.profile_a_id, req.profile_b_id)}_{req.profile_a_id}"
    now_ts = db.utc_now_str()
    db.set_setting(cmp_cache_key, cmp_res)
    db.set_setting(f"{cmp_cache_key}_ts", now_ts)

    return {
        "ai_analysis": cmp_res,
        "updated_at": now_ts,
        "diff": diff
    }


@app.get("/api/v1/device-profiles/{profile_id}", response_model=schemas.DeviceProfileDetail)
def get_device_profile(profile_id: int):
    p = db.get_device_profile(profile_id)
    if not p:
        raise HTTPException(status_code=404, detail="Device profile not found.")
    return _format_device_profile_detail(p)


@app.put("/api/v1/device-profiles/{profile_id}", response_model=schemas.DeviceProfileDetail)
def rename_device_profile(profile_id: int, req: schemas.DeviceProfileUpdate):
    p = db.get_device_profile(profile_id)
    if not p:
        raise HTTPException(status_code=404, detail="Device profile not found.")
    if req.profile_name is not None and req.profile_name.strip():
        db.update_device_profile_name(profile_id, req.profile_name)
    if req.device_key is not None:
        db.update_device_profile_device_key(profile_id, req.device_key)
    updated = db.get_device_profile(profile_id)
    return _format_device_profile_detail(updated)


@app.post("/api/v1/device-profiles/{profile_id}/audit", response_model=schemas.DeviceProfileDetail)
def audit_device_profile(profile_id: int):
    profile = db.get_device_profile(profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Device profile not found.")

    p_data = profile.get("parsed_data", {})
    profile_telemetry_str = parser.get_inventory_summary_for_llm(p_data)
    active_routers = db.get_active_wifi_routers()
    router_summary = parser.format_router_context_for_llm(active_routers)
    if router_summary:
        profile_telemetry_str = f"{router_summary}\n\n{profile_telemetry_str}"

    audit_prompt_tmpl = llm_manager.get_prompt_template("profile_audit")
    formatted_audit_prompt = audit_prompt_tmpl.format(
        device_model=p_data.get("device_model", "Unknown"),
        os_build=p_data.get("os_build", "Unknown"),
        android_version=p_data.get("android_version", "Unknown"),
        profile_telemetry=profile_telemetry_str
    )

    try:
        new_analysis = llm_manager.call_llm_tracked(
            messages=[{"role": "system", "content": formatted_audit_prompt}],
            report_id=-profile_id,
            action_type="profile_audit"
        )
        new_analysis = parser.sanitize_ai_output(new_analysis)
    except Exception as e:
        raise HTTPException(status_code=502, detail=llm_manager.parse_llm_error(e))

    db.update_device_profile_analysis(profile_id, new_analysis, "")
    updated = db.get_device_profile(profile_id)
    return _format_device_profile_detail(updated)


@app.delete("/api/v1/device-profiles/{profile_id}")
def delete_device_profile(profile_id: int):
    p = db.get_device_profile(profile_id)
    if not p:
        raise HTTPException(status_code=404, detail="Device profile not found.")
    db.delete_device_profile(profile_id)
    return {"deleted": True, "id": profile_id}


# --- Wi-Fi Routers ---

@app.get("/api/v1/wifi-routers", response_model=List[schemas.WifiRouterResponse])
def list_wifi_routers():
    routers = db.get_all_wifi_routers()
    return [_format_wifi_router(r) for r in routers]


@app.post("/api/v1/wifi-routers/discover")
def discover_wifi_router_specs_endpoint(req: schemas.RouterDiscoverRequest):
    specs, err = llm_manager.discover_router_specs(req.brand.strip(), req.model.strip())
    return {"specs": specs, "error": err}


@app.post("/api/v1/wifi-routers", response_model=schemas.WifiRouterResponse)
def create_wifi_router(req: schemas.WifiRouterCreate):
    rid = db.save_wifi_router(
        router_name=req.router_name,
        brand=req.brand,
        model=req.model,
        specs_json=req.specs_json,
        location_tag=req.location_tag,
        is_active=req.is_active,
        notes=req.notes or ""
    )
    r = db.get_wifi_router(rid)
    return _format_wifi_router(r)


@app.put("/api/v1/wifi-routers/{router_id}", response_model=schemas.WifiRouterResponse)
def update_wifi_router_status(router_id: int, req: schemas.WifiRouterUpdate):
    r = db.get_wifi_router(router_id)
    if not r:
        raise HTTPException(status_code=404, detail="Router not found.")

    if req.router_name is not None or req.brand is not None or req.model is not None or req.specs_json is not None or req.location_tag is not None or req.notes is not None:
        db.save_wifi_router(
            router_name=req.router_name if req.router_name is not None else r["router_name"],
            brand=req.brand if req.brand is not None else r["brand"],
            model=req.model if req.model is not None else r["model"],
            specs_json=req.specs_json if req.specs_json is not None else r.get("specs", {}),
            location_tag=req.location_tag if req.location_tag is not None else r.get("location_tag", "Home"),
            is_active=req.is_active if req.is_active is not None else r.get("is_active", 1),
            notes=req.notes if req.notes is not None else r.get("notes", ""),
            router_id=router_id
        )
    elif req.is_active is not None:
        db.update_wifi_router_active(router_id, req.is_active)

    updated = db.get_wifi_router(router_id)
    return _format_wifi_router(updated)


@app.delete("/api/v1/wifi-routers/{router_id}")
def delete_wifi_router(router_id: int):
    r = db.get_wifi_router(router_id)
    if not r:
        raise HTTPException(status_code=404, detail="Router not found.")

    db.delete_wifi_router(router_id)
    return {"deleted": True, "id": router_id}


# --- Master Experiment Synthesis ---

@app.get("/api/v1/master-synthesis", response_model=schemas.MasterSynthesisResponse)
def get_master_synthesis_endpoint():
    all_reports = db.get_all_reports()
    n_start = int(db.get_setting("night_start_hour", "23"))
    n_end = int(db.get_setting("night_end_hour", "7"))

    scorecard = []
    dates = []
    for r in all_reports:
        if r.get("timestamp_str"):
            dates.append(str(r["timestamp_str"]))
        df_h = r.get("history_data")
        kpi_full = parser.compute_window_kpis(df_h)

        if df_h is not None and not df_h.empty and "Time" in df_h.columns:
            db_c_s = r.get("custom_night_start")
            db_c_e = r.get("custom_night_end")
            if db_c_s and db_c_e:
                s_dt, e_dt = db_c_s, db_c_e
            else:
                s_dt, e_dt = parser.get_latest_night_window(df_h["Time"].min(), df_h["Time"].max(), n_start, n_end)
            df_night = parser.slice_timeline_range(df_h, s_dt, e_dt)
            kpi_night = parser.compute_window_kpis(df_night)
        else:
            kpi_night = parser.compute_window_kpis(None)

        scorecard.append(
            schemas.ScorecardItem(
                report_id=r["id"],
                session_name=r["custom_name"],
                recorded_interval=f"{kpi_full['start_time']} -> {kpi_full['end_time']}",
                full_drop_rate=f"{kpi_full['rate_per_hr']:.2f}% / hr",
                night_standby_rate=f"{kpi_night['rate_per_hr']:.2f}% / hr",
                total_loss=f"{kpi_full['drop_pct']}% ({kpi_full['duration_hrs']:.1f} hrs)",
                night_drop=f"{kpi_night['drop_pct']}% ({kpi_night['duration_hrs']:.1f} hrs)",
                notes=r.get("description") or "Baseline"
            )
        )

    saved = db.get_master_synthesis()
    date_range = f"{min(dates)} -> {max(dates)}" if len(dates) > 1 else (dates[0] if dates else "")

    return schemas.MasterSynthesisResponse(
        scorecard=scorecard,
        synthesis_text=saved["text"] if saved else "",
        reasoning_trace=saved.get("trace", "") if saved else "",
        updated_at=saved.get("updated_at") if saved else None,
        report_count=len(all_reports),
        date_range=date_range
    )


@app.post("/api/v1/master-synthesis/generate", response_model=schemas.MasterSynthesisResponse)
def generate_master_synthesis_endpoint():
    all_reports = db.get_all_reports()
    if not all_reports:
        raise HTTPException(status_code=400, detail="No bugreports available to synthesize.")

    n_s = int(db.get_setting("night_start_hour", "23"))
    n_e = int(db.get_setting("night_end_hour", "7"))

    chronicle = []
    active_inv_profile = db.get_latest_device_profile()
    profile_summary = parser.get_inventory_summary_for_llm(active_inv_profile.get("parsed_data", {})) if active_inv_profile else ""
    if profile_summary:
        chronicle.append(profile_summary + "\n")
    active_routers = db.get_active_wifi_routers()
    router_summary = parser.format_router_context_for_llm(active_routers)
    if router_summary:
        chronicle.append(router_summary + "\n")

    for idx, r in enumerate(all_reports):
        chronicle.append("\n==========================================")
        chronicle.append(f"SESSION {idx+1}: {r['custom_name']}")
        chronicle.append(f"File: {r['filename']} | Timestamp: {r.get('timestamp_str', '')}")
        chronicle.append(f"Device: {r.get('device_info', 'Android Device')}")
        chronicle.append(f"User State / Notes: {r.get('description', 'None')}")
        chronicle.append(telemetry_service.build_compact_summary(r, filter_mode="night", n_start=n_s, n_end=n_e))
        chronicle.append("==========================================\n")

    synth_prompt = llm_manager.get_prompt_template("master_synthesis").format(
        experiment_chronicle="\n".join(chronicle)
    )

    try:
        synthesis_text = llm_manager.call_llm_tracked(
            messages=[{"role": "system", "content": synth_prompt}],
            report_id=-999999,
            action_type="master_experiment_synthesis"
        )
        synthesis_text = parser.sanitize_ai_output(synthesis_text)
    except Exception as e:
        raise HTTPException(status_code=502, detail=llm_manager.parse_llm_error(e))

    db.save_master_synthesis(synthesis_text)
    return get_master_synthesis_endpoint()


# --- Token & Cost Accounting ---

@app.get("/api/v1/accounting", response_model=schemas.AccountingDashboardResponse)
def get_accounting_dashboard():
    return schemas.AccountingDashboardResponse(
        totals=db.get_token_totals(),
        by_report=db.get_token_summary_by_report(),
        by_thread=db.get_token_summary_by_thread(),
        over_time=db.get_token_summary_over_time()
    )


# --- Backfill, Interactive Agentic Investigation & Agent Brain ---

@app.post("/api/v1/reports/backfill")
def backfill_reports_endpoint(req: schemas.BackfillRequest):
    return backfill_reports.backfill_existing_reports(
        search_dir=req.search_dir,
        limit=req.limit,
        backup=req.backup,
    )


@app.get("/api/v1/agent/tools")
def get_agent_tools_endpoint():
    return {
        "autonomy_mode": agent_tools.get_autonomy_mode(),
        "tools": agent_tools.list_tools_with_policies(),
    }


@app.post("/api/v1/reports/{report_id}/agent/start")
def start_agent_investigation_endpoint(report_id: int, req: schemas.AgentStartRequest):
    rep = db.get_report_by_id(report_id)
    if not rep:
        raise HTTPException(status_code=404, detail="Report not found.")
    return StreamingResponse(
        agent_service.start_investigation_stream(
            report_id=report_id,
            scope=req.scope,
            custom_start=req.custom_start,
            custom_end=req.custom_end,
            tool_policy_overrides=req.tool_policy_overrides,
            agent_provider=req.agent_provider,
            agent_model=req.agent_model,
            compactor_provider=req.compactor_provider,
            compactor_model=req.compactor_model,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@app.post("/api/v1/agent/sessions/{session_id}/answer")
def answer_agent_session_endpoint(session_id: int, req: schemas.AgentAnswerRequest):
    sess = db.get_agent_session(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Agent session not found.")
    answers = [a.model_dump() for a in req.answers]
    return StreamingResponse(
        agent_service.submit_answers_stream(
            session_id=session_id,
            answers=answers,
            force_finalize=req.force_finalize,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@app.post("/api/v1/agent/sessions/{session_id}/approve-tool")
def approve_agent_tool_endpoint(session_id: int, req: schemas.AgentApproveToolRequest):
    sess = db.get_agent_session(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Agent session not found.")
    if req.decision not in ("allow_once", "allow_session", "always_allow", "deny"):
        raise HTTPException(status_code=400, detail="Invalid decision.")
    return StreamingResponse(
        agent_service.approve_tool_stream(session_id=session_id, decision=req.decision),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@app.post("/api/v1/agent/sessions/{session_id}/compact")
def compact_agent_session_endpoint(session_id: int):
    try:
        return agent_service.compact_session_context(session_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/api/v1/agent/sessions/{session_id}/summarize")
def summarize_agent_session_endpoint(session_id: int):
    try:
        return agent_service.summarize_session_findings(session_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=llm_manager.parse_llm_error(e))


@app.get("/api/v1/reports/{report_id}/agent/sessions")
def list_report_agent_sessions(report_id: int):
    sessions = db.get_agent_sessions_for_report(report_id)
    return [agent_service.normalize_legacy_session_turns(s) for s in sessions]


@app.get("/api/v1/agent/sessions/{session_id}")
def get_agent_session_endpoint(session_id: int):
    sess = db.get_agent_session(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Agent session not found.")
    return agent_service.normalize_legacy_session_turns(sess)


@app.delete("/api/v1/agent/sessions/{session_id}")
def delete_agent_session_endpoint(session_id: int):
    sess = db.get_agent_session(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Agent session not found.")
    db.delete_agent_session(session_id)
    return {"deleted": True, "id": session_id}


@app.post("/api/v1/agent/sessions/{session_id}/message")
def post_agent_followup_message(session_id: int, req: schemas.AgentFollowupMessageRequest):
    sess = db.get_agent_session(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Agent session not found.")
    if req.report_id is not None:
        try:
            agent_service.switch_session_focus(
                session_id=session_id,
                report_id=req.report_id,
                scope=req.scope or sess.get("scope", "night"),
                custom_start=req.custom_start,
                custom_end=req.custom_end,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    return StreamingResponse(
        agent_service.send_followup_message_stream(
            session_id=session_id,
            message=req.message,
            request_new_report=req.request_new_report,
            scope=req.scope,
            custom_start=req.custom_start,
            custom_end=req.custom_end,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@app.put("/api/v1/agent/sessions/{session_id}/models")
def update_agent_session_models_endpoint(session_id: int, req: schemas.AgentSessionModelsUpdateRequest):
    try:
        return agent_service.update_session_models(
            session_id=session_id,
            agent_provider=req.agent_provider,
            agent_model=req.agent_model,
            compactor_provider=req.compactor_provider,
            compactor_model=req.compactor_model,
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/api/v1/agent/sessions/{session_id}/retry")
def retry_agent_session_endpoint(session_id: int, req: Optional[schemas.AgentRetryRequest] = None):
    sess = db.get_agent_session(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Agent session not found.")
    body = req or schemas.AgentRetryRequest()
    return StreamingResponse(
        agent_service.retry_session_stream(
            session_id=session_id,
            agent_provider=body.agent_provider,
            agent_model=body.agent_model,
            compactor_provider=body.compactor_provider,
            compactor_model=body.compactor_model,
            force_finalize=body.force_finalize,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@app.delete("/api/v1/agent/sessions/{session_id}/messages")
def truncate_agent_session_messages_endpoint(session_id: int, from_index: int):
    try:
        return agent_service.truncate_session_messages(session_id=session_id, from_index=from_index)
    except ValueError as e:
        msg = str(e)
        status_code = 404 if "not found" in msg.lower() else 400
        raise HTTPException(status_code=status_code, detail=msg)


@app.put("/api/v1/agent/sessions/{session_id}/messages/{message_index}")
def edit_agent_session_message_endpoint(
    session_id: int,
    message_index: int,
    req: schemas.AgentEditMessageRequest,
):
    sess = db.get_agent_session(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Agent session not found.")
    messages = list(sess.get("messages") or [])
    if message_index < 0 or message_index >= len(messages):
        raise HTTPException(status_code=400, detail=f"Invalid message index: {message_index}.")
    if messages[message_index].get("role") != "user":
        raise HTTPException(status_code=400, detail="Only user messages can be edited.")
    if not (req.content or "").strip():
        raise HTTPException(status_code=400, detail="Edited message cannot be empty.")

    return StreamingResponse(
        agent_service.edit_message_and_rerun_stream(
            session_id=session_id,
            message_index=message_index,
            content=req.content,
            request_new_report=req.request_new_report,
            scope=req.scope,
            custom_start=req.custom_start,
            custom_end=req.custom_end,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


# --- Versioned Report Artifacts & Export ---

def _render_inline_md(text: str) -> str:
    import html as _html
    import re as _re
    escaped = _html.escape(text)
    escaped = _re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = _re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = _re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)
    escaped = _re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>', escaped)
    return escaped


def _render_markdown_to_html(md_text: str, title: str, subtitle: str = "") -> str:
    import html as _html
    import re as _re

    lines = (md_text or "").splitlines()
    out = []
    in_code = False
    code_lines = []
    in_ul = False
    in_ol = False
    table_rows = []

    def _flush_lists():
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    def _flush_table():
        nonlocal table_rows
        if not table_rows:
            return
        out.append("<table>")
        for idx, r in enumerate(table_rows):
            cells = [c.strip() for c in r.strip().strip("|").split("|")]
            if idx == 1 and all(_re.match(r"^:?-{2,}:?$", c) for c in cells if c):
                continue
            tag = "th" if idx == 0 else "td"
            row_html = "".join(f"<{tag}>{_render_inline_md(c)}</{tag}>" for c in cells)
            out.append(f"<tr>{row_html}</tr>")
        out.append("</table>")
        table_rows = []

    for raw in lines:
        line = raw.rstrip()
        if line.strip().startswith("```"):
            _flush_lists()
            _flush_table()
            if in_code:
                out.append(f"<pre><code>{_html.escape(chr(10).join(code_lines))}</code></pre>")
                code_lines = []
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_lines.append(line)
            continue

        stripped = line.strip()
        if "|" in stripped and stripped.startswith("|") and stripped.endswith("|"):
            _flush_lists()
            table_rows.append(stripped)
            continue
        else:
            _flush_table()

        if not stripped:
            _flush_lists()
            continue

        m_h = _re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if m_h:
            _flush_lists()
            lvl = len(m_h.group(1))
            out.append(f"<h{lvl}>{_render_inline_md(m_h.group(2))}</h{lvl}>")
            continue

        if stripped in ("---", "***"):
            _flush_lists()
            out.append("<hr />")
            continue

        m_ul = _re.match(r"^[-*•]\s+(.+)$", stripped)
        if m_ul:
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{_render_inline_md(m_ul.group(1))}</li>")
            continue

        m_ol = _re.match(r"^\d+\.\s+(.+)$", stripped)
        if m_ol:
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            out.append(f"<li>{_render_inline_md(m_ol.group(1))}</li>")
            continue

        _flush_lists()
        if stripped.startswith(">"):
            out.append(f"<blockquote>{_render_inline_md(stripped.lstrip('> ').strip())}</blockquote>")
        else:
            out.append(f"<p>{_render_inline_md(stripped)}</p>")

    _flush_lists()
    _flush_table()
    if in_code and code_lines:
        out.append(f"<pre><code>{_html.escape(chr(10).join(code_lines))}</code></pre>")

    body_html = "\n".join(out)
    safe_title = _html.escape(title)
    safe_sub = _html.escape(subtitle)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>{safe_title}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; max-width: 900px; margin: 32px auto; padding: 0 20px; color: #1e293b; line-height: 1.6; }}
    .meta {{ color: #64748b; font-size: 13px; border-bottom: 1px solid #e2e8f0; padding-bottom: 12px; margin-bottom: 24px; }}
    h1, h2, h3, h4 {{ color: #0f172a; margin-top: 1.4em; }}
    code {{ background: #f1f5f9; padding: 2px 5px; border-radius: 4px; font-size: 0.9em; }}
    pre {{ background: #0f172a; color: #e2e8f0; padding: 14px; border-radius: 8px; overflow-x: auto; }}
    pre code {{ background: transparent; color: inherit; padding: 0; }}
    table {{ border-collapse: collapse; width: 100%; margin: 16px 0; font-size: 14px; }}
    th, td {{ border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left; }}
    th {{ background: #f8fafc; font-weight: 600; }}
    blockquote {{ border-left: 3px solid #6366f1; margin: 12px 0; padding: 4px 12px; color: #475569; background: #f8fafc; }}
    @media print {{ body {{ margin: 0; max-width: none; }} }}
  </style>
</head>
<body>
  <div class="meta"><strong>BatteryOracle Report</strong>{(' &middot; ' + safe_sub) if safe_sub else ''}</div>
  {body_html}
</body>
</html>"""


@app.get("/api/v1/reports/{report_id}/artifacts")
def list_report_artifacts_endpoint(report_id: int, scope: Optional[str] = None):
    rep = db.get_report_by_id(report_id)
    if not rep:
        raise HTTPException(status_code=404, detail="Report not found.")
    return {"artifacts": db.list_report_artifacts(report_id, scope=scope)}


@app.get("/api/v1/reports/{report_id}/observer-hints", response_model=schemas.ObserverHintsResponse)
def get_report_observer_hints_endpoint(report_id: int):
    import agent_brain
    import forensic_engine

    rep = db.get_report_by_id(report_id)
    if not rep:
        raise HTTPException(status_code=404, detail="Report not found.")
    device_key = rep.get("device_key") or agent_brain.normalize_device_key(rep.get("device_info", ""))
    summaries = db.get_all_reports_summary(device_key=device_key)
    prev_reports = []
    for s in summaries:
        sid = s.get("id")
        if sid and sid < report_id:
            full_p = db.get_report_by_id(sid)
            if full_p:
                prev_reports.append(full_p)
            if len(prev_reports) >= 3:
                break
    active_memories = db.list_agent_memory(device_key=device_key, status="active")
    artifacts = db.list_report_artifacts(report_id)
    experiments = db.list_experiments(device_key)

    has_user_note = False
    dev_session = db.get_active_device_agent_session(device_key)
    if dev_session:
        for m in dev_session.get("messages") or []:
            if (
                m.get("role") == "user"
                and m.get("focus_report_id") == report_id
                and (m.get("has_user_note") or not m.get("preset"))
            ):
                has_user_note = True
                break

    return forensic_engine.compute_observer_hints(
        rep,
        device_key,
        prev_reports=prev_reports,
        active_memories=active_memories,
        artifacts=artifacts,
        experiments=experiments,
        has_user_note=has_user_note,
    )


@app.get("/api/v1/artifacts/{artifact_id}")
def get_report_artifact_endpoint(artifact_id: int):
    art = db.get_report_artifact(artifact_id)
    if not art:
        raise HTTPException(status_code=404, detail="Report artifact not found.")
    return art


@app.put("/api/v1/artifacts/{artifact_id}")
def update_report_artifact_endpoint(artifact_id: int, req: schemas.ReportArtifactUpdateRequest):
    clean_title = (req.title or "").strip()[:160]
    if not clean_title:
        raise HTTPException(status_code=400, detail="Artifact title cannot be empty.")
    updated = db.update_report_artifact_title(artifact_id, clean_title)
    if not updated:
        raise HTTPException(status_code=404, detail="Report artifact not found.")
    return updated


@app.delete("/api/v1/artifacts/{artifact_id}")
def delete_report_artifact_endpoint(artifact_id: int):
    deleted = db.delete_report_artifact(artifact_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Report artifact not found.")
    return {"status": "deleted", "artifact_id": artifact_id}


@app.get("/api/v1/artifacts/{artifact_id}/export")
def export_report_artifact_endpoint(artifact_id: int, format: str = "md"):
    from fastapi.responses import Response
    art = db.get_report_artifact(artifact_id)
    if not art:
        raise HTTPException(status_code=404, detail="Report artifact not found.")
    fmt = (format or "md").lower().strip()
    fname = f"report_{art['report_id']}_{art['scope']}_v{art['version']}"

    if fmt == "md":
        return Response(
            content=art.get("content_md") or "",
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}.md"'},
        )
    elif fmt == "json":
        return Response(
            content=json.dumps(art, indent=2, default=str),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}.json"'},
        )
    elif fmt == "html":
        subtitle = f"Report #{art['report_id']} | Scope: {art['scope']} | v{art['version']} ({art['mode']}) | {art['created_at']}"
        html_doc = _render_markdown_to_html(art.get("content_md") or "", art.get("title") or fname, subtitle=subtitle)
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}.html"'},
        )
    raise HTTPException(status_code=400, detail="Unsupported format. Use md, html, or json.")


@app.get("/api/v1/agent/brain")
def get_agent_brain_endpoint(
    device_key: Optional[str] = None,
    category: Optional[str] = None,
    status: str = "active",
    q: str = "",
):
    if q.strip() and device_key:
        memories = agent_brain.search_brain(
            device_key=device_key,
            query=q.strip(),
            category=category or None,
            include_archived=(status in ("all", "archived")),
            limit=50,
        )
    else:
        memories = db.list_agent_memory(device_key=device_key or None, category=category or None, status=status)
        if q.strip():
            ql = q.strip().lower()
            memories = [m for m in memories if ql in (m.get("entity_key", "").lower() + " " + m.get("summary", "").lower())]

    cards = [db.get_device_brain_card(device_key)] if device_key else db.get_device_brain_card()
    cards = [c for c in cards if c]
    return {
        "cards": cards,
        "memories": memories,
        "total_count": len(memories),
    }


@app.post("/api/v1/agent/brain")
def create_agent_brain_memory(req: schemas.BrainMemoryCreateRequest):
    return agent_brain.upsert_memory(
        device_key=req.device_key,
        category=req.category,
        entity_key=req.entity_key,
        summary=req.summary,
        confidence=req.confidence,
        pinned=req.pinned,
    )


@app.put("/api/v1/agent/brain/{memory_id}")
def update_agent_brain_memory(memory_id: int, req: schemas.BrainMemoryUpdateRequest):
    existing = db.get_agent_memory_by_id(memory_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Brain memory entry not found.")
    updated = db.update_agent_memory_row(
        memory_id=memory_id,
        summary=req.summary,
        status=req.status,
        pinned=req.pinned,
    )
    agent_brain.rebuild_core_device_card(existing["device_key"])
    return updated


@app.delete("/api/v1/agent/brain/{memory_id}")
def delete_agent_brain_memory(memory_id: int):
    existing = db.get_agent_memory_by_id(memory_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Brain memory entry not found.")
    db.delete_agent_memory_row(memory_id)
    agent_brain.rebuild_core_device_card(existing["device_key"])
    return {"deleted": True, "id": memory_id}


@app.post("/api/v1/agent/brain/compact")
def compact_agent_brain_endpoint(req: schemas.BrainCompactRequest):
    return agent_brain.compact_brain(device_key=req.device_key, force=req.force)


# --- Multi-Device Registry, Continuous Device Advisor, Experiments & ADB ---

@app.get("/api/v1/devices", response_model=List[schemas.DeviceItem])
def list_devices_endpoint():
    return db.list_devices()


@app.put("/api/v1/devices/{device_key}", response_model=schemas.DeviceItem)
def update_device_endpoint(device_key: str, req: schemas.DeviceUpdateRequest):
    updated = db.update_device(
        device_key,
        display_name=req.display_name,
        adb_serial=req.adb_serial,
        adb_endpoint=req.adb_endpoint,
        notes=req.notes,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Device not found.")
    for item in db.list_devices():
        if item["device_key"] == device_key:
            return item
    return updated


@app.get("/api/v1/devices/{device_key}/agent/session")
def get_device_advisor_session_endpoint(device_key: str):
    active = db.get_active_device_agent_session(device_key)
    all_sessions = db.list_device_agent_sessions(device_key, include_archived=True)
    archived = [
        {
            "id": s["id"],
            "report_id": s["report_id"],
            "scope": s["scope"],
            "status": s["status"],
            "message_count": len(s.get("messages") or []),
            "updated_at": s.get("updated_at"),
            "created_at": s.get("created_at"),
        }
        for s in all_sessions
        if s.get("is_archived")
    ]
    return {
        "device_key": device_key,
        "session": agent_service.normalize_legacy_session_turns(active) if active else None,
        "archived_sessions": archived[:20],
        "experiments": db.list_experiments(device_key),
    }


@app.post("/api/v1/devices/{device_key}/agent/message")
def post_device_advisor_message_endpoint(device_key: str, req: schemas.DeviceAgentMessageRequest):
    rep = db.get_report_by_id(req.report_id)
    if not rep:
        raise HTTPException(status_code=404, detail="Report not found.")
    return StreamingResponse(
        agent_service.start_or_continue_device_advisor_stream(
            device_key=device_key,
            report_id=req.report_id,
            scope=req.scope,
            custom_start=req.custom_start,
            custom_end=req.custom_end,
            message=req.message,
            action_preset=req.action_preset,
            request_new_report=req.request_new_report,
            tool_policy_overrides=req.tool_policy_overrides,
            agent_provider=req.agent_provider,
            agent_model=req.agent_model,
            compactor_provider=req.compactor_provider,
            compactor_model=req.compactor_model,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@app.put("/api/v1/agent/sessions/{session_id}/focus")
def update_agent_session_focus_endpoint(session_id: int, req: schemas.AgentFocusUpdateRequest):
    try:
        return agent_service.switch_session_focus(
            session_id=session_id,
            report_id=req.report_id,
            scope=req.scope,
            custom_start=req.custom_start,
            custom_end=req.custom_end,
        )
    except ValueError as e:
        msg = str(e)
        code = 404 if "not found" in msg.lower() else 400
        raise HTTPException(status_code=code, detail=msg)


@app.post("/api/v1/devices/{device_key}/agent/new-thread")
def archive_device_advisor_thread_endpoint(device_key: str):
    count = db.archive_device_agent_sessions(device_key)
    return {"device_key": device_key, "archived_count": count}


@app.get("/api/v1/devices/{device_key}/experiments")
def list_device_experiments_endpoint(device_key: str, status: Optional[str] = None):
    return {"device_key": device_key, "experiments": db.list_experiments(device_key, status=status)}


@app.post("/api/v1/devices/{device_key}/experiments")
def create_device_experiment_endpoint(device_key: str, req: schemas.ExperimentCreateRequest):
    return db.create_experiment(
        device_key=device_key,
        title=req.title,
        hypothesis=req.hypothesis,
        action_taken=req.action_taken or "",
        target_metrics=req.target_metrics,
        baseline_report_id=req.baseline_report_id,
        status=req.status,
    )


@app.put("/api/v1/experiments/{experiment_id}")
def update_experiment_endpoint(experiment_id: int, req: schemas.ExperimentUpdateRequest):
    existing = db.get_experiment(experiment_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Experiment not found.")
    return db.update_experiment(
        experiment_id,
        title=req.title,
        hypothesis=req.hypothesis,
        action_taken=req.action_taken,
        target_metrics=req.target_metrics,
        status=req.status,
        verdict_report_id=req.verdict_report_id,
        verdict_summary=req.verdict_summary,
    )


@app.delete("/api/v1/experiments/{experiment_id}")
def delete_experiment_endpoint(experiment_id: int):
    if not db.delete_experiment(experiment_id):
        raise HTTPException(status_code=404, detail="Experiment not found.")
    return {"deleted": True, "id": experiment_id}


@app.get("/api/v1/devices/{device_key}/known-packages")
def get_device_known_packages(device_key: str):
    """Collect unique package names & friendly labels observed in reports/profiles for a device."""
    pkg_map: Dict[str, str] = {}

    def _register(pkg_name: Optional[str], friendly_name: Optional[str] = None):
        p = (pkg_name or "").strip()
        if not p or "." not in p or p.startswith("UID "):
            return
        lbl = (friendly_name or "").strip()
        if not lbl or lbl == p:
            lbl = parser.COMMON_APP_LABELS.get(p) or parser.get_friendly_label(p)
        if p not in pkg_map or (pkg_map[p] == p and lbl != p):
            pkg_map[p] = lbl

    # 1. Inspect recent reports for this device
    meta_rows = db.get_all_reports_summary(device_key=device_key)
    for m in meta_rows[:12]:
        rep = db.get_report_by_id(m["id"])
        if not rep:
            continue
        st = rep.get("structured_telemetry") or {}
        for app in st.get("apps") or []:
            _register(app.get("package"), app.get("friendly"))
        cfg = rep.get("config_snapshot") or {}
        appops = cfg.get("appops") or {}
        for lst in appops.values():
            if isinstance(lst, list):
                for p in lst:
                    _register(p)
        for p in cfg.get("doze_user_wl") or []:
            _register(p)
        sb = cfg.get("standby_buckets") or {}
        if isinstance(sb, dict):
            for p in sb.keys():
                _register(p)

    # 2. Inspect device profiles for this device
    for prof_meta in db.get_all_device_profiles(device_key=device_key)[:4]:
        prof = db.get_device_profile(prof_meta["id"])
        if not prof:
            continue
        parsed = prof.get("parsed_data") or {}
        for p in parsed.get("packages_enabled") or []:
            _register(p)
        appops = parsed.get("appops") or {}
        if isinstance(appops, dict):
            for lst in appops.values():
                if isinstance(lst, list):
                    for p in lst:
                        _register(p)

    protected_set = {p.lower() for p in agent_brain.get_protected_packages(device_key)}
    items = [
        {
            "package": pkg,
            "friendly": friendly,
            "is_protected": pkg.lower() in protected_set,
        }
        for pkg, friendly in pkg_map.items()
    ]
    items.sort(key=lambda x: (0 if x["is_protected"] else 1, x["friendly"].lower(), x["package"].lower()))
    return {"device_key": device_key, "packages": items}


@app.get("/api/v1/adb/status", dependencies=[Depends(auth.require_admin)])
def get_adb_status_endpoint(ping: bool = False, log_status: bool = False):
    return adb_service.get_adb_status(ping=ping, log_status=log_status)


@app.post("/api/v1/adb/config", dependencies=[Depends(auth.require_admin)])
def update_adb_config_endpoint(req: schemas.AdbConfigRequest):
    try:
        return adb_service.set_adb_config(req.connection_mode, host_socket=req.host_socket)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/v1/adb/logs/clear", dependencies=[Depends(auth.require_admin)])
def clear_adb_logs_endpoint():
    adb_service.clear_adb_logs()
    return {"cleared": True}


@app.post("/api/v1/adb/pair", dependencies=[Depends(auth.require_admin)])
def pair_adb_device_endpoint(req: schemas.AdbPairRequest):
    try:
        return adb_service.pair_device(req.host_port, req.pairing_code)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/v1/adb/connect", dependencies=[Depends(auth.require_admin)])
def connect_adb_device_endpoint(req: schemas.AdbConnectRequest):
    try:
        return adb_service.connect_device(req.host_port, device_key=req.device_key)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/v1/adb/discover", dependencies=[Depends(auth.require_admin)])
def discover_adb_devices_endpoint(req: Optional[schemas.AdbDiscoverRequest] = None):
    try:
        return adb_service.discover_and_connect(
            timeout=req.timeout if req else 2.5,
            device_key=req.device_key if req else None,
            auto_connect=req.auto_connect if req else True,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/v1/adb/disconnect", dependencies=[Depends(auth.require_admin)])
def disconnect_adb_device_endpoint(req: Optional[schemas.AdbDisconnectRequest] = None):
    try:
        return adb_service.disconnect_device(req.host_port if req else None)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/v1/adb/capture-profile", response_model=schemas.DeviceProfileDetail, dependencies=[Depends(auth.require_admin)])
def capture_live_adb_profile_endpoint(req: Optional[schemas.AdbCaptureProfileRequest] = None):
    try:
        prof = adb_service.capture_live_device_profile(
            device_key=req.device_key if req else None,
            serial=req.serial if req else None,
            profile_name=req.profile_name if req else None,
        )
        return _format_device_profile_detail(prof)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/v1/adb/test", dependencies=[Depends(auth.require_admin)])
def test_adb_connection_endpoint(req: Optional[schemas.AdbTestRequest] = None):
    try:
        return adb_service.test_device_connection(
            device_key=req.device_key if req else None,
            serial=req.serial if req else None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/v1/adb/capture-bugreport", dependencies=[Depends(auth.require_admin)])
def capture_adb_bugreport_endpoint(req: Optional[schemas.AdbCaptureBugreportRequest] = None):
    try:
        return adb_service.capture_bugreport_from_device(
            device_key=req.device_key if req else None,
            serial=req.serial if req else None,
            custom_name=req.custom_name if req else None,
            description=req.description if req else None,
            auto_diagnose=bool(req.auto_diagnose) if req else False,
        )
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/v1/adb/capture-bugreport/start", dependencies=[Depends(auth.require_admin)])
def start_adb_bugreport_capture_endpoint(req: Optional[schemas.AdbCaptureBugreportRequest] = None):
    try:
        return adb_service.start_bugreport_capture_job(
            device_key=req.device_key if req else None,
            serial=req.serial if req else None,
            custom_name=req.custom_name if req else None,
            description=req.description if req else None,
            auto_diagnose=bool(req.auto_diagnose) if req else False,
        )
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# --- Static Files & SPA Catch-All Route ---

static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.isdir(static_dir):
    app.mount("/assets", StaticFiles(directory=os.path.join(static_dir, "assets")), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        file_path = os.path.join(static_dir, full_path)
        if full_path and os.path.isfile(file_path):
            return FileResponse(file_path)
        return FileResponse(
            os.path.join(static_dir, "index.html"),
            headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
        )






