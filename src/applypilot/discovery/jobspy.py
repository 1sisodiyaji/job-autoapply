"""JobSpy-based job discovery: searches Indeed, LinkedIn, Glassdoor, ZipRecruiter.

Uses python-jobspy to scrape multiple job boards, deduplicates results,
parses salary ranges, and stores everything in the ApplyPilot database.

Search queries, locations, and filtering rules are loaded from the user's
search configuration YAML (searches.yaml) rather than being hardcoded.
"""

import logging
import re
import sqlite3
import time
from datetime import datetime, timezone

from jobspy import scrape_jobs

from applypilot import config
from applypilot.database import get_connection, init_db, store_jobs

log = logging.getLogger(__name__)


# -- Proxy parsing -----------------------------------------------------------

def parse_proxy(proxy_str: str) -> dict:
    """Parse host:port:user:pass into components."""
    parts = proxy_str.split(":")
    if len(parts) == 4:
        host, port, user, passwd = parts
        return {
            "host": host,
            "port": port,
            "user": user,
            "pass": passwd,
            "jobspy": f"{user}:{passwd}@{host}:{port}",
            "playwright": {
                "server": f"http://{host}:{port}",
                "username": user,
                "password": passwd,
            },
        }
    elif len(parts) == 2:
        host, port = parts
        return {
            "host": host,
            "port": port,
            "user": None,
            "pass": None,
            "jobspy": f"{host}:{port}",
            "playwright": {"server": f"http://{host}:{port}"},
        }
    else:
        raise ValueError(
            f"Proxy format not recognized: {proxy_str}. "
            f"Expected: host:port:user:pass or host:port"
        )


# -- Retry wrapper -----------------------------------------------------------

def _scrape_with_retry(kwargs: dict, max_retries: int = 2, backoff: float = 5.0):
    """Call scrape_jobs with retry on transient failures."""
    for attempt in range(max_retries + 1):
        try:
            return scrape_jobs(**kwargs)
        except Exception as e:
            err = str(e).lower()
            transient = any(k in err for k in ("timeout", "429", "proxy", "connection", "reset", "refused"))
            if transient and attempt < max_retries:
                wait = backoff * (attempt + 1)
                log.warning("Retry %d/%d in %.0fs: %s", attempt + 1, max_retries, wait, e)
                time.sleep(wait)
            else:
                raise


# -- Location filtering ------------------------------------------------------

def _load_location_config(search_cfg: dict) -> tuple[list[str], list[str]]:
    """Extract accept/reject location lists from search config."""
    loc_block = search_cfg.get("location", {})
    accept = search_cfg.get("location_accept") or loc_block.get("accept_patterns", [])
    reject = search_cfg.get("location_reject_non_remote") or loc_block.get("reject_patterns", [])
    return accept, reject


def _get_boards(search_cfg: dict) -> list[str]:
    """Job boards to search (boards or sites key in YAML)."""
    boards = search_cfg.get("boards") or search_cfg.get("sites")
    if boards:
        return list(boards)
    return ["indeed", "linkedin", "zip_recruiter"]


def _get_jobspy_config(search_cfg: dict) -> dict:
    """Provider-specific options from searches.yaml jobspy block."""
    return search_cfg.get("jobspy") or {}


