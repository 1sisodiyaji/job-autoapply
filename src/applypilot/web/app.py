"""FastAPI application for the ApplyPilot web UI."""

from __future__ import annotations

import logging
import shutil
import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from applypilot.config import ensure_dirs, get_tier, load_env, auto_apply_enabled, APP_DIR, TAILORED_DIR
from applypilot.database import (
    clear_all_jobs,
    count_auto_apply_queue,
    get_jobs_by_stage,
    get_stats,
    init_db,
    is_job_applied,
    _attach_resume_pdf,
)
from applypilot.web import io
from applypilot.web.logs import clear_logs, get_logs, install_web_logging

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
REACT_APP_DIR = STATIC_DIR / "app"

# Background task state (in-memory only; pipeline data stays in core files/DB)
_state_lock = threading.Lock()
_pipeline_state: dict[str, Any] = {
    "running": False,
    "stages": [],
    "error": None,
    "elapsed": None,
    "current_stage": None,
}
_apply_state: dict[str, Any] = {
    "running": False,
    "mode": None,
    "url": None,
    "total": 0,
    "error": None,
    "success": None,
}


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class ProfilePayload(BaseModel):
    profile: dict[str, Any]


class SearchesPayload(BaseModel):
    searches: dict[str, Any]


class SettingsPayload(BaseModel):
    values: dict[str, str]


class ResumeTextPayload(BaseModel):
    content: str


class PipelineRunPayload(BaseModel):
    stages: list[str] = Field(default_factory=lambda: ["all"])
    min_score: int = 7
    workers: int = 1
    validation: str = "normal"
    dry_run: bool = False


class ApplyPayload(BaseModel):
    url: str
    min_score: int = 7
    dry_run: bool = False
    model: str = ""


class ApplyAllPayload(BaseModel):
    min_score: int = 7
    dry_run: bool = False
    model: str = ""
    workers: int = 1


class RolePayload(BaseModel):
    role: str


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

