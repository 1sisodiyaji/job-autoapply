"""Ranked job list + tailored CV status — delivered by email."""

from __future__ import annotations

import logging
import smtplib
import ssl
from datetime import datetime, timezone
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from applypilot.config import (
    LOG_DIR,
    load_profile,
    report_email_enabled,
    report_email_recipients,
    smtp_from,
    smtp_host,
    smtp_password,
    smtp_port,
    smtp_user,
)
from applypilot.database import get_connection, _attach_resume_pdf

log = logging.getLogger(__name__)

_SUCCESS_TAILOR = {"approved", "approved_with_judge_warning"}


def _tailor_label(row: dict) -> str:
    path = row.get("tailored_resume_path")
    if path:
        return "Yes"
    attempts = row.get("tailor_attempts") or 0
    if attempts > 0:
        return "No"
    return "No (pending)"


def fetch_ranked_jobs(min_score: int = 7, limit: int = 100) -> list[dict]:
    """Jobs ranked by fit score (highest first), active role, excluding applied/skipped."""
    from applypilot.roles import sql_role_filter

    conn = get_connection()
    role_sql, role_params = sql_role_filter()
    rows = conn.execute(
        f"""
        SELECT url, title, site, location, fit_score, score_reasoning,
               tailored_resume_path, tailor_attempts, application_url, discovered_at,
               apply_status
        FROM jobs
        WHERE fit_score IS NOT NULL AND fit_score >= ?
          AND {role_sql}
          AND (apply_status IS NULL OR apply_status NOT IN ('applied', 'skipped'))
        ORDER BY fit_score DESC, discovered_at DESC
        LIMIT ?
        """,
        (min_score, *role_params, limit),
    ).fetchall()
    jobs = [dict(zip(r.keys(), r)) for r in rows]
    return [_attach_resume_pdf(j) for j in jobs]