def _apply_jobspy_options(kwargs: dict, search_cfg: dict, sites: list[str]) -> None:
    """Merge optional jobspy.* settings into scrape_jobs kwargs."""
    opts = _get_jobspy_config(search_cfg)

    if opts.get("description_format"):
        kwargs["description_format"] = str(opts["description_format"])

    verbose = opts.get("verbose")
    if verbose is not None:
        kwargs["verbose"] = int(verbose)

    if opts.get("offset") is not None:
        kwargs["offset"] = int(opts["offset"])

    if opts.get("enforce_annual_salary"):
        kwargs["enforce_annual_salary"] = True

    if opts.get("user_agent"):
        kwargs["user_agent"] = str(opts["user_agent"])

    if opts.get("ca_cert"):
        kwargs["ca_cert"] = str(opts["ca_cert"])

    google_term = opts.get("google_search_term")
    if google_term and "google" in sites:
        kwargs["google_search_term"] = str(google_term)

    li_ids = opts.get("linkedin_company_ids")
    if li_ids and "linkedin" in sites:
        kwargs["linkedin_company_ids"] = [int(x) for x in li_ids]

    li_fetch = opts.get("linkedin_fetch_description")
    if li_fetch is not None and "linkedin" in sites:
        kwargs["linkedin_fetch_description"] = bool(li_fetch)
    elif "linkedin" in sites and "linkedin_fetch_description" not in kwargs:
        kwargs["linkedin_fetch_description"] = True


def default_jobspy_config() -> dict:
    """Default JobSpy provider options for new configs / UI."""
    return {
        "description_format": "markdown",
        "linkedin_fetch_description": True,
        "linkedin_company_ids": [],
        "google_search_term": "",
        "offset": 0,
        "enforce_annual_salary": False,
        "verbose": 0,
        "user_agent": "",
        "ca_cert": "",
        "max_retries": 2,
        "backoff_seconds": 5.0,
    }


def _get_user_experience_years(search_cfg: dict) -> int | None:
    """Experience years from filters block or profile.json."""
    filt = search_cfg.get("filters", {})
    if filt.get("experience_years") is not None:
        try:
            return int(filt["experience_years"])
        except (TypeError, ValueError):
            pass
    try:
        profile = config.load_profile()
        raw = profile.get("experience", {}).get("years_of_experience_total")
        return int(raw) if raw not in (None, "") else None
    except (FileNotFoundError, TypeError, ValueError):
        return None


def _title_excluded(title: str | None, exclude: list[str]) -> bool:
    if not title or not exclude:
        return False
    t = title.lower()
    return any(ex.lower().strip() in t for ex in exclude if ex)


def _title_must_contain(title: str | None, required: list[str]) -> bool:
    if not required:
        return True
    if not title:
        return False
    t = title.lower()
    return any(r.lower().strip() in t for r in required if r)


def _experience_filter_ok(
    title: str | None,
    description: str | None,
    user_years: int | None,
    search_cfg: dict,
) -> bool:
    """Filter jobs by seniority and stated years-of-experience requirements."""
    if not user_years:
        return True

    filters = search_cfg.get("filters", {})
    title_l = (title or "").lower()
    text = f"{title_l} {description or ''}".lower()

    if filters.get("skip_senior_titles", True) and user_years < 5:
        senior_kw = filters.get("senior_keywords") or [
            "senior ", "staff ", "principal ", "sr. ", "lead engineer",
            "engineering lead", "architect ", "director ",
        ]
        if any(kw.lower() in title_l for kw in senior_kw):
            return False

    max_required = filters.get("max_years_required")
    if max_required is not None:
        cap = int(max_required)
    else:
        cap = user_years + int(filters.get("experience_slack_years", 2))

    for m in re.finditer(
        r"(\d+)\+?\s*(?:years?|yrs?)(?:\s+of)?\s+(?:of\s+)?experience",
        text,
    ):
        if int(m.group(1)) > cap:
            return False

    return True


def _apply_job_filters(df, search_cfg: dict) -> tuple[object, int]:
    """Filter JobSpy DataFrame before storing. Returns (df, filtered_count)."""
    if df is None or len(df) == 0:
        return df, 0

    before = len(df)
    filters = search_cfg.get("filters", {})
    exclude = filters.get("exclude_titles") or search_cfg.get("exclude_titles") or []
    must_contain = filters.get("title_must_contain") or []
    user_years = _get_user_experience_years(search_cfg)

    def _row_ok(row) -> bool:
        title = str(row.get("title", "")) if str(row.get("title", "")) != "nan" else ""
        desc = str(row.get("description", "")) if str(row.get("description", "")) != "nan" else ""
        if _title_excluded(title, exclude):
            return False
        if not _title_must_contain(title, must_contain):
            return False
        if not _experience_filter_ok(title, desc, user_years, search_cfg):
            return False
        return True

    df = df[df.apply(_row_ok, axis=1)]
    return df, before - len(df)


