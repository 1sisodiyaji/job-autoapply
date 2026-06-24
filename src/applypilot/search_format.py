"""Parse and normalize job search query lines."""

from __future__ import annotations

from typing import Any


def normalize_queries(raw: Any) -> list[dict[str, Any]]:
    """Accept strings ('title | tier'), dicts, or mixed lists from YAML."""
    if not raw:
        return []
    if not isinstance(raw, list):
        raw = [raw]

    out: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict):
            query = str(item.get("query") or "").strip()
            if not query:
                continue
            try:
                tier = int(item.get("tier", 1) or 1)
            except (TypeError, ValueError):
                tier = 1
            out.append({"query": query, "tier": tier})
        elif isinstance(item, str):
            line = item.strip()
            if not line:
                continue
            if "|" in line:
                q, t = line.split("|", 1)
                q, t = q.strip(), t.strip()
            else:
                q, t = line, "1"
            try:
                tier = int(t) if t else 1
            except ValueError:
                tier = 1
            out.append({"query": q, "tier": tier})
    return out


def normalize_locations(raw: Any) -> list[dict[str, Any]]:
    if not raw:
        return []
    if not isinstance(raw, list):
        return []

    out: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict):
            loc = str(item.get("location") or "").strip()
            if not loc:
                continue
            remote = item.get("remote")
            if isinstance(remote, str):
                remote = remote.lower() in ("true", "1", "yes")
            out.append({"location": loc, "remote": bool(remote)})
        elif isinstance(item, str):
            line = item.strip()
            if not line:
                continue
            if "|" in line:
                loc, rem = line.split("|", 1)
                loc, rem = loc.strip(), rem.strip().lower()
            else:
                loc, rem = line, "false"
            out.append({"location": loc, "remote": rem == "true"})
    return out


def normalize_searches(data: dict[str, Any]) -> dict[str, Any]:
    """Fix queries/locations shape after YAML or role-switch corruption."""
    if not data:
        return data
    if data.get("queries") is not None:
        data["queries"] = normalize_queries(data["queries"])
    if data.get("locations") is not None:
        data["locations"] = normalize_locations(data["locations"])

    filters = data.get("filters")
    if isinstance(filters, dict):
        for key in ("exclude_titles", "title_must_contain"):
            if key in filters:
                filters[key] = as_str_list(filters[key])

    location = data.get("location")
    if isinstance(location, dict):
        for key in ("accept_patterns", "reject_patterns"):
            if key in location:
                location[key] = as_str_list(location[key])

    if data.get("boards") is not None and not isinstance(data["boards"], list):
        data["boards"] = as_str_list(data["boards"])

    return data


def as_str_list(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if isinstance(raw, str):
        s = raw.strip()
        return [s] if s else []
    return []
