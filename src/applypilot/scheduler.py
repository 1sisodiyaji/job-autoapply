"""Background pipeline scheduler (runs while web server is up)."""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any

from applypilot.config import (
    load_env,
    schedule_clear_before_run,
    schedule_enabled,
    schedule_interval_hours,
    schedule_min_score,
    scheduled_pipeline_stages,
)

from applypilot.pipeline_guard import release_pipeline, try_acquire_pipeline

log = logging.getLogger(__name__)

_lock = threading.Lock()
_state: dict[str, Any] = {
    "enabled": False,
    "interval_hours": 5.0,
    "running": False,
    "last_run_at": None,
    "last_status": None,
    "last_error": None,
    "last_elapsed": None,
    "next_run_at": None,
    "run_count": 0,
}
_stop = threading.Event()
_thread: threading.Thread | None = None


def get_schedule_status() -> dict[str, Any]:
    with _lock:
        return dict(_state)


def _set_state(**kwargs: Any) -> None:
    with _lock:
        _state.update(kwargs)


def _run_scheduled_pipeline() -> None:
    if not try_acquire_pipeline("scheduled"):
        log.info("Scheduled pipeline skipped — previous run still active")
        _set_state(last_status="skipped_busy")
        return

    load_env()
    stages = scheduled_pipeline_stages()
    min_score = schedule_min_score()
    started = datetime.now(timezone.utc).isoformat()
    _set_state(running=True, last_run_at=started, last_error=None)

    try:
        from applypilot.config import ensure_dirs
        from applypilot.database import clear_all_jobs, init_db
        from applypilot.pipeline import run_pipeline

        ensure_dirs()
        init_db()

        if schedule_clear_before_run():
            removed = clear_all_jobs()
            log.info("Scheduled run: cleared %d job(s) from DB", removed)

        result = run_pipeline(
            stages=stages,
            min_score=min_score,
            stream=False,
            workers=1,
            validation_mode="lenient",
        )
        errors = result.get("errors") or {}
        status = "ok" if not errors else "partial"
        with _lock:
            _state["run_count"] = _state.get("run_count", 0) + 1
            run_count = _state["run_count"]
        _set_state(
            last_status=status,
            last_elapsed=result.get("elapsed"),
            last_error=str(errors) if errors else None,
            run_count=run_count,
        )
        log.info("Scheduled pipeline finished (%s) in %.1fs", status, result.get("elapsed") or 0)
    except Exception as e:
        log.exception("Scheduled pipeline failed")
        _set_state(last_status="error", last_error=str(e))
    finally:
        _set_state(running=False)
        release_pipeline("scheduled")


def _scheduler_loop() -> None:
    interval_sec = schedule_interval_hours() * 3600
    log.info(
        "Pipeline scheduler started — every %.1f h, stages: %s",
        schedule_interval_hours(),
        ", ".join(scheduled_pipeline_stages()),
    )

    while not _stop.is_set():
        next_at = time.time() + interval_sec
        _set_state(next_run_at=datetime.fromtimestamp(next_at, tz=timezone.utc).isoformat())

        if _stop.wait(timeout=interval_sec):
            break

        if schedule_enabled():
            _run_scheduled_pipeline()

    log.info("Pipeline scheduler stopped")


def start_scheduler() -> None:
    """Start background scheduler thread (no-op if disabled)."""
    global _thread
    load_env()

    if not schedule_enabled():
        _set_state(enabled=False)
        log.info("Pipeline scheduler disabled (SCHEDULE_ENABLED=0)")
        return

    _stop.clear()
    _set_state(
        enabled=True,
        interval_hours=schedule_interval_hours(),
    )

    if _thread and _thread.is_alive():
        return

    _thread = threading.Thread(target=_scheduler_loop, daemon=True, name="pipeline-scheduler")
    _thread.start()
    log.info("Running initial scheduled pipeline")
    run_scheduled_pipeline_now()


def stop_scheduler() -> None:
    _stop.set()


def run_scheduled_pipeline_now() -> None:
    """Trigger one scheduled pipeline run immediately (background thread)."""
    threading.Thread(
        target=_run_scheduled_pipeline,
        daemon=True,
        name="pipeline-scheduler-now",
    ).start()
