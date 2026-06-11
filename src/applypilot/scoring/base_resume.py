"""Assign the user's base resume to jobs — skip AI tailoring."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone

from applypilot.config import RESUME_PATH, RESUME_PDF_PATH, ensure_dirs
from applypilot.database import get_connection

log = logging.getLogger(__name__)


def use_base_resume() -> bool:
    """True when USE_BASE_RESUME=1/true/yes in environment."""
    return os.environ.get("USE_BASE_RESUME", "").strip().lower() in ("1", "true", "yes", "on")


def get_base_resume_path() -> str:
    """Return path to resume.txt (required for auto-apply text prompts)."""
    ensure_dirs()
    if RESUME_PATH.exists():
        return str(RESUME_PATH)
    if RESUME_PDF_PATH.exists():
        return str(RESUME_PDF_PATH)
    raise FileNotFoundError(
        f"No resume found. Add resume.txt to ~/.applypilot/ (or upload via Setup)."
    )


def assign_base_resume(min_score: int = 7, limit: int = 0) -> dict:
    """Point eligible jobs at the user's CV instead of AI-tailored resumes.

    Args:
        min_score: Minimum fit_score to assign resume for.
        limit: Max jobs to update (0 = all eligible).

    Returns:
        Dict with assigned count and elapsed time.
    """
    import time

    resume_path = get_base_resume_path()
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()

    query = """
        SELECT url, title, fit_score FROM jobs
        WHERE fit_score >= ?
          AND applied_at IS NULL
          AND full_description IS NOT NULL
          AND (tailored_resume_path IS NULL OR tailored_resume_path = '')
        ORDER BY fit_score DESC, discovered_at DESC
    """
    params: list = [min_score]
    if limit > 0:
        query += " LIMIT ?"
        params.append(limit)

    rows = conn.execute(query, params).fetchall()
    if not rows:
        log.info("No jobs need base resume assignment (score >= %d).", min_score)
        return {"assigned": 0, "elapsed": 0.0}

    t0 = time.time()
    for row in rows:
        conn.execute(
            "UPDATE jobs SET tailored_resume_path=?, tailored_at=? WHERE url=?",
            (resume_path, now, row["url"]),
        )
        log.info("Assigned base resume: [%s] %s", row["fit_score"], row["title"][:50])

    conn.commit()
    elapsed = time.time() - t0
    log.info(
        "Base resume assigned to %d job(s) in %.1fs (path: %s)",
        len(rows), elapsed, resume_path,
    )
    return {"assigned": len(rows), "elapsed": elapsed, "path": resume_path}