def _location_ok(location: str | None, accept: list[str], reject: list[str]) -> bool:
    """Check if a job location passes the user's location filter.

    Remote jobs are always accepted. Non-remote jobs must match an accept
    pattern and not match a reject pattern.
    """
    if not location:
        return True  # unknown location -- keep it, let scorer decide

    loc = location.lower()

    # Remote jobs always OK
    if any(r in loc for r in ("remote", "anywhere", "work from home", "wfh", "distributed")):
        return True

    # Reject non-remote matches
    for r in reject:
        if r.lower() in loc:
            return False

    # Accept matches
    for a in accept:
        if a.lower() in loc:
            return True

    # No match -- reject unknown
    return False


# -- DB storage (JobSpy DataFrame -> SQLite) ---------------------------------

def store_jobspy_results(conn: sqlite3.Connection, df, source_label: str) -> tuple[int, int]:
    """Store JobSpy DataFrame results into the DB. Returns (new, existing)."""
    from applypilot.roles import active_role

    now = datetime.now(timezone.utc).isoformat()
    search_role = active_role()
    new = 0
    existing = 0

    for _, row in df.iterrows():
        url = str(row.get("job_url", ""))
        if not url or url == "nan":
            continue

        title = str(row.get("title", "")) if str(row.get("title", "")) != "nan" else None
        company = str(row.get("company", "")) if str(row.get("company", "")) != "nan" else None
        location_str = str(row.get("location", "")) if str(row.get("location", "")) != "nan" else None

        # Build salary string from min/max
        salary = None
        min_amt = row.get("min_amount")
        max_amt = row.get("max_amount")
        interval = str(row.get("interval", "")) if str(row.get("interval", "")) != "nan" else ""
        currency = str(row.get("currency", "")) if str(row.get("currency", "")) != "nan" else ""
        if min_amt and str(min_amt) != "nan":
            if max_amt and str(max_amt) != "nan":
                salary = f"{currency}{int(float(min_amt)):,}-{currency}{int(float(max_amt)):,}"
            else:
                salary = f"{currency}{int(float(min_amt)):,}"
            if interval:
                salary += f"/{interval}"

        description = str(row.get("description", "")) if str(row.get("description", "")) != "nan" else None
        site_name = str(row.get("site", source_label))
        is_remote = row.get("is_remote", False)

        site_label = f"{site_name}"
        if is_remote:
            location_str = f"{location_str} (Remote)" if location_str else "Remote"

        strategy = "jobspy"

        # If JobSpy gave us a full description, promote it directly
        full_description = None
        detail_scraped_at = None
        if description and len(description) > 200:
            full_description = description
            detail_scraped_at = now

        # Extract apply URL if JobSpy provided it
        apply_url = str(row.get("job_url_direct", "")) if str(row.get("job_url_direct", "")) != "nan" else None

        try:
            conn.execute(
                "INSERT INTO jobs (url, title, salary, description, location, site, strategy, discovered_at, "
                "full_description, application_url, detail_scraped_at, search_role) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (url, title, salary, description, location_str, site_label, strategy, now,
                 full_description, apply_url, detail_scraped_at, search_role),
            )
            new += 1
        except sqlite3.IntegrityError:
            existing += 1

    conn.commit()
    return new, existing


# -- Single search execution -------------------------------------------------

