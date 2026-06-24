"""ApplyPilot database layer: schema, migrations, stats, and connection helpers.

Single source of truth for the jobs table schema. All columns from every
pipeline stage are created up front so any stage can run independently
without migration ordering issues.
"""

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from applypilot.config import DB_PATH

# Thread-local connection storage — each thread gets its own connection
# (required for SQLite thread safety with parallel workers)
_local = threading.local()


def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Get a thread-local cached SQLite connection with WAL mode enabled.

    Each thread gets its own connection (required for SQLite thread safety).
    Connections are cached and reused within the same thread.

    Args:
        db_path: Override the default DB_PATH. Useful for testing.

    Returns:
        sqlite3.Connection configured with WAL mode and row factory.
    """
    path = str(db_path or DB_PATH)

    if not hasattr(_local, 'connections'):
        _local.connections = {}

    conn = _local.connections.get(path)
    if conn is not None:
        try:
            conn.execute("SELECT 1")
            return conn
        except sqlite3.ProgrammingError:
            pass

    conn = sqlite3.connect(path, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=10000")
    conn.row_factory = sqlite3.Row
    _local.connections[path] = conn
    return conn


def close_connection(db_path: Path | str | None = None) -> None:
    """Close the cached connection for the current thread."""
    path = str(db_path or DB_PATH)
    if hasattr(_local, 'connections'):
        conn = _local.connections.pop(path, None)
        if conn is not None:
            conn.close()


def init_db(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Create the full jobs table with all columns from every pipeline stage.

    This is idempotent -- safe to call on every startup. Uses CREATE TABLE IF NOT EXISTS
    so it won't destroy existing data.

    Schema columns by stage:
      - Discovery:  url, title, salary, description, location, site, strategy, discovered_at
      - Enrichment: full_description, application_url, detail_scraped_at, detail_error
      - Scoring:    fit_score, score_reasoning, scored_at
      - Tailoring:  tailored_resume_path, tailored_at, tailor_attempts
      - Cover:      cover_letter_path, cover_letter_at, cover_attempts
      - Apply:      applied_at, apply_status, apply_error, apply_attempts,
                   agent_id, last_attempted_at, apply_duration_ms, apply_task_id,
                   verification_confidence

    Args:
        db_path: Override the default DB_PATH.

    Returns:
        sqlite3.Connection with the schema initialized.
    """
    path = db_path or DB_PATH

    # Ensure parent directory exists
    Path(path).parent.mkdir(parents=True, exist_ok=True)

    conn = get_connection(path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS jobs (
            -- Discovery stage (smart_extract / job_search)
            url                   TEXT PRIMARY KEY,
            title                 TEXT,
            salary                TEXT,
            description           TEXT,
            location              TEXT,
            site                  TEXT,
            strategy              TEXT,
            discovered_at         TEXT,

            -- Enrichment stage (detail_scraper)
            full_description      TEXT,
            application_url       TEXT,
            detail_scraped_at     TEXT,
            detail_error          TEXT,

            -- Scoring stage (job_scorer)
            fit_score             INTEGER,
            score_reasoning       TEXT,
            scored_at             TEXT,

            -- Tailoring stage (resume tailor)
            tailored_resume_path  TEXT,
            tailored_at           TEXT,
            tailor_attempts       INTEGER DEFAULT 0,

            -- Cover letter stage
            cover_letter_path     TEXT,
            cover_letter_at       TEXT,
            cover_attempts        INTEGER DEFAULT 0,

            -- Application stage
            applied_at            TEXT,
            apply_status          TEXT,
            apply_error           TEXT,
            apply_attempts        INTEGER DEFAULT 0,
            agent_id              TEXT,
            last_attempted_at     TEXT,
            apply_duration_ms     INTEGER,
            apply_task_id         TEXT,
            verification_confidence TEXT
        )
    """)
    conn.commit()

    # Run migrations for any columns added after initial schema
    ensure_columns(conn)

    # Backfill legacy rows without a role tag
    conn.execute(
        "UPDATE jobs SET search_role = 'backend' WHERE search_role IS NULL OR search_role = ''"
    )
    conn.commit()

    return conn


# Complete column registry: column_name -> SQL type with optional default.
# This is the single source of truth. Adding a column here is all that's needed
# for it to appear in both new databases and migrated ones.
_ALL_COLUMNS: dict[str, str] = {
    # Discovery
    "url": "TEXT PRIMARY KEY",
    "title": "TEXT",
    "salary": "TEXT",
    "description": "TEXT",
    "location": "TEXT",
    "site": "TEXT",
    "strategy": "TEXT",
    "discovered_at": "TEXT",
    # Enrichment
    "full_description": "TEXT",
    "application_url": "TEXT",
    "detail_scraped_at": "TEXT",
    "detail_error": "TEXT",
    # Scoring
    "fit_score": "INTEGER",
    "score_reasoning": "TEXT",
    "scored_at": "TEXT",
    # Tailoring
    "tailored_resume_path": "TEXT",
    "tailored_at": "TEXT",
    "tailor_attempts": "INTEGER DEFAULT 0",
    # Cover letter
    "cover_letter_path": "TEXT",
    "cover_letter_at": "TEXT",
    "cover_attempts": "INTEGER DEFAULT 0",
    # Application
    "applied_at": "TEXT",
    "apply_status": "TEXT",
    "apply_error": "TEXT",
    "apply_attempts": "INTEGER DEFAULT 0",
    "agent_id": "TEXT",
    "last_attempted_at": "TEXT",
    "apply_duration_ms": "INTEGER",
    "apply_task_id": "TEXT",
    "verification_confidence": "TEXT",
    "search_role": "TEXT",
}


def ensure_columns(conn: sqlite3.Connection | None = None) -> list[str]:
    """Add any missing columns to the jobs table (forward migration).

    Reads the current table schema via PRAGMA table_info and compares against
    the full column registry. Any missing columns are added with ALTER TABLE.

    This makes it safe to upgrade the database from any previous version --
    columns are only added, never removed or renamed.

    Args:
        conn: Database connection. Uses get_connection() if None.

    Returns:
        List of column names that were added (empty if schema was already current).
    """
    if conn is None:
        conn = get_connection()

    existing = {row[1] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}
    added = []

    for col, dtype in _ALL_COLUMNS.items():
        if col not in existing:
            # PRIMARY KEY columns can't be added via ALTER TABLE, but url
            # is always created with the table itself so this is safe
            if "PRIMARY KEY" in dtype:
                continue
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {col} {dtype}")
            added.append(col)

    if added:
        conn.commit()

    return added


def _role_clause(extra_params: list | None = None) -> tuple[str, list]:
    """SQL AND clause restricting rows to the active search role."""
    from applypilot.roles import sql_role_filter
    sql, params = sql_role_filter()
    if extra_params is not None:
        extra_params.extend(params)
        return f" AND {sql}", extra_params
    return f" AND {sql}", params


def get_stats(conn: sqlite3.Connection | None = None) -> dict:
    """Return job counts by pipeline stage.

    Provides a snapshot of how many jobs are at each stage, useful for
    dashboard display and pipeline progress tracking.

    Args:
        conn: Database connection. Uses get_connection() if None.

    Returns:
        Dictionary with keys:
            total, by_site, pending_detail, with_description,
            scored, unscored, tailored, untailored_eligible,
            with_cover_letter, applied, score_distribution
    """
    if conn is None:
        conn = get_connection()

    role_and, role_params = _role_clause()
    stats: dict = {}

    # Total jobs (active role only)
    stats["total"] = conn.execute(
        f"SELECT COUNT(*) FROM jobs WHERE 1=1{role_and}", role_params
    ).fetchone()[0]

    # By site breakdown
    rows = conn.execute(
        f"SELECT site, COUNT(*) as cnt FROM jobs WHERE 1=1{role_and} GROUP BY site ORDER BY cnt DESC",
        role_params,
    ).fetchall()
    stats["by_site"] = [(row[0], row[1]) for row in rows]

    def _count(where: str) -> int:
        return conn.execute(f"SELECT COUNT(*) FROM jobs WHERE {where}{role_and}", role_params).fetchone()[0]

    stats["pending_detail"] = _count("detail_scraped_at IS NULL")
    stats["with_description"] = _count("full_description IS NOT NULL")
    stats["detail_errors"] = _count("detail_error IS NOT NULL")
    stats["scored"] = _count("fit_score IS NOT NULL")
    stats["unscored"] = _count("full_description IS NOT NULL AND fit_score IS NULL")

    dist_rows = conn.execute(
        f"SELECT fit_score, COUNT(*) as cnt FROM jobs "
        f"WHERE fit_score IS NOT NULL{role_and} "
        f"GROUP BY fit_score ORDER BY fit_score DESC",
        role_params,
    ).fetchall()
    stats["score_distribution"] = [(row[0], row[1]) for row in dist_rows]

    stats["tailored"] = _count("tailored_resume_path IS NOT NULL")
    stats["untailored_eligible"] = _count(
        "fit_score >= 7 AND full_description IS NOT NULL AND tailored_resume_path IS NULL"
    )
    stats["tailor_exhausted"] = _count(
        "COALESCE(tailor_attempts, 0) >= 5 AND tailored_resume_path IS NULL"
    )
    stats["with_cover_letter"] = _count("cover_letter_path IS NOT NULL")
    stats["cover_exhausted"] = _count(
        "COALESCE(cover_attempts, 0) >= 5 AND (cover_letter_path IS NULL OR cover_letter_path = '')"
    )
    stats["applied"] = _count("applied_at IS NOT NULL")
    stats["apply_errors"] = _count("apply_error IS NOT NULL")
    stats["ready_to_apply"] = _count(
        "tailored_resume_path IS NOT NULL AND applied_at IS NULL "
        "AND application_url IS NOT NULL "
        "AND (apply_status IS NULL OR apply_status = 'failed')"
    )
    stats["skipped"] = _count("apply_status = 'skipped'")

    from applypilot.roles import active_role
    stats["active_role"] = active_role()

    return stats


def is_job_applied(url: str, conn: sqlite3.Connection | None = None) -> bool:
    """Return True if the job has already been applied (manual or auto)."""
    if conn is None:
        conn = get_connection()
    row = conn.execute(
        "SELECT applied_at, apply_status FROM jobs WHERE url = ?",
        (url,),
    ).fetchone()
    if not row:
        return False
    return row["applied_at"] is not None or row["apply_status"] == "applied"


def count_auto_apply_queue(min_score: int = 7, conn: sqlite3.Connection | None = None) -> int:
    """Count jobs eligible for auto-apply (matches launcher queue rules)."""
    if conn is None:
        conn = get_connection()
    return conn.execute(
        "SELECT COUNT(*) FROM jobs "
        "WHERE tailored_resume_path IS NOT NULL "
        "AND applied_at IS NULL "
        "AND (apply_status IS NULL OR apply_status = 'failed') "
        "AND (apply_attempts IS NULL OR apply_attempts < 3) "
        "AND fit_score >= ? "
        "AND application_url IS NOT NULL",
        (min_score,),
    ).fetchone()[0]


def store_jobs(conn: sqlite3.Connection, jobs: list[dict],
               site: str, strategy: str, search_role: str | None = None) -> tuple[int, int]:
    """Store discovered jobs, skipping duplicates by URL.

    Args:
        conn: Database connection.
        jobs: List of job dicts with keys: url, title, salary, description, location.
        site: Source site name (e.g. "RemoteOK", "Dice").
        strategy: Extraction strategy used (e.g. "json_ld", "api_response", "css_selectors").

    Returns:
        Tuple of (new_count, duplicate_count).
    """
    now = datetime.now(timezone.utc).isoformat()
    new = 0
    existing = 0

    if search_role is None:
        from applypilot.roles import active_role
        search_role = active_role()

    for job in jobs:
        url = job.get("url")
        if not url:
            continue
        try:
            conn.execute(
                "INSERT INTO jobs (url, title, salary, description, location, site, strategy, discovered_at, search_role) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (url, job.get("title"), job.get("salary"), job.get("description"),
                 job.get("location"), site, strategy, now, search_role),
            )
            new += 1
        except sqlite3.IntegrityError:
            existing += 1

    conn.commit()
    return new, existing


def get_jobs_by_stage(conn: sqlite3.Connection | None = None,
                      stage: str = "discovered",
                      min_score: int | None = None,
                      limit: int = 100) -> list[dict]:
    """Fetch jobs filtered by pipeline stage.

    Args:
        conn: Database connection. Uses get_connection() if None.
        stage: One of "discovered", "enriched", "scored", "tailored", "applied".
        min_score: Minimum fit_score filter (only relevant for scored+ stages).
        limit: Maximum number of rows to return.

    Returns:
        List of job dicts.
    """
    if conn is None:
        conn = get_connection()

    from applypilot.roles import sql_role_filter
    role_sql, role_params = sql_role_filter()

    conditions = {
        "discovered": "1=1",
        "all": "1=1",
        "pending_detail": "detail_scraped_at IS NULL",
        "enriched": "full_description IS NOT NULL",
        "pending_score": "full_description IS NOT NULL AND fit_score IS NULL",
        "scored": "fit_score IS NOT NULL",
        "pending_tailor": (
            "fit_score >= ? AND full_description IS NOT NULL "
            "AND tailored_resume_path IS NULL AND COALESCE(tailor_attempts, 0) < 5"
        ),
        "tailored": "tailored_resume_path IS NOT NULL",
        "pending_apply": (
            "tailored_resume_path IS NOT NULL AND applied_at IS NULL "
            "AND application_url IS NOT NULL "
            "AND (apply_status IS NULL OR apply_status = 'failed')"
        ),
        "applied": "applied_at IS NOT NULL",
        "skipped": "apply_status = 'skipped'",
    }

    where = conditions.get(stage, "1=1")
    params: list = []

    if "?" in where:
        params.append(min_score if min_score is not None else 7)

    where = f"({where}) AND {role_sql}"
    params.extend(role_params)

    if min_score is not None and "fit_score" not in conditions.get(stage, "") and stage in ("scored", "tailored", "applied", "skipped"):
        where += " AND fit_score >= ?"
        params.append(min_score)

    query = f"SELECT * FROM jobs WHERE {where} ORDER BY fit_score DESC NULLS LAST, discovered_at DESC"
    if limit > 0:
        query += " LIMIT ?"
        params.append(limit)

    rows = conn.execute(query, params).fetchall()

    # Convert sqlite3.Row objects to dicts
    if rows:
        columns = rows[0].keys()
        jobs = [dict(zip(columns, row)) for row in rows]
        return [_attach_resume_pdf(j) for j in jobs]
    return []


def _attach_resume_pdf(job: dict) -> dict:
    """Add tailored_resume_pdf path if a PDF exists beside the tailored resume."""
    raw = job.get("tailored_resume_path")
    if not raw:
        job["tailored_resume_pdf"] = None
        return job
    p = Path(raw)
    pdf = p.with_suffix(".pdf") if p.suffix.lower() == ".txt" else p
    job["tailored_resume_pdf"] = str(pdf) if pdf.is_file() else None
    return job


def clear_all_jobs(conn: sqlite3.Connection | None = None) -> int:
    """Delete every job row. Returns number of rows removed."""
    if conn is None:
        conn = get_connection()
    count = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    conn.execute("DELETE FROM jobs")
    conn.commit()
    return count
