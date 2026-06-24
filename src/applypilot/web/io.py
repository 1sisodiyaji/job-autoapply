"""File I/O layer for the web UI.

All user configuration is read and written as files (JSON, YAML, .env, resume).
No separate database is used for profile, searches, or settings.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from applypilot.config import (
    ENV_PATH,
    PROFILE_PATH,
    RESUME_PATH,
    RESUME_PDF_PATH,
    SEARCH_CONFIG_PATH,
    ensure_dirs,
)

# Keys whose values are masked when reading settings for the UI
_SECRET_KEYS = frozenset({
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "CAPSOLVER_API_KEY",
    "LLM_API_KEY",
    "SMTP_PASSWORD",
    "password",
})


def default_profile() -> dict[str, Any]:
    """Empty profile template matching the wizard / profile.example.json shape."""
    return {
        "personal": {
            "full_name": "",
            "preferred_name": "",
            "email": "",
            "phone": "",
            "city": "",
            "province_state": "",
            "country": "",
            "postal_code": "",
            "address": "",
            "linkedin_url": "",
            "github_url": "",
            "portfolio_url": "",
            "website_url": "",
            "password": "",
        },
        "work_authorization": {
            "legally_authorized_to_work": True,
            "require_sponsorship": False,
            "work_permit_type": "",
        },
        "compensation": {
            "salary_expectation": "",
            "salary_currency": "USD",
            "salary_range_min": "",
            "salary_range_max": "",
        },
        "experience": {
            "years_of_experience_total": "",
            "education_level": "",
            "current_title": "",
            "target_role": "",
        },
        "skills_boundary": {
            "programming_languages": [],
            "frameworks": [],
            "tools": [],
        },
        "resume_facts": {
            "preserved_companies": [],
            "preserved_projects": [],
            "preserved_school": "",
            "real_metrics": [],
        },
        "eeo_voluntary": {
            "gender": "Decline to self-identify",
            "race_ethnicity": "Decline to self-identify",
            "veteran_status": "Decline to self-identify",
            "disability_status": "Decline to self-identify",
        },
        "availability": {
            "earliest_start_date": "Immediately",
        },
    }


def read_profile() -> dict[str, Any]:
    """Load profile.json or return the default template."""
    ensure_dirs()
    if PROFILE_PATH.exists():
        return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    return default_profile()


def write_profile(data: dict[str, Any]) -> Path:
    """Persist profile to profile.json."""
    ensure_dirs()
    PROFILE_PATH.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return PROFILE_PATH


def read_searches() -> dict[str, Any]:
    """Load searches.yaml or return a minimal default."""
    from applypilot.search_format import normalize_searches

    ensure_dirs()
    if SEARCH_CONFIG_PATH.exists():
        data = yaml.safe_load(SEARCH_CONFIG_PATH.read_text(encoding="utf-8")) or {}
        return normalize_searches(data)
    return {
        "defaults": {
            "location": "Remote",
            "distance": 0,
            "hours_old": 72,
            "results_per_site": 50,
        },
        "discovery": {
            "sources": ["jobspy"],
            "max_jobs": 50,
        },
        "jobspy": {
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
            "proxy": "",
        },
        "location": {
            "accept_patterns": ["Remote", "India"],
            "reject_patterns": [],
        },
        "filters": {
            "experience_years": 2,
            "skip_senior_titles": True,
            "title_must_contain": [],
            "exclude_titles": [],
        },
        "boards": ["indeed", "linkedin"],
        "locations": [{"location": "Remote", "remote": True}],
        "queries": [{"query": "Software Engineer", "tier": 1}],
    }


def write_searches(data: dict[str, Any]) -> Path:
    """Persist search configuration to searches.yaml."""
    from applypilot.roles import active_role, snapshot_role_search
    from applypilot.search_format import normalize_searches

    ensure_dirs()
    data = normalize_searches(dict(data))
    snapshot_role_search(data, active_role())
    SEARCH_CONFIG_PATH.write_text(
        yaml.dump(data, default_flow_style=False, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return SEARCH_CONFIG_PATH


def _parse_env(text: str) -> dict[str, str]:
    """Parse .env file content into key-value pairs."""
    result: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            key, _, value = line.partition("=")
            result[key.strip()] = value.strip()
    return result


def _format_env(data: dict[str, str], existing_text: str = "") -> str:
    """Merge settings into .env format, preserving comments from existing file."""
    lines: list[str] = ["# ApplyPilot configuration", ""]
    seen: set[str] = set()

    for line in existing_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#") or not stripped:
            if not any(k in seen for k in data):
                lines.append(line)
            continue
        if "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in data:
                lines.append(f"{key}={data[key]}")
                seen.add(key)
            else:
                lines.append(line)

    for key, value in data.items():
        if key not in seen and value:
            lines.append(f"{key}={value}")

    return "\n".join(lines).rstrip() + "\n"


def read_settings(mask_secrets: bool = True) -> dict[str, Any]:
    """Load .env settings. Secret values are masked when mask_secrets=True."""
    ensure_dirs()
    raw = ENV_PATH.read_text(encoding="utf-8") if ENV_PATH.exists() else ""
    parsed = _parse_env(raw)

    if mask_secrets:
        for key in _SECRET_KEYS:
            if key in parsed and parsed[key]:
                parsed[key] = "***"

    return {
        "values": parsed,
        "exists": ENV_PATH.exists(),
        "path": str(ENV_PATH),
    }


def write_settings(values: dict[str, str]) -> Path:
    """Save settings to .env, preserving existing secrets when value is '***'."""
    ensure_dirs()
    existing = ENV_PATH.read_text(encoding="utf-8") if ENV_PATH.exists() else ""
    existing_parsed = _parse_env(existing)

    merged = dict(existing_parsed)
    for key, value in values.items():
        if value == "***":
            continue
        if value or key not in merged:
            merged[key] = value

    ENV_PATH.write_text(_format_env(merged, existing), encoding="utf-8")
    return ENV_PATH


def resume_status() -> dict[str, Any]:
    """Return which resume files exist and a preview of resume.txt."""
    ensure_dirs()
    txt_exists = RESUME_PATH.exists()
    pdf_exists = RESUME_PDF_PATH.exists()
    preview = ""
    if txt_exists:
        text = RESUME_PATH.read_text(encoding="utf-8", errors="replace")
        preview = text[:500] + ("..." if len(text) > 500 else "")

    return {
        "resume_txt": txt_exists,
        "resume_pdf": pdf_exists,
        "preview": preview,
        "txt_path": str(RESUME_PATH),
        "pdf_path": str(RESUME_PDF_PATH),
    }


def save_resume_text(content: str) -> Path:
    """Write plain-text resume to resume.txt."""
    ensure_dirs()
    RESUME_PATH.write_text(content, encoding="utf-8")
    return RESUME_PATH


def save_resume_file(filename: str, content: bytes) -> Path:
    """Save uploaded resume (.txt or .pdf) to the appropriate path."""
    ensure_dirs()
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        RESUME_PDF_PATH.write_bytes(content)
        return RESUME_PDF_PATH
    if suffix in (".txt", ".text"):
        RESUME_PATH.write_bytes(content)
        return RESUME_PATH
    raise ValueError("Unsupported file type. Upload .txt or .pdf only.")


def mask_url(url: str | None) -> str:
    """Shorten URL for display."""
    if not url:
        return ""
    return url if len(url) <= 80 else url[:77] + "..."