def _run_one_search(
    search: dict,
    sites: list[str],
    results_per_site: int,
    hours_old: int,
    proxy_config: dict | None,
    defaults: dict,
    max_retries: int,
    backoff: float,
    accept_locs: list[str],
    reject_locs: list[str],
    glassdoor_map: dict,
    search_cfg: dict | None = None,
) -> dict:
    """Run a single search query and store results in DB."""
    s = search
    label = f"\"{s['query']}\" in {s['location']} {'(remote)' if s.get('remote') else ''}"
    if "tier" in s:
        label += f" [tier {s['tier']}]"

    # Split sites: Glassdoor needs simplified location, others use original
    gd_location = glassdoor_map.get(s["location"], s["location"].split(",")[0])
    has_glassdoor = "glassdoor" in sites
    other_sites = [si for si in sites if si != "glassdoor"]

    all_dfs = []

    distance = defaults.get("distance")
    job_type = defaults.get("job_type") or search.get("job_type")
    easy_apply = defaults.get("easy_apply")
    country = defaults.get("country_indeed") or (
        search_cfg.get("country", "usa") if search_cfg else "usa"
    )
    if isinstance(country, str) and country.upper() in ("USA", "US"):
        country = "usa"

    # Run non-Glassdoor sites with original location
    if other_sites:
        kwargs = {
            "site_name": other_sites,
            "search_term": s["query"],
            "location": s["location"],
            "results_wanted": results_per_site,
            "hours_old": hours_old,
            "description_format": "markdown",
            "country_indeed": country,
            "verbose": 0,
        }
        if distance is not None:
            kwargs["distance"] = int(distance)
        if job_type:
            kwargs["job_type"] = str(job_type).lower()
        if easy_apply is not None and "linkedin" in other_sites:
            kwargs["easy_apply"] = bool(easy_apply)
        if s.get("remote"):
            kwargs["is_remote"] = True
        if proxy_config:
            kwargs["proxies"] = [proxy_config["jobspy"]]
        _apply_jobspy_options(kwargs, search_cfg or {}, other_sites)
        try:
            df = _scrape_with_retry(kwargs, max_retries=max_retries, backoff=backoff)
            all_dfs.append(df)
        except Exception as e:
            log.error("[%s] (non-gd): %s", label, e)

    # Run Glassdoor separately with simplified location
    if has_glassdoor:
        gd_kwargs = {
            "site_name": ["glassdoor"],
            "search_term": s["query"],
            "location": gd_location,
            "results_wanted": results_per_site,
            "hours_old": hours_old,
            "description_format": "markdown",
            "country_indeed": country,
            "verbose": 0,
        }
        if distance is not None:
            gd_kwargs["distance"] = int(distance)
        if job_type:
            gd_kwargs["job_type"] = str(job_type).lower()
        if s.get("remote"):
            gd_kwargs["is_remote"] = True
        if proxy_config:
            gd_kwargs["proxies"] = [proxy_config["jobspy"]]
        _apply_jobspy_options(gd_kwargs, search_cfg or {}, ["glassdoor"])
        try:
            gd_df = _scrape_with_retry(gd_kwargs, max_retries=max_retries, backoff=backoff)
            all_dfs.append(gd_df)
        except Exception as e:
            log.error("[%s] (glassdoor): %s", label, e)

    if not all_dfs:
        log.error("[%s]: all sites failed", label)
        return {"new": 0, "existing": 0, "errors": 1, "filtered": 0, "total": 0, "label": label}

    import pandas as pd
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)
        df = pd.concat(all_dfs, ignore_index=True) if len(all_dfs) > 1 else all_dfs[0]

    if len(df) == 0:
        log.info("[%s] 0 results", label)
        return {"new": 0, "existing": 0, "errors": 0, "filtered": 0, "total": 0, "label": label}

    # Filter by location before storing
    before = len(df)
    df = df[df.apply(lambda row: _location_ok(
        str(row.get("location", "")) if str(row.get("location", "")) != "nan" else None,
        accept_locs, reject_locs,
    ), axis=1)]
    loc_filtered = before - len(df)

    cfg = search_cfg or {}
    df, rule_filtered = _apply_job_filters(df, cfg)
    filtered = loc_filtered + rule_filtered

    conn = get_connection()
    new, existing = store_jobspy_results(conn, df, s["query"])

    msg = f"[{label}] {before} results -> {new} new, {existing} dupes"
    if loc_filtered:
        msg += f", {loc_filtered} filtered (location)"
    if rule_filtered:
        msg += f", {rule_filtered} filtered (title/experience)"
    log.info(msg)

    return {"new": new, "existing": existing, "errors": 0, "filtered": filtered, "total": before, "label": label}