def build_html_report(jobs: list[dict], min_score: int, profile: dict) -> str:
    target = profile.get("experience", {}).get("target_role", "your role")
    name = profile.get("personal", {}).get("full_name", "Applicant")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    rows_html = []
    for i, j in enumerate(jobs, 1):
        tailored = _tailor_label(j)
        t_cls = "yes" if tailored == "Yes" else "no"
        link = j.get("application_url") or j.get("url") or ""
        reason = (j.get("score_reasoning") or "")[:200]
        rows_html.append(
            f"<tr>"
            f"<td>{i}</td>"
            f"<td><strong>{j.get('fit_score', '—')}</strong></td>"
            f"<td>{_esc(j.get('title') or 'Untitled')}</td>"
            f"<td>{_esc(j.get('site') or '—')}</td>"
            f"<td>{_esc(j.get('location') or '—')}</td>"
            f"<td class='{t_cls}'>{tailored}</td>"
            f"<td><a href='{_esc(link)}'>Open</a></td>"
            f"</tr>"
            f"<!-- { _esc(reason) } -->"
        )

    body = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  body {{ font-family: system-ui, sans-serif; color: #111; max-width: 900px; margin: 0 auto; padding: 16px; }}
  h1 {{ font-size: 1.25rem; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 14px; }}
  th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
  th {{ background: #f3f4f6; }}
  .yes {{ color: #059669; font-weight: 600; }}
  .no {{ color: #dc2626; font-weight: 600; }}
  .meta {{ color: #6b7280; font-size: 13px; margin-bottom: 16px; }}
</style></head><body>
<h1>ApplyPilot — Job matches for { _esc(name) }</h1>
<p class="meta">Target role: <strong>{_esc(target)}</strong> · Min score: {min_score}+ · 
{len(jobs)} jobs · Generated {now}</p>
<p>Tailored CV column: <strong>Yes</strong> = AI resume generated (PDF attached when available). 
<strong>No</strong> = could not produce a valid tailored resume for that job.</p>
<table>
<thead><tr>
  <th>#</th><th>Score</th><th>Title</th><th>Site</th><th>Location</th><th>Tailored CV</th><th>Link</th>
</tr></thead>
<tbody>
{"".join(rows_html) if rows_html else "<tr><td colspan='7'>No jobs matched your criteria.</td></tr>"}
</tbody>
</table>
<p class="meta">Apply manually using the job link. Tailored PDFs are attached for rows marked Yes.</p>
</body></html>"""
    return body


def build_text_report(jobs: list[dict], min_score: int, profile: dict) -> str:
    name = profile.get("personal", {}).get("full_name", "Applicant")
    target = profile.get("experience", {}).get("target_role", "your role")
    lines = [
        f"ApplyPilot job matches for {name}",
        f"Target role: {target} | Min score: {min_score}+ | {len(jobs)} jobs",
        "",
    ]
    for i, j in enumerate(jobs, 1):
        tailored = _tailor_label(j)
        link = j.get("application_url") or j.get("url") or ""
        lines.append(
            f"{i}. [{j.get('fit_score')}] {j.get('title')} @ {j.get('site')} | "
            f"Tailored CV: {tailored} | {link}"
        )
    return "\n".join(lines)


def _esc(s: str) -> str:
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _pdf_attachments(jobs: list[dict], max_files: int = 15) -> list[Path]:
    paths: list[Path] = []
    for j in jobs:
        if _tailor_label(j) != "Yes":
            continue
        pdf = j.get("tailored_resume_pdf")
        if not pdf:
            raw = j.get("tailored_resume_path")
            if raw:
                p = Path(raw).with_suffix(".pdf")
                if p.is_file():
                    pdf = str(p)
        if pdf and Path(pdf).is_file():
            paths.append(Path(pdf))
        if len(paths) >= max_files:
            break
    return paths


def send_job_report_email(min_score: int = 7, limit: int = 100) -> dict:
    """Build ranked list and email it. Returns summary dict."""
    from applypilot.config import load_env, smtp_config_status

    load_env()
    if not report_email_enabled():
        raise ValueError("Email reports disabled — set EMAIL_REPORT_ENABLED=1 in ~/.applypilot/.env")

    host = smtp_host()
    user = smtp_user()
    password = smtp_password()
    to_addrs = report_email_recipients()
    if not all([host, user, password]) or not to_addrs:
        st = smtp_config_status()
        missing = []
        if not st["user"]:
            missing.append("SMTP_USER")
        if not st["password"]:
            missing.append("SMTP_PASSWORD")
        if not st["to"]:
            missing.append("REPORT_EMAIL_TO")
        if not st["host"]:
            missing.append("SMTP_HOST")
        raise ValueError(
            f"SMTP not configured — missing: {', '.join(missing)}. "
            f"Set in {st['env_path']} or Setup → Save (restart server if needed)."
        )

    profile = load_profile()
    jobs = fetch_ranked_jobs(min_score=min_score, limit=limit)
    html = build_html_report(jobs, min_score, profile)
    text = build_text_report(jobs, min_score, profile)
    tailored_yes = sum(1 for j in jobs if _tailor_label(j) == "Yes")
    tailored_no = sum(1 for j in jobs if _tailor_label(j) == "No")

    name = profile.get("personal", {}).get("full_name", "Applicant")
    subject = f"ApplyPilot: {len(jobs)} jobs ranked for {name} ({tailored_yes} tailored CVs)"

    msg = MIMEMultipart("mixed")
    msg["Subject"] = subject
    msg["From"] = smtp_from() or user
    msg["To"] = ", ".join(to_addrs)

    alt = MIMEMultipart("alternative")
    alt.attach(MIMEText(text, "plain", "utf-8"))
    alt.attach(MIMEText(html, "html", "utf-8"))
    msg.attach(alt)

    for pdf in _pdf_attachments(jobs):
        part = MIMEBase("application", "pdf")
        part.set_payload(pdf.read_bytes())
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", f'attachment; filename="{pdf.name}"')
        msg.attach(part)

    ctx = ssl.create_default_context()
    with smtplib.SMTP(host, smtp_port(), timeout=60) as server:
        server.ehlo()
        server.starttls(context=ctx)
        server.ehlo()
        server.login(user, password)
        server.sendmail(msg["From"], to_addrs, msg.as_string())

    summary = {
        "status": "sent",
        "to": ", ".join(to_addrs),
        "recipients": to_addrs,
        "jobs": len(jobs),
        "tailored_yes": tailored_yes,
        "tailored_no": tailored_no,
        "attachments": len(_pdf_attachments(jobs)),
        "min_score": min_score,
    }
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    (LOG_DIR / f"report_{stamp}.txt").write_text(text, encoding="utf-8")
    log.info("Job report emailed to %s (%d jobs)", ", ".join(to_addrs), len(jobs))
    return summary
