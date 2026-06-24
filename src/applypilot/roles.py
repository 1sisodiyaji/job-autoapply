"""Active job-search role (backend vs frontend) — resumes and queries from data/."""

from __future__ import annotations

import copy
import logging
import shutil
from pathlib import Path
from typing import Any

import yaml

from applypilot.config import (
    ENV_PATH,
    PROFILE_PATH,
    RESUME_PATH,
    RESUME_PDF_PATH,
    _env_get,
    ensure_dirs,
    load_env,
)
from applypilot.resume_text import ensure_resume_txt_from_pdf
from applypilot.search_format import as_str_list, normalize_locations, normalize_queries, normalize_searches

log = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(__import__("os").environ.get("APPLYPILOT_DATA_DIR", str(_REPO_ROOT / "data")))

ROLES: dict[str, dict[str, str]] = {
    "backend": {
        "label": "Backend",
        "target_role": "Backend Engineer",
        "description": "Python, Node.js, APIs, databases",
    },
    "frontend": {
        "label": "Frontend",
        "target_role": "React Frontend Developer",
        "description": "React, TypeScript, UI engineering",
    },
}

VALID_ROLES = frozenset(ROLES)

_ROLE_SEARCH_KEYS = (
    "queries",
    "locations",
    "boards",
    "country",
    "location",
    "defaults",
    "filters",
    "discovery",
    "jobspy",
)


def _roles_yaml() -> dict[str, Any]:
    path = DATA_DIR / "roles.yaml"
    if not path.is_file():
        return {}
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        log.warning("Could not read %s", path)
        return {}


def role_config(role: str) -> dict[str, Any]:
    """Merge built-in defaults with data/roles.yaml overrides."""
    base = dict(ROLES.get(role, {}))
    extra = (_roles_yaml().get(role) or {})
    base.update({k: v for k, v in extra.items() if v is not None})
    if base.get("queries"):
        base["queries"] = normalize_queries(base["queries"])
    if base.get("locations"):
        base["locations"] = normalize_locations(base["locations"])
    if base.get("title_must_contain") is not None:
        base["title_must_contain"] = as_str_list(base["title_must_contain"])
    if base.get("exclude_titles") is not None:
        base["exclude_titles"] = as_str_list(base["exclude_titles"])
    return base


def active_role() -> str:
    load_env()
    role = _env_get("ACTIVE_ROLE").strip().lower()
    return role if role in VALID_ROLES else "backend"


