"""Full autopilot cycle: fetch → score → tailor → PDF → apply → repeat."""

from __future__ import annotations

import logging
import time
from typing import Any

from applypilot.config import (
    auto_apply_enabled,
    autopilot_cooldown_seconds,
    autopilot_enabled,
    autopilot_restart_when_done,
    ensure_dirs,
    get_tier,
    load_env,
    schedule_clear_before_run,
    schedule_min_score,
    scheduled_pipeline_stages,
)
from applypilot.database import clear_all_jobs, count_auto_apply_queue, init_db
from applypilot.pipeline_guard import release_pipeline, try_acquire_pipeline

log = logging.getLogger(__name__)


def run_autopilot_cycle(holder: str = "autopilot") -> dict[str, Any]:
    """Run one full cycle: pipeline stages then auto-apply all ready jobs.

    1. Optionally clear DB (fresh job fetch)
    2. discover → enrich → score → tailor → pdf
    3. Auto-apply every ready job (tailored resume + apply URL)
    """
    load_env()
    ensure_dirs()
    init_db()

    if not try_acquire_pipeline(holder):
        log.info("Autopilot cycle skipped — pipeline/apply already running")
        return {"status": "skipped_busy"}

    summary: dict[str, Any] = {"status": "ok", "holder": holder}
    try:
        if schedule_clear_before_run():
            removed = clear_all_jobs()
            summary["cleared_jobs"] = removed
            log.info("Autopilot: cleared %d job(s) for fresh fetch", removed)

        from applypilot.pipeline import run_pipeline

        stages = scheduled_pipeline_stages()
        min_score = schedule_min_score()
        log.info("Autopilot pipeline: %s (min_score=%d)", ", ".join(stages), min_score)

        pipeline_result = run_pipeline(
            stages=stages,
            min_score=min_score,
            stream=False,
            workers=1,
            validation_mode="lenient",
        )
        summary["pipeline"] = pipeline_result

        queue = count_auto_apply_queue(min_score=min_score)
        summary["ready_to_apply"] = queue

        if queue and auto_apply_enabled() and get_tier() >= 3:
            log.info("Autopilot: applying to %d ready job(s)", queue)
            from applypilot.apply.launcher import main as apply_main

            apply_main(
                limit=queue,
                min_score=min_score,
                dry_run=False,
                model="",
                workers=1,
            )
            summary["apply_ran"] = True
        else:
            summary["apply_ran"] = False
            if queue and not auto_apply_enabled():
                log.info("Autopilot: %d ready but auto-apply disabled", queue)
            elif queue:
                log.info("Autopilot: %d ready but Tier 3 not available", queue)
            else:
                log.info("Autopilot: no jobs ready to apply after pipeline")

        errors = pipeline_result.get("errors") or {}
        if errors:
            summary["status"] = "partial"
        return summary
    except Exception as e:
        log.exception("Autopilot cycle failed")
        summary["status"] = "error"
        summary["error"] = str(e)
        return summary
    finally:
        release_pipeline(holder)


def run_autopilot_loop(stop_event) -> None:
    """Repeat full cycles until stop_event is set."""
    log.info("Autopilot loop started (restart_when_done=%s)", autopilot_restart_when_done())
    while not stop_event.is_set():
        result = run_autopilot_cycle(holder="autopilot-loop")
        log.info("Autopilot cycle finished: %s", result.get("status"))

        if not autopilot_restart_when_done():
            break

        cooldown = autopilot_cooldown_seconds()
        log.info("Autopilot: next cycle in %ds", cooldown)
        if stop_event.wait(timeout=cooldown):
            break

    log.info("Autopilot loop stopped")