def create_app() -> FastAPI:
    """Build and return the FastAPI application."""
    app = FastAPI(title="ApplyPilot", version="0.3.0")

    @app.on_event("startup")
    def _startup() -> None:
        load_env()
        ensure_dirs()
        init_db()
        install_web_logging()
        from applypilot.roles import ensure_role_profiles
        ensure_role_profiles()
        from applypilot.scheduler import start_scheduler
        start_scheduler()

    @app.on_event("shutdown")
    def _shutdown() -> None:
        from applypilot.scheduler import stop_scheduler
        stop_scheduler()

    # --- Static pages ---

    def _spa_index() -> FileResponse:
        react_index = REACT_APP_DIR / "index.html"
        if react_index.is_file():
            return FileResponse(react_index)
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/", response_class=HTMLResponse)
    @app.get("/jobs", response_class=HTMLResponse)
    @app.get("/setup", response_class=HTMLResponse)
    @app.get("/jobspy", response_class=HTMLResponse)
    def page_spa() -> FileResponse:
        return _spa_index()

    @app.get("/api/jobspy/schema")
    def api_jobspy_schema() -> dict[str, Any]:
        """Document scrape_jobs parameters exposed in the JobSpy provider UI."""
        from applypilot.discovery.jobspy import default_jobspy_config

        return {
            "boards": ["indeed", "linkedin", "glassdoor", "zip_recruiter", "google"],
            "job_types": ["fulltime", "parttime", "internship", "contract", "temporary"],
            "description_formats": ["markdown", "html"],
            "defaults": default_jobspy_config(),
            "scrape_params": [
                {"key": "site_name", "source": "boards", "type": "list", "desc": "Job boards to scrape"},
                {"key": "search_term", "source": "queries", "type": "string", "desc": "Search keywords per query"},
                {"key": "location", "source": "locations", "type": "string", "desc": "Geographic location per search"},
                {"key": "results_wanted", "source": "defaults.results_per_site", "type": "int", "desc": "Max results per board per query"},
                {"key": "hours_old", "source": "defaults.hours_old", "type": "int", "desc": "Only jobs posted within N hours"},
                {"key": "distance", "source": "defaults.distance", "type": "int", "desc": "Search radius in miles (Indeed)"},
                {"key": "job_type", "source": "defaults.job_type", "type": "enum", "desc": "Employment type filter"},
                {"key": "easy_apply", "source": "defaults.easy_apply", "type": "bool", "desc": "LinkedIn Easy Apply only"},
                {"key": "is_remote", "source": "locations.remote", "type": "bool", "desc": "Remote-only filter per location"},
                {"key": "country_indeed", "source": "defaults.country_indeed", "type": "string", "desc": "Indeed country code"},
                {"key": "proxies", "source": "proxy / jobspy.proxy", "type": "string", "desc": "HTTP proxy host:port or host:port:user:pass"},
                {"key": "description_format", "source": "jobspy.description_format", "type": "enum", "desc": "Job description output format"},
                {"key": "linkedin_fetch_description", "source": "jobspy.linkedin_fetch_description", "type": "bool", "desc": "Fetch full LinkedIn descriptions"},
                {"key": "linkedin_company_ids", "source": "jobspy.linkedin_company_ids", "type": "list[int]", "desc": "Limit LinkedIn to company IDs"},
                {"key": "google_search_term", "source": "jobspy.google_search_term", "type": "string", "desc": "Override term for Google Jobs board"},
                {"key": "offset", "source": "jobspy.offset", "type": "int", "desc": "Pagination offset for results"},
                {"key": "enforce_annual_salary", "source": "jobspy.enforce_annual_salary", "type": "bool", "desc": "Normalize salary to annual"},
                {"key": "verbose", "source": "jobspy.verbose", "type": "int", "desc": "JobSpy log verbosity (0–2)"},
                {"key": "user_agent", "source": "jobspy.user_agent", "type": "string", "desc": "Custom HTTP user agent"},
                {"key": "ca_cert", "source": "jobspy.ca_cert", "type": "string", "desc": "Path to custom CA certificate"},
            ],
        }

    # --- Profile (file I/O) ---

    @app.get("/api/role")
    def api_get_role() -> dict[str, Any]:
        from applypilot.roles import get_role_state
        return get_role_state()

    @app.post("/api/role")
    def api_set_role(payload: RolePayload) -> dict[str, Any]:
        from applypilot.roles import activate_role
        try:
            return activate_role(payload.role)
        except FileNotFoundError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    @app.get("/api/profile")
    def api_get_profile() -> dict[str, Any]:
        from applypilot.config import PROFILE_PATH

        profile = io.read_profile()
        if profile.get("personal", {}).get("password"):
            profile["personal"]["password"] = "***"
        return {"profile": profile, "path": str(PROFILE_PATH)}

    @app.post("/api/profile")
    def api_save_profile(payload: ProfilePayload) -> dict[str, str]:
        profile = payload.profile
        existing = io.read_profile()
        new_pw = profile.get("personal", {}).get("password", "")
        if not new_pw or new_pw == "***":
            if existing.get("personal", {}).get("password"):
                profile.setdefault("personal", {})["password"] = existing["personal"]["password"]
        path = io.write_profile(profile)
        return {"status": "saved", "path": str(path)}

    # --- Resume (file I/O) ---

    @app.get("/api/resume")
    def api_resume_status() -> dict[str, Any]:
        return io.resume_status()

    @app.get("/api/resume/content")
    def api_resume_content() -> dict[str, str]:
        from applypilot.config import RESUME_PATH
        if not RESUME_PATH.exists():
            return {"content": ""}
        return {"content": RESUME_PATH.read_text(encoding="utf-8", errors="replace")}

    @app.post("/api/resume/text")
    def api_save_resume_text(payload: ResumeTextPayload) -> dict[str, str]:
        path = io.save_resume_text(payload.content)
        return {"status": "saved", "path": str(path)}

    @app.post("/api/resume/upload")
    async def api_upload_resume(file: UploadFile = File(...)) -> dict[str, str]:
        content = await file.read()
        try:
            path = io.save_resume_file(file.filename or "resume.txt", content)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"status": "saved", "path": str(path), "filename": file.filename or ""}

    # --- Searches (file I/O) ---

    @app.get("/api/searches")
    def api_get_searches() -> dict[str, Any]:
        return {"searches": io.read_searches(), "path": str(io.SEARCH_CONFIG_PATH)}

    @app.post("/api/searches")
    def api_save_searches(payload: SearchesPayload) -> dict[str, str]:
        path = io.write_searches(payload.searches)
        return {"status": "saved", "path": str(path)}

    # --- Settings / .env (file I/O) ---

    @app.get("/api/settings")
    def api_get_settings() -> dict[str, Any]:
        return io.read_settings(mask_secrets=True)

    @app.post("/api/settings")
    def api_save_settings(payload: SettingsPayload) -> dict[str, Any]:
        path = io.write_settings(payload.values)
        load_env()
        from applypilot.llm import reset_client

        deferred = not reset_client()
        result: dict[str, Any] = {"status": "saved", "path": str(path)}
        if deferred:
            result["llm_reset_deferred"] = True
            result["note"] = "Settings saved; LLM will reload after the current pipeline finishes."
        return result

    @app.get("/api/llm/status")
    def api_llm_status() -> dict[str, Any]:
        """Check which LLM is active and whether the local Docker model is reachable."""
        import httpx
        from applypilot.llm import get_provider_info, reset_client
        from applypilot.pipeline_guard import is_pipeline_active

        load_env()
        if not is_pipeline_active():
            reset_client()
        info = get_provider_info()
        result: dict[str, Any] = {
            "active": info,
            "local_llm": {"reachable": False, "models": []},
        }

        if info["provider"] in ("local", "docker-model", "ollama"):
            try:
                resp = httpx.get(f"{info['base_url']}/models", timeout=5.0)
                resp.raise_for_status()
                data = resp.json()
                models = [m.get("id") for m in data.get("data", [])]
                result["local_llm"]["reachable"] = True
                result["local_llm"]["models"] = models
                configured = info["model"]
                result["local_llm"]["model_ready"] = any(
                    configured in m or m.endswith(configured.split("/")[-1])
                    for m in models
                )
            except Exception as e:
                result["local_llm"]["error"] = str(e)

        return result

    # --- Jobs (read from core storage; no new DB) ---

    @app.get("/api/stats")
    def api_stats() -> dict[str, Any]:
        from applypilot.scoring.base_resume import use_base_resume

        stats = get_stats()
        stats["use_base_resume"] = use_base_resume()
        stats["cv_assigned"] = stats["tailored"]
        stats["ready_to_apply"] = stats.get("ready_to_apply", 0)
        stats["applied"] = stats.get("applied", 0)
        stats["skipped"] = stats.get("skipped", 0)
        stats["pending_action"] = max(
            0,
            stats["total"] - stats["applied"] - stats["skipped"],
        )
        if use_base_resume():
            stats["pdf_ready"] = 0
        else:
            tailored = get_jobs_by_stage(stage="tailored", limit=0)
            stats["pdf_ready"] = sum(
                1 for j in tailored if _attach_resume_pdf(j).get("tailored_resume_pdf")
            )
        stats["auto_apply_enabled"] = auto_apply_enabled()
        return stats

    @app.get("/api/features")
    def api_features() -> dict[str, Any]:
        from applypilot.config import (
            autopilot_enabled,
            autopilot_restart_when_done,
            report_email_enabled,
            report_email_recipients,
            report_email_to,
            schedule_clear_before_run,
            schedule_enabled,
            schedule_interval_hours,
            schedule_min_score,
            scheduled_pipeline_stages,
            smtp_config_status,
        )
        from applypilot.scheduler import get_schedule_status

        from applypilot.scoring.base_resume import use_base_resume

        smtp = smtp_config_status()
        return {
            "auto_apply_enabled": auto_apply_enabled(),
            "email_report_enabled": report_email_enabled(),
            "report_email_to": smtp.get("report_to") or report_email_to(),
            "report_email_recipients": report_email_recipients(),
            "smtp_configured": smtp.get("configured", False),
            "smtp_status": smtp,
            "use_base_resume": use_base_resume(),
            "autopilot": {
                "enabled": autopilot_enabled(),
                "restart_when_done": autopilot_restart_when_done(),
            },
            "schedule": {
                **get_schedule_status(),
                "configured_enabled": schedule_enabled(),
                "interval_hours": schedule_interval_hours(),
                "stages": scheduled_pipeline_stages(),
                "clear_before_run": schedule_clear_before_run(),
                "min_score": schedule_min_score(),
            },
        }

    @app.get("/api/jobs")
    def api_jobs(
        stage: str = Query("scored", description="Pipeline stage filter"),
        min_score: int | None = Query(None),
        limit: int = Query(100, ge=1, le=500),
    ) -> dict[str, Any]:
        jobs = get_jobs_by_stage(stage=stage, min_score=min_score, limit=limit)
        return {"jobs": jobs, "count": len(jobs), "stage": stage}

    @app.get("/api/jobs/resume-pdf")
    def api_jobs_resume_pdf(url: str = Query(..., description="Job URL from database")) -> FileResponse:
        """Download/view tailored resume PDF for a job."""
        from applypilot.database import get_connection

        conn = get_connection()
        row = conn.execute(
            "SELECT tailored_resume_path FROM jobs WHERE url = ? OR application_url = ? LIMIT 1",
            (url, url),
        ).fetchone()
        if not row or not row["tailored_resume_path"]:
            raise HTTPException(status_code=404, detail="No tailored resume for this job")

        job = _attach_resume_pdf({"tailored_resume_path": row["tailored_resume_path"]})
        pdf_raw = job.get("tailored_resume_pdf")
        if not pdf_raw:
            raise HTTPException(status_code=404, detail="PDF not generated yet — run tailor + pdf stage")

        pdf_path = Path(pdf_raw).resolve()
        allowed_roots = (APP_DIR.resolve(), TAILORED_DIR.resolve())
        if not any(str(pdf_path).startswith(str(root)) for root in allowed_roots):
            raise HTTPException(status_code=403, detail="Invalid resume path")

        return FileResponse(pdf_path, media_type="application/pdf", filename=pdf_path.name)

    @app.get("/api/jobs/ready")
    def api_jobs_ready(limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
        jobs = get_jobs_by_stage(stage="pending_apply", limit=limit)
        return {"jobs": jobs, "count": len(jobs)}

    @app.get("/api/jobs/recent")
    def api_jobs_recent(limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
        """Recently discovered jobs with links for the dashboard table."""
        from applypilot.database import get_connection

        conn = get_connection()
        rows = conn.execute(
            """
            SELECT url, title, site, location, fit_score, discovered_at,
                   application_url, apply_status, tailored_resume_path
            FROM jobs
            ORDER BY discovered_at DESC NULLS LAST
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        jobs = [dict(zip(r.keys(), r)) for r in rows] if rows else []
        jobs = [_attach_resume_pdf(j) for j in jobs]
        return {"jobs": jobs, "count": len(jobs)}

    @app.get("/api/logs")
    def api_logs(
        limit: int = Query(200, ge=1, le=1000),
        level: str | None = Query(None),
    ) -> dict[str, Any]:
        lines = get_logs(limit=limit, level=level)
        return {"logs": lines, "count": len(lines)}

    @app.post("/api/logs/clear")
    def api_logs_clear() -> dict[str, str]:
        clear_logs()
        return {"status": "cleared"}

    # --- Health / tier ---

    @app.get("/api/health")
    def api_health() -> dict[str, Any]:
        from applypilot.config import (
            ENV_PATH,
            PROFILE_PATH,
            RESUME_PATH,
            SEARCH_CONFIG_PATH,
            get_chrome_path,
            resolve_apply_model,
        )

        checks: list[dict[str, str]] = []

        checks.append({
            "name": "profile.json",
            "status": "ok" if PROFILE_PATH.exists() else "missing",
            "note": str(PROFILE_PATH),
        })
        checks.append({
            "name": "resume.txt",
            "status": "ok" if RESUME_PATH.exists() else "missing",
            "note": str(RESUME_PATH),
        })
        checks.append({
            "name": "searches.yaml",
            "status": "ok" if SEARCH_CONFIG_PATH.exists() else "warn",
            "note": str(SEARCH_CONFIG_PATH),
        })
        checks.append({
            "name": ".env",
            "status": "ok" if ENV_PATH.exists() else "warn",
            "note": str(ENV_PATH),
        })

        try:
            import jobspy  # noqa: F401
            checks.append({"name": "python-jobspy", "status": "ok", "note": "installed"})
        except ImportError:
            checks.append({"name": "python-jobspy", "status": "warn", "note": "not installed"})

        from applypilot.llm import get_provider_info

        try:
            info = get_provider_info()
            llm_ok = True
            if info["provider"] == "docker-model":
                llm_note = f"Docker Model Runner — {info['model']} @ {info['base_url']}"
            elif info["provider"] == "ollama":
                llm_note = f"Ollama — {info['model']} @ {info['base_url']}"
            elif info["provider"] == "local":
                llm_note = f"Local LLM — {info['model']} @ {info['base_url']}"
            elif info["provider"] == "gemini":
                llm_note = f"Gemini — {info['model']}"
            elif info["provider"] == "openai":
                llm_note = f"OpenAI — {info['model']}"
            else:
                llm_note = f"{info['provider']} — {info['model']} @ {info['base_url']}"
        except RuntimeError as e:
            llm_ok = False
            llm_note = str(e)

        checks.append({
            "name": "LLM provider",
            "status": "ok" if llm_ok else "missing",
            "note": llm_note,
        })

        from applypilot.config import apply_engine

        npx = shutil.which("npx")
        if apply_engine() == "mcp":
            checks.append({
                "name": "Playwright MCP (npx)",
                "status": "ok" if npx else "missing",
                "note": npx or "Install Node.js (APPLY_ENGINE=mcp)",
            })
        else:
            try:
                import browser_use  # noqa: F401
                checks.append({"name": "browser-use", "status": "ok", "note": "auto-apply engine"})
            except ImportError:
                checks.append({"name": "browser-use", "status": "missing", "note": "pip install -e ."})

        try:
            apply_model = resolve_apply_model("")
            checks.append({
                "name": "Auto-apply LLM",
                "status": "ok" if llm_ok else "missing",
                "note": f"{apply_model} via {llm_note}" if llm_ok else llm_note,
            })
        except Exception:
            pass

        try:
            chrome = get_chrome_path()
            checks.append({"name": "Chrome", "status": "ok", "note": chrome})
        except FileNotFoundError:
            checks.append({
                "name": "Chrome",
                "status": "warn" if apply_engine() != "mcp" else "missing",
                "note": "optional for browser-use" if apply_engine() != "mcp" else "needed for auto-apply",
            })

        tier = get_tier()
        return {"tier": tier, "checks": checks, "resume": io.resume_status()}

    # --- Pipeline (calls existing core; runs in background thread) ---

    @app.get("/api/pipeline/status")
    def api_pipeline_status() -> dict[str, Any]:
        from applypilot.pipeline_guard import is_pipeline_active, pipeline_holder

        with _state_lock:
            out = dict(_pipeline_state)
        out["any_pipeline_active"] = is_pipeline_active()
        out["pipeline_holder"] = pipeline_holder()
        return out

    @app.post("/api/pipeline/run")
    def api_pipeline_run(payload: PipelineRunPayload) -> dict[str, str]:
        from applypilot.pipeline_guard import pipeline_holder, release_pipeline, try_acquire_pipeline

        with _state_lock:
            if _pipeline_state["running"]:
                raise HTTPException(status_code=409, detail="Pipeline already running")

        if not try_acquire_pipeline("web"):
            holder = pipeline_holder() or "scheduled"
            raise HTTPException(
                status_code=409,
                detail=f"Pipeline already running ({holder}) — wait for it to finish.",
            )

        def _run() -> None:
            with _state_lock:
                _pipeline_state["running"] = True
                _pipeline_state["error"] = None
                _pipeline_state["stages"] = []
                _pipeline_state["elapsed"] = None
                _pipeline_state["current_stage"] = "starting"

            try:
                from applypilot.pipeline import run_pipeline

                result = run_pipeline(
                    stages=payload.stages,
                    min_score=payload.min_score,
                    dry_run=payload.dry_run,
                    stream=False,
                    workers=payload.workers,
                    validation_mode=payload.validation,
                )
                with _state_lock:
                    _pipeline_state["stages"] = result.get("stages", [])
                    _pipeline_state["elapsed"] = result.get("elapsed")
                    if result.get("errors"):
                        _pipeline_state["error"] = str(result["errors"])
            except Exception as e:
                log.exception("Pipeline failed")
                with _state_lock:
                    _pipeline_state["error"] = str(e)
            finally:
                with _state_lock:
                    _pipeline_state["running"] = False
                release_pipeline("web")

        threading.Thread(target=_run, daemon=True, name="web-pipeline").start()
        return {"status": "started"}

    @app.get("/api/schedule/status")
    def api_schedule_status() -> dict[str, Any]:
        from applypilot.scheduler import get_schedule_status
        from applypilot.config import (
            schedule_clear_before_run,
            schedule_enabled,
            schedule_interval_hours,
            schedule_min_score,
            scheduled_pipeline_stages,
        )

        return {
            **get_schedule_status(),
            "configured_enabled": schedule_enabled(),
            "interval_hours": schedule_interval_hours(),
            "stages": scheduled_pipeline_stages(),
            "clear_before_run": schedule_clear_before_run(),
            "min_score": schedule_min_score(),
        }

    @app.post("/api/schedule/run-now")
    def api_schedule_run_now() -> dict[str, str]:
        from applypilot.pipeline_guard import is_pipeline_active, pipeline_holder
        from applypilot.scheduler import run_scheduled_pipeline_now

        with _state_lock:
            if _pipeline_state["running"]:
                raise HTTPException(status_code=409, detail="Manual pipeline already running")
        if is_pipeline_active():
            holder = pipeline_holder() or "unknown"
            raise HTTPException(
                status_code=409,
                detail=f"Pipeline already running ({holder}) — wait for it to finish.",
            )
        run_scheduled_pipeline_now()
        return {"status": "started"}

    @app.post("/api/jobs/clear")
    def api_clear_jobs() -> dict[str, Any]:
        removed = clear_all_jobs()
        return {"status": "ok", "removed": removed}

    # --- Apply (calls existing core for a single job) ---

    @app.get("/api/apply/status")
    def api_apply_status() -> dict[str, Any]:
        with _state_lock:
            return dict(_apply_state)

    @app.get("/api/apply/queue")
    def api_apply_queue(min_score: int = Query(7, ge=1, le=10)) -> dict[str, int]:
        """How many jobs are waiting for auto-apply (excludes already applied)."""
        return {"count": count_auto_apply_queue(min_score=min_score), "min_score": min_score}

    @app.post("/api/apply")
    def api_apply_job(payload: ApplyPayload) -> dict[str, str]:
        if is_job_applied(payload.url):
            raise HTTPException(status_code=409, detail="Job already applied — skipped")

        with _state_lock:
            if _apply_state["running"]:
                raise HTTPException(status_code=409, detail="Apply already running")

        def _run_apply() -> None:
            with _state_lock:
                _apply_state["running"] = True
                _apply_state["mode"] = "single"
                _apply_state["url"] = payload.url
                _apply_state["total"] = 1
                _apply_state["error"] = None
                _apply_state["success"] = None

            try:
                from applypilot.apply.launcher import main as apply_main

                apply_main(
                    limit=1,
                    target_url=payload.url,
                    min_score=payload.min_score,
                    dry_run=payload.dry_run,
                    model=payload.model,
                    workers=1,
                )
                with _state_lock:
                    _apply_state["success"] = True
            except Exception as e:
                log.exception("Apply failed for %s", payload.url)
                with _state_lock:
                    _apply_state["error"] = str(e)
                    _apply_state["success"] = False
            finally:
                with _state_lock:
                    _apply_state["running"] = False
                    _apply_state["mode"] = None

        threading.Thread(target=_run_apply, daemon=True, name="web-apply").start()
        return {"status": "started", "url": payload.url}

    @app.post("/api/apply/all")
    def api_apply_all(payload: ApplyAllPayload) -> dict[str, Any]:
        """Auto-apply to every eligible job in the DB (no re-scrape)."""
        queue_count = count_auto_apply_queue(min_score=payload.min_score)
        if queue_count == 0:
            raise HTTPException(
                status_code=404,
                detail="No jobs ready for auto-apply (need tailored resume + not yet applied)",
            )

        with _state_lock:
            if _apply_state["running"]:
                raise HTTPException(status_code=409, detail="Apply already running")

        def _run_apply_all() -> None:
            with _state_lock:
                _apply_state["running"] = True
                _apply_state["mode"] = "all"
                _apply_state["url"] = None
                _apply_state["total"] = queue_count
                _apply_state["error"] = None
                _apply_state["success"] = None

            try:
                from applypilot.apply.launcher import main as apply_main

                apply_main(
                    limit=queue_count,
                    target_url=None,
                    min_score=payload.min_score,
                    dry_run=payload.dry_run,
                    model=payload.model,
                    workers=max(1, min(payload.workers, 4)),
                )
                with _state_lock:
                    _apply_state["success"] = True
            except Exception as e:
                log.exception("Apply-all failed")
                with _state_lock:
                    _apply_state["error"] = str(e)
                    _apply_state["success"] = False
            finally:
                with _state_lock:
                    _apply_state["running"] = False
                    _apply_state["mode"] = None

        threading.Thread(target=_run_apply_all, daemon=True, name="web-apply-all").start()
        return {"status": "started", "count": queue_count}

    @app.post("/api/jobs/assign-base-resume")
    def api_assign_base_resume(min_score: int = Query(7, ge=1, le=10)) -> dict[str, Any]:
        """Use your saved CV for all eligible jobs — no AI tailoring."""
        from applypilot.scoring.base_resume import assign_base_resume

        try:
            result = assign_base_resume(min_score=min_score)
            return {"status": "ok", **result}
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e

    @app.get("/api/resume/mode")
    def api_resume_mode() -> dict[str, Any]:
        from applypilot.scoring.base_resume import use_base_resume

        return {"use_base_resume": use_base_resume()}

    @app.get("/api/report/preview")
    def api_report_preview(min_score: int = Query(7, ge=1, le=10)) -> dict[str, Any]:
        from applypilot.report.email import fetch_ranked_jobs, _tailor_label

        jobs = fetch_ranked_jobs(min_score=min_score, limit=100)
        return {
            "jobs": [
                {
                    "title": j.get("title"),
                    "site": j.get("site"),
                    "fit_score": j.get("fit_score"),
                    "tailored": _tailor_label(j),
                    "url": j.get("application_url") or j.get("url"),
                    "has_pdf": bool(j.get("tailored_resume_pdf")),
                }
                for j in jobs
            ],
            "count": len(jobs),
            "min_score": min_score,
        }

    @app.get("/api/email/status")
    def api_email_status() -> dict[str, Any]:
        from applypilot.config import load_env, report_email_enabled, smtp_config_status

        load_env()
        return {
            "enabled": report_email_enabled(),
            **smtp_config_status(),
        }

    @app.post("/api/report/send")
    def api_report_send(min_score: int = Query(7, ge=1, le=10)) -> dict[str, Any]:
        from applypilot.config import load_env
        from applypilot.report.email import send_job_report_email

        load_env()
        try:
            return send_job_report_email(min_score=min_score)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        except Exception as e:
            log.exception("Report email failed")
            raise HTTPException(status_code=500, detail=str(e)) from e

    @app.post("/api/jobs/mark-skipped")
    def api_mark_skipped(url: str = Query(...), reason: str = Query("not applying")) -> dict[str, str]:
        from applypilot.apply.launcher import mark_job
        mark_job(url, "skipped", reason=reason)
        return {"status": "skipped", "url": url}

    @app.post("/api/jobs/mark-applied")
    def api_mark_applied(url: str = Query(...)) -> dict[str, str]:
        from applypilot.apply.launcher import mark_job
        mark_job(url, "applied")
        return {"status": "applied", "url": url}

    @app.post("/api/jobs/mark-failed")
    def api_mark_failed(url: str = Query(...), reason: str = Query("manual")) -> dict[str, str]:
        from applypilot.apply.launcher import mark_job
        mark_job(url, "failed", reason=reason)
        return {"status": "failed", "url": url}

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