# -- Single query search -----------------------------------------------------

def search_jobs(
    query: str,
    location: str,
    sites: list[str] | None = None,
    remote_only: bool = False,
    results_per_site: int = 50,
    hours_old: int = 72,
    proxy: str | None = None,
    country_indeed: str = "usa",
) -> dict:
    """Run a single job search via JobSpy and store results in DB."""
    if sites is None:
        sites = ["indeed", "linkedin", "zip_recruiter"]

    proxy_config = parse_proxy(proxy) if proxy else None

    log.info("Search: \"%s\" in %s | sites=%s | remote=%s", query, location, sites, remote_only)

    kwargs = {
        "site_name": sites,
        "search_term": query,
        "location": location,
        "results_wanted": results_per_site,
        "hours_old": hours_old,
        "description_format": "markdown",
        "country_indeed": country_indeed,
        "verbose": 2,
    }

    if remote_only:
        kwargs["is_remote"] = True

    if proxy_config:
        kwargs["proxies"] = [proxy_config["jobspy"]]

    if "linkedin" in sites:
        kwargs["linkedin_fetch_description"] = True

    try:
        df = scrape_jobs(**kwargs)
    except Exception as e:
        log.error("JobSpy search failed: %s", e)
        return {"error": str(e), "total": 0, "new": 0, "existing": 0}

    total = len(df)
    log.info("JobSpy returned %d results", total)

    if total == 0:
        return {"total": 0, "new": 0, "existing": 0}

    if "site" in df.columns:
        site_counts = df["site"].value_counts()
        for site, count in site_counts.items():
            log.info("  %s: %d", site, count)

    conn = init_db()
    new, existing = store_jobspy_results(conn, df, query)
    log.info("Stored: %d new, %d already in DB", new, existing)

    db_total = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    pending = conn.execute("SELECT COUNT(*) FROM jobs WHERE detail_scraped_at IS NULL").fetchone()[0]
    log.info("DB total: %d jobs, %d pending detail scrape", db_total, pending)

    return {"total": total, "new": new, "existing": existing}


# -- Full crawl (all queries x all locations) --------------------------------

def _full_crawl(
    search_cfg: dict,
    tiers: list[int] | None = None,
    locations: list[str] | None = None,
    sites: list[str] | None = None,
    results_per_site: int = 100,
    hours_old: int = 72,
    proxy: str | None = None,
    max_retries: int = 2,
    backoff: float = 5.0,
) -> dict:
    """Run all search queries from search config across all locations."""
    if sites is None:
        sites = _get_boards(search_cfg)

    # Build search combinations from config
    queries = search_cfg.get("queries", [])
    locs = search_cfg.get("locations", [])
    defaults = search_cfg.get("defaults", {})
    glassdoor_map = search_cfg.get("glassdoor_location_map", {})
    accept_locs, reject_locs = _load_location_config(search_cfg)

    if tiers:
        queries = [q for q in queries if q.get("tier") in tiers]
    if locations:
        locs = [loc for loc in locs if loc.get("label") in locations]

    searches = []
    for q in queries:
        for loc in locs:
            searches.append({
                "query": q["query"],
                "location": loc["location"],
                "remote": loc.get("remote", False),
                "tier": q.get("tier", 0),
            })

    proxy_config = parse_proxy(proxy) if proxy else None

    log.info("Full crawl: %d search combinations", len(searches))
    log.info("Sites: %s | Results/site: %d | Hours old: %d",
             ", ".join(sites), results_per_site, hours_old)

    # Ensure DB schema is ready
    init_db()

    total_new = 0
    total_existing = 0
    total_errors = 0
    completed = 0

    for s in searches:
        result = _run_one_search(
            s, sites, results_per_site, hours_old,
            proxy_config, defaults, max_retries, backoff,
            accept_locs, reject_locs, glassdoor_map,
            search_cfg=search_cfg,
        )
        completed += 1
        total_new += result["new"]
        total_existing += result["existing"]
        total_errors += result["errors"]

        if completed % 5 == 0 or completed == len(searches):
            log.info("Progress: %d/%d queries done (%d new, %d dupes, %d errors)",
                     completed, len(searches), total_new, total_existing, total_errors)

    # Final stats
    conn = get_connection()
    db_total = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]

    log.info("Full crawl complete: %d new | %d dupes | %d errors | %d total in DB",
             total_new, total_existing, total_errors, db_total)

    return {
        "new": total_new,
        "existing": total_existing,
        "errors": total_errors,
        "db_total": db_total,
        "queries": len(searches),
    }