def _write_env_key(key: str, value: str) -> None:
    """Write a key to ~/.applypilot/.env (and project .env for ACTIVE_ROLE sync)."""

    def _patch_file(path: Path) -> None:
        lines: list[str] = []
        found = False
        if path.is_file():
            lines = path.read_text(encoding="utf-8").splitlines()
        new_lines = []
        for line in lines:
            if line.startswith(f"{key}="):
                new_lines.append(f"{key}={value}")
                found = True
            else:
                new_lines.append(line)
        if not found:
            new_lines.append(f"{key}={value}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    ensure_dirs()
    _patch_file(ENV_PATH)
    cwd_env = Path.cwd() / ".env"
    if key == "ACTIVE_ROLE" and cwd_env.is_file() and cwd_env.resolve() != ENV_PATH.resolve():
        _patch_file(cwd_env)
    load_env()


def role_dir(role: str) -> Path:
    return DATA_DIR / role


def find_role_resumes(role: str) -> tuple[Path | None, Path | None]:
    """Return (txt_path, pdf_path) for a role folder under data/."""
    d = role_dir(role)
    if not d.is_dir():
        return None, None

    pdf = d / "resume.pdf"
    if not pdf.is_file():
        pdfs = [p for p in d.glob("*.pdf") if p.name.lower() != "readme.pdf"]
        pdf = pdfs[0] if pdfs else None

    txt = d / "resume.txt"
    if pdf and pdf.is_file():
        ensure_resume_txt_from_pdf(pdf, txt)
    if not txt.is_file():
        txts = [p for p in d.glob("*.txt") if p.name.lower() not in ("readme.txt",)]
        txt = txts[0] if txts else None

    return (
        txt if txt and txt.is_file() else None,
        pdf if pdf and pdf.is_file() else None,
    )


def default_profile_for_role(role: str) -> dict[str, Any]:
    """Build a complete search profile snapshot for a role from roles.yaml."""
    cfg = role_config(role)
    return normalize_searches({
        "queries": cfg.get("queries") or [],
        "locations": cfg.get("locations")
        or [{"location": "Remote", "remote": True}, {"location": "India", "remote": False}],
        "boards": cfg.get("boards") or ["indeed", "linkedin"],
        "country": cfg.get("country") or "India",
        "filters": {
            "experience_years": cfg.get("experience_years", 2),
            "skip_senior_titles": True,
            "title_must_contain": cfg.get("title_must_contain") or [],
            "exclude_titles": cfg.get("exclude_titles") or [],
        },
        "location": {
            "accept_patterns": cfg.get("accept_patterns") or ["Remote", "India"],
            "reject_patterns": cfg.get("reject_patterns") or [],
        },
        "defaults": {
            "location": "Remote",
            "distance": 0,
            "hours_old": 72,
            "results_per_site": 50,
            "job_type": "fulltime",
            "country_indeed": "usa",
        },
    })


def role_status(role: str) -> dict[str, Any]:
    txt, pdf = find_role_resumes(role)
    cfg = role_config(role)
    queries = cfg.get("queries") or []
    return {
        "id": role,
        "label": cfg.get("label", role.title()),
        "target_role": cfg.get("target_role", ""),
        "resume_txt": txt is not None,
        "resume_pdf": pdf is not None,
        "resume_txt_path": str(txt) if txt else None,
        "resume_pdf_path": str(pdf) if pdf else None,
        "data_dir": str(role_dir(role)),
        "queries_preview": [q.get("query", "") for q in queries[:5]],
        "locations_preview": [
            f"{l.get('location')} ({'remote' if l.get('remote') else 'onsite'})"
            for l in (cfg.get("locations") or [])[:3]
        ],
    }


def get_active_config() -> dict[str, Any]:
    """What the pipeline uses right now for the active role."""
    from applypilot.web.io import read_searches

    role = active_role()
    searches = normalize_searches(read_searches())
    rs = role_status(role)
    queries = searches.get("queries") or []
    locs = searches.get("locations") or []
    filters = searches.get("filters") or {}

    return {
        "role": role,
        "target_role": role_config(role).get("target_role", ""),
        "queries": queries,
        "locations": locs,
        "boards": searches.get("boards") or [],
        "title_must_contain": as_str_list(filters.get("title_must_contain")),
        "exclude_titles": as_str_list(filters.get("exclude_titles")),
        "resume_txt": RESUME_PATH.is_file(),
        "resume_pdf": RESUME_PDF_PATH.is_file(),
        "resume_txt_path": str(RESUME_PATH) if RESUME_PATH.is_file() else rs.get("resume_txt_path"),
        "resume_pdf_path": str(RESUME_PDF_PATH) if RESUME_PDF_PATH.is_file() else rs.get("resume_pdf_path"),
    }


def get_role_state() -> dict[str, Any]:
    active = active_role()
    return {
        "active": active,
        "data_dir": str(DATA_DIR),
        "roles": [role_status(r) for r in sorted(VALID_ROLES)],
        "active_config": get_active_config(),
    }


def _copy_resume_for_role(role: str) -> dict[str, str | bool]:
    txt_src, pdf_src = find_role_resumes(role)
    if not txt_src and not pdf_src:
        raise FileNotFoundError(
            f"No resume in {role_dir(role)} — add resume.txt or resume.pdf"
        )
    ensure_dirs()
    copied: dict[str, str | bool] = {"txt": False, "pdf": False}
    if txt_src:
        shutil.copy2(txt_src, RESUME_PATH)
        copied["txt"] = True
        copied["txt_path"] = str(RESUME_PATH)
    elif RESUME_PATH.exists():
        RESUME_PATH.unlink()
    if pdf_src:
        shutil.copy2(pdf_src, RESUME_PDF_PATH)
        copied["pdf"] = True
        copied["pdf_path"] = str(RESUME_PDF_PATH)
        if not copied["txt"]:
            ensure_resume_txt_from_pdf(RESUME_PDF_PATH, RESUME_PATH)
            if RESUME_PATH.is_file():
                copied["txt"] = True
                copied["txt_path"] = str(RESUME_PATH)
    return copied


def _read_searches() -> dict[str, Any]:
    from applypilot.web.io import read_searches
    return normalize_searches(read_searches())


def _write_searches(data: dict[str, Any]) -> None:
    from applypilot.web.io import write_searches
    write_searches(normalize_searches(data))


def snapshot_role_search(searches: dict[str, Any], role: str) -> None:
    """Save current search fields under role_profiles[role]."""
    profiles = searches.setdefault("role_profiles", {})
    snap: dict[str, Any] = {}
    for key in _ROLE_SEARCH_KEYS:
        if key in searches and searches[key] is not None:
            snap[key] = copy.deepcopy(searches[key])
    profiles[role] = snap


def _apply_role_searches(role: str, searches: dict[str, Any] | None = None) -> dict[str, Any]:
    """Load role-specific search config — replaces role fields, keeps shared jobspy/discovery."""
    if searches is None:
        searches = _read_searches()

    profiles: dict[str, Any] = searches.get("role_profiles") or {}
    prof = profiles.get(role)
    if not prof or not prof.get("queries"):
        prof = default_profile_for_role(role)
        profiles[role] = prof
        searches["role_profiles"] = profiles

    for key in _ROLE_SEARCH_KEYS:
        if key in prof and prof[key] is not None:
            searches[key] = copy.deepcopy(prof[key])

    return normalize_searches(searches)


def ensure_role_profiles() -> None:
    """Seed per-role profiles and sync active role on startup."""
    searches = _read_searches()
    profiles: dict[str, Any] = searches.get("role_profiles") or {}
    changed = False

    for role in VALID_ROLES:
        prof = profiles.get(role)
        if not prof or not prof.get("queries"):
            profiles[role] = default_profile_for_role(role)
            changed = True

    if changed:
        searches["role_profiles"] = profiles
        role = active_role()
        for key in _ROLE_SEARCH_KEYS:
            if key in profiles.get(role, {}):
                searches[key] = copy.deepcopy(profiles[role][key])
        _write_searches(searches)
        log.info("Seeded role_profiles for %s", ", ".join(sorted(VALID_ROLES)))

    for role in VALID_ROLES:
        find_role_resumes(role)


def _apply_role_profile(role: str) -> None:
    cfg = role_config(role)
    target = cfg.get("target_role")
    if not target or not PROFILE_PATH.is_file():
        return
    import json

    profile = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    profile.setdefault("experience", {})["target_role"] = target
    PROFILE_PATH.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")


def activate_role(role: str) -> dict[str, Any]:
    """Switch active role: resume, profile target, searches, env."""
    role = role.strip().lower()
    if role not in VALID_ROLES:
        raise ValueError(f"Invalid role '{role}' — use: {', '.join(sorted(VALID_ROLES))}")

    old = active_role()
    searches = _read_searches()
    if old != role and old in VALID_ROLES:
        snapshot_role_search(searches, old)

    resume_info = _copy_resume_for_role(role)
    searches = _apply_role_searches(role, searches)
    snapshot_role_search(searches, role)
    _write_searches(searches)
    _apply_role_profile(role)
    _write_env_key("ACTIVE_ROLE", role)
    load_env()

    log.info("Activated role %s (resume txt=%s pdf=%s)", role, resume_info.get("txt"), resume_info.get("pdf"))
    result = {
        "status": "ok",
        "active": role,
        "resume": resume_info,
        **role_status(role),
    }
    result["active_config"] = get_active_config()
    return result


def sql_role_filter(table_alias: str = "") -> tuple[str, list[str]]:
    """SQL fragment + params to restrict queries to the active role."""
    prefix = f"{table_alias}." if table_alias else ""
    return f"({prefix}search_role = ?)", [active_role()]
