"""Map ~/.applypilot/profile.json fields to Lever form values."""

from __future__ import annotations

import re
from typing import Any


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().strip())


def standard_field_values(profile: dict[str, Any]) -> dict[str, str]:
    """Lever `name=` attributes and common additional field keys."""
    personal = profile.get("personal") or {}
    wa = profile.get("work_authorization") or {}
    exp = profile.get("experience") or {}
    avail = profile.get("availability") or {}
    comp = profile.get("compensation") or {}

    location_parts = [
        personal.get("city", ""),
        personal.get("province_state", ""),
        personal.get("country", ""),
    ]
    location = ", ".join(p for p in location_parts if p)

    return {
        "name": personal.get("full_name", ""),
        "email": personal.get("email", ""),
        "phone": personal.get("phone", ""),
        "location": location,
        "org": personal.get("current_company", "") or exp.get("current_title", "") or "Freelance",
        "urls[LinkedIn]": personal.get("linkedin_url", ""),
        "urls[GitHub]": personal.get("github_url", ""),
        "urls[Portfolio]": personal.get("portfolio_url", "") or personal.get("website_url", ""),
        "urls[Other]": personal.get("website_url", ""),
        "_authorized": "Yes" if wa.get("legally_authorized_to_work") else "No",
        "_sponsorship": "Yes" if wa.get("require_sponsorship") else "No",
        "_years_experience": str(exp.get("years_of_experience_total", "")),
        "_start_date": avail.get("earliest_start_date", "Immediately"),
        "_salary": str(comp.get("salary_expectation") or comp.get("salary_range_min") or ""),
        "_location_blurb": (
            f"Based in {location}. "
            + ("Authorized to work." if wa.get("legally_authorized_to_work") else "May require sponsorship.")
        ) if location else "",
    }


def lever_answer_lookup(profile: dict[str, Any], question_text: str) -> str | None:
    """Match a Lever question label to a profile value."""
    q = _norm(re.sub(r"[\*✱]", "", question_text))
    custom: dict[str, str] = profile.get("lever_answers") or {}
    for key, val in custom.items():
        kn = _norm(key)
        if kn in q or q in kn:
            return val

    fields = standard_field_values(profile)

    if q in ("full name",) or q.startswith("full name"):
        return fields["name"] or None
    if q.startswith("email"):
        return fields["email"] or None
    if q.startswith("phone"):
        return fields["phone"] or None
    if "current location" in q or q == "location":
        return fields["location"] or None
    if "current company" in q:
        return fields["org"] or None
    if "linkedin" in q:
        return fields.get("urls[LinkedIn]") or None
    if "github" in q:
        return fields.get("urls[GitHub]") or None
    if "portfolio" in q or "website" in q:
        return fields.get("urls[Portfolio]") or fields.get("urls[Other]") or None

    if any(k in q for k in ("currently based", "legal right to work", "right to work in that location", "where are you")):
        blurb = fields.get("_location_blurb") or fields["location"]
        return blurb or None
    if any(k in q for k in ("authorized to work", "legally authorized", "eligible to work")):
        return fields["_authorized"]
    if any(k in q for k in ("sponsorship", "visa", "require immigration")):
        return fields["_sponsorship"]
    if "python" in q and "year" in q:
        return fields["_years_experience"] or None
    if "years" in q and "experience" in q and "python" not in q:
        return fields["_years_experience"] or None
    if "start date" in q or "when can you start" in q:
        return fields["_start_date"] or None
    if "salary" in q or "compensation" in q:
        return fields["_salary"] or None

    # Yes/No screening — default Yes when candidate has 3+ years
    exp_years = fields["_years_experience"]
    if exp_years.isdigit() and int(exp_years) >= 3:
        if any(k in q for k in (
            "do you have", "have you", "production", "backend", "real-time",
            "high-volume", "debugged", "worked closely", "b2b saas",
        )):
            return "Yes"

    return None