def _cap_total_jobs(max_jobs: int) -> int:
    """Keep only the newest *max_jobs* rows — never remove applied, skipped, or scored jobs."""
    if max_jobs <= 0:
        return 0

    conn = get_connection()
    total = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    if total <= max_jobs:
        return 0

    overflow = total - max_jobs
    cur = conn.execute(
        """
        DELETE FROM jobs WHERE url IN (
            SELECT url FROM jobs
            WHERE applied_at IS NULL
              AND (apply_status IS NULL OR apply_status NOT IN ('applied', 'skipped'))
              AND fit_score IS NULL
              AND tailored_resume_path IS NULL
            ORDER BY discovered_at ASC
            LIMIT ?
        )
        """,
        (overflow,),
    )
    conn.commit()
    removed = cur.rowcount
    if removed:
        log.info("Capped job list to ~%d (removed %d unprocessed oldest)", max_jobs, removed)
    return removed


# -- Public entry point ------------------------------------------------------

def run_discovery(cfg: dict | None = None) -> dict:
    """Main entry point for JobSpy-based job discovery.

    Loads search queries and locations from the user's search config YAML,
    then runs a full crawl across all configured job boards.

    Args:
        cfg: Override the search configuration dict. If None, loads from
             the user's searches.yaml file.

    Returns:
        Dict with stats: new, existing, errors, db_total, queries.
    """
    if cfg is None:
        cfg = config.load_search_config()

    if not cfg:
        log.warning("No search configuration found. Run `applypilot init` to create one.")
        return {"new": 0, "existing": 0, "errors": 0, "db_total": 0, "queries": 0}

    proxy = cfg.get("proxy") or _get_jobspy_config(cfg).get("proxy")
    sites = cfg.get("boards") or cfg.get("sites")
    results_per_site = cfg.get("defaults", {}).get("results_per_site", 100)
    hours_old = cfg.get("defaults", {}).get("hours_old", 72)
    tiers = cfg.get("tiers")
    locations = cfg.get("location_labels")
    js_opts = _get_jobspy_config(cfg)
    max_retries = int(js_opts.get("max_retries", 2))
    backoff = float(js_opts.get("backoff_seconds", 5.0))

    result = _full_crawl(
        search_cfg=cfg,
        tiers=tiers,
        locations=locations,
        sites=sites,
        results_per_site=results_per_site,
        hours_old=hours_old,
        proxy=proxy,
        max_retries=max_retries,
        backoff=backoff,
    )

    max_jobs = cfg.get("discovery", {}).get("max_jobs", 0)
    if max_jobs:
        removed = _cap_total_jobs(int(max_jobs))
        result["capped"] = removed
        result["db_total"] = get_connection().execute("SELECT COUNT(*) FROM jobs").fetchone()[0]

    return result
