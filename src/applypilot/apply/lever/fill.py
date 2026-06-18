"""Playwright-based Lever form fill — no LLM."""

from __future__ import annotations

import logging
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeout

from applypilot import config
from applypilot.apply.lever.profile_map import lever_answer_lookup, standard_field_values
from applypilot.apply.lever.selectors import (
    APPLY_BUTTONS,
    CUSTOM_QUESTION,
    LEVER_HOST,
    RESUME_INPUT,
    STANDARD_INPUTS,
    SUBMIT_BUTTONS,
)
from applypilot.config import RESUME_PDF_PATH, load_profile
from applypilot.database import get_connection

log = logging.getLogger(__name__)

REVIEW_WAIT_MS = 30 * 60 * 1000  # 30 minutes


@dataclass
class FillResult:
    ok: bool
    apply_url: str
    job_url: str | None = None
    title: str | None = None
    filled_fields: list[str] = field(default_factory=list)
    unanswered_questions: list[str] = field(default_factory=list)
    error: str | None = None
    submitted: bool = False


def is_lever_url(url: str) -> bool:
    return LEVER_HOST in (url or "").lower()


def normalize_lever_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if LEVER_HOST not in (parsed.netloc or "").lower():
        return url
    path = parsed.path.rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{path}"


def resolve_resume_pdf(tailored_resume_path: str | None = None) -> Path:
    if tailored_resume_path:
        p = Path(tailored_resume_path).expanduser()
        if p.suffix.lower() == ".pdf" and p.is_file():
            return p
        sibling = p.with_suffix(".pdf")
        if sibling.is_file():
            return sibling
    if RESUME_PDF_PATH.is_file():
        return RESUME_PDF_PATH
    raise FileNotFoundError(
        "No PDF resume found. Add ~/.applypilot/resume.pdf or run tailor/pdf stage."
    )


def fetch_lever_jobs(
    *,
    min_score: int = 7,
    limit: int = 10,
    url: str | None = None,
) -> list[dict[str, Any]]:
    conn = get_connection()
    if url:
        norm = normalize_lever_url(url)
        row = conn.execute(
            """
            SELECT url, title, application_url, tailored_resume_path, fit_score
            FROM jobs
            WHERE url = ? OR application_url = ? OR application_url LIKE ?
               OR application_url LIKE ?
            LIMIT 1
            """,
            (url, url, f"%{url}%", f"{norm}%"),
        ).fetchone()
        return [dict(row)] if row else []

    rows = conn.execute(
        """
        SELECT url, title, application_url, tailored_resume_path, fit_score
        FROM jobs
        WHERE (application_url LIKE '%jobs.lever.co%' OR url LIKE '%jobs.lever.co%')
          AND tailored_resume_path IS NOT NULL
          AND applied_at IS NULL
          AND (apply_status IS NULL OR apply_status = 'failed')
          AND fit_score >= ?
        ORDER BY fit_score DESC, url
        LIMIT ?
        """,
        (min_score, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def _first_visible(page: Page, selectors: list[str], timeout: int = 3000):
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.count() and loc.is_visible(timeout=timeout):
                return loc
        except PlaywrightTimeout:
            continue
        except Exception:
            continue
    return None


def _fill_input(page: Page, selectors: list[str], value: str) -> bool:
    if not value:
        return False
    loc = _first_visible(page, selectors)
    if not loc:
        return False
    loc.click()
    loc.fill(value)
    return True


def _open_application_form(page: Page) -> None:
    if page.locator('input[name="name"], input[name="email"]').count():
        return
    btn = _first_visible(page, APPLY_BUTTONS, timeout=8000)
    if btn:
        btn.click()
        page.wait_for_timeout(2000)


def _dismiss_cookie_banner(page: Page) -> None:
    for sel in (
        'button:has-text("ACCEPT")',
        'button:has-text("Accept")',
        'button:has-text("Accept all")',
        'button:has-text("DENY")',
        "#onetrust-accept-btn-handler",
    ):
        try:
            btn = page.locator(sel).first
            if btn.is_visible(timeout=1000):
                btn.click()
                page.wait_for_timeout(500)
                return
        except Exception:
            pass


def _block_label(block) -> str:
    label_el = block.locator(".application-label").first
    if label_el.count():
        return re.sub(r"[\*✱]", "", label_el.inner_text()).strip()
    return ""


def _fill_text_in_block(block, value: str) -> bool:
    if not value:
        return False
    for sel in ('textarea', 'input[type="text"]', 'input[type="email"]', 'input[type="number"]'):
        loc = block.locator(sel).first
        try:
            if loc.count() and loc.is_visible():
                if loc.input_value().strip():
                    return True
                loc.click()
                loc.fill(value)
                return True
        except Exception:
            continue
    return False


def _pick_select_option(block, profile: dict[str, Any], label: str) -> bool:
    select = block.locator("select").first
    if not select.count():
        return False
    personal = profile.get("personal") or {}
    city = (personal.get("city") or "").lower()
    country = (personal.get("country") or "").lower()
    options = select.locator("option")
    best_val = None
    for i in range(options.count()):
        opt = options.nth(i)
        val = opt.get_attribute("value") or ""
        text = (opt.inner_text() or "").strip()
        if not val or text.lower() == "select...":
            continue
        tl = text.lower()
        if city and city in tl:
            best_val = val
            break
        if "remote" in tl and "remote" in label.lower():
            best_val = val
            break
        if "india" in country and any(x in tl for x in ("delhi", "bangalore", "bengaluru", "mumbai", "india")):
            best_val = val
        if "singapore" in tl and "singapore" in country:
            best_val = val
    if best_val:
        select.select_option(value=best_val)
        return True
    return False


def _click_radio_in_block(block, choice: str) -> bool:
    try:
        label = block.locator(f'label:has(input[type="radio"][value="{choice}"])').first
        if label.count() and label.is_visible():
            label.click()
            return True
        radio = block.locator(f'input[type="radio"][value="{choice}"]').first
        if radio.count():
            radio.click(force=True)
            return True
    except Exception:
        pass
    return False


def _fill_application_questions(page: Page, profile: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Fill every Lever .application-question card by label."""
    filled: list[str] = []
    unanswered: list[str] = []
    blocks = page.locator(CUSTOM_QUESTION)
    seen_labels: set[str] = set()

    for i in range(blocks.count()):
        block = blocks.nth(i)
        label = _block_label(block)
        if not label or _norm_label(label) in seen_labels:
            continue
        seen_labels.add(_norm_label(label))

        if block.locator('input[type="file"]').count():
            continue

        answer = lever_answer_lookup(profile, label)
        short = label[:50] + ("..." if len(label) > 50 else "")

        if block.locator("select").count():
            if _pick_select_option(block, profile, label):
                filled.append(f"select:{short}")
            else:
                unanswered.append(label + " (pick location from dropdown manually)")
            continue

        if block.locator('input[type="radio"]').count():
            choice = answer if answer in ("Yes", "No") else (answer or "Yes")
            if _click_radio_in_block(block, choice):
                filled.append(f"radio:{short}")
            elif answer and len(answer) > 3:
                if _fill_text_in_block(block, answer):
                    filled.append(short)
                else:
                    unanswered.append(label)
            else:
                unanswered.append(label)
            continue

        if _fill_text_in_block(block, answer or ""):
            filled.append(short)
        elif answer:
            if _fill_text_in_block(block, answer):
                filled.append(short)
            else:
                unanswered.append(label)
        elif block.locator("textarea, input").count():
            unanswered.append(label)

    return filled, unanswered


def _fill_standard_fields(page: Page, profile: dict[str, Any]) -> list[str]:
    values = standard_field_values(profile)
    filled: list[str] = []
    for key, selectors in STANDARD_INPUTS.items():
        if _fill_input(page, selectors, values.get(key, "")):
            filled.append(key)
    return filled


def _upload_resume(page: Page, resume_path: Path) -> bool:
    for sel in RESUME_INPUT:
        loc = page.locator(sel).first
        try:
            if loc.count():
                loc.set_input_files(str(resume_path))
                page.wait_for_timeout(2500)
                return True
        except Exception:
            continue
    return False


def _norm_label(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().strip())


def _click_submit(page: Page) -> bool:
    btn = _first_visible(page, SUBMIT_BUTTONS, timeout=5000)
    if not btn:
        return False
    btn.click()
    page.wait_for_timeout(2000)
    return True


def _wait_for_user_review(page: Page, unanswered: list[str]) -> None:
    print("\n" + "=" * 60, flush=True)
    print("Lever form filled — CHECK THE BROWSER WINDOW.", flush=True)
    print("(If you don't see it, check behind other windows or your taskbar.)", flush=True)
    if unanswered:
        print("\nStill need manual answers:", flush=True)
        for q in unanswered:
            print(f"  • {q[:100]}", flush=True)
    print("\n1. Review the form and click SUBMIT APPLICATION", flush=True)
    print("2. Press Enter here to close the browser", flush=True)
    print("=" * 60 + "\n", flush=True)
    try:
        page.bring_to_front()
    except Exception:
        pass
    if sys.stdin.isatty():
        try:
            input()
        except EOFError:
            page.wait_for_timeout(REVIEW_WAIT_MS)
    else:
        print(f"Non-interactive terminal — browser stays open for {REVIEW_WAIT_MS // 60000} min.", flush=True)
        page.wait_for_timeout(REVIEW_WAIT_MS)


def fill_lever_job(
    apply_url: str,
    *,
    profile: dict[str, Any] | None = None,
    resume_path: Path | None = None,
    submit: bool = False,
    headless: bool = False,
    pause_for_review: bool = True,
) -> FillResult:
    apply_url = normalize_lever_url(apply_url)
    if not is_lever_url(apply_url):
        return FillResult(ok=False, apply_url=apply_url, error="not_a_lever_url")

    if headless and pause_for_review and not submit:
        log.warning("--headless skips review; use visible browser (default) to see the form.")

    profile = profile or load_profile()
    if resume_path is None:
        resume_path = resolve_resume_pdf()

    from playwright.sync_api import sync_playwright

    filled: list[str] = []
    unanswered: list[str] = []

    try:
        with sync_playwright() as p:
            launch_kw = config.playwright_launch_kwargs(headless=headless)
            browser = p.chromium.launch(**launch_kw, slow_mo=80 if not headless else 0)
            context = browser.new_context(viewport={"width": 1280, "height": 900})
            page = context.new_page()
            page.set_default_timeout(45_000)

            log.info("Opening %s", apply_url)
            page.goto(apply_url, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(1500)
            _dismiss_cookie_banner(page)
            _open_application_form(page)
            page.wait_for_timeout(1500)
            _dismiss_cookie_banner(page)

            filled = _fill_standard_fields(page, profile)
            if not _upload_resume(page, resume_path):
                browser.close()
                return FillResult(
                    ok=False,
                    apply_url=apply_url,
                    filled_fields=filled,
                    error="resume_upload_failed",
                )
            filled.append("resume")

            card_filled, unanswered = _fill_application_questions(page, profile)
            filled.extend(card_filled)

            submitted = False
            if submit:
                submitted = _click_submit(page)
                if not submitted:
                    browser.close()
                    return FillResult(
                        ok=False,
                        apply_url=apply_url,
                        filled_fields=filled,
                        unanswered_questions=unanswered,
                        error="submit_button_not_found",
                    )
            elif pause_for_review and not headless:
                _wait_for_user_review(page, unanswered)

            browser.close()

        return FillResult(
            ok=True,
            apply_url=apply_url,
            filled_fields=filled,
            unanswered_questions=unanswered,
            submitted=submitted,
        )
    except Exception as e:
        log.exception("Lever fill failed")
        return FillResult(ok=False, apply_url=apply_url, error=str(e)[:200])


def run_fill_lever_batch(
    jobs: list[dict[str, Any]],
    *,
    submit: bool = False,
    headless: bool = False,
    mark_applied: bool = False,
) -> list[FillResult]:
    profile = load_profile()
    results: list[FillResult] = []

    for job in jobs:
        apply_url = normalize_lever_url(job.get("application_url") or job.get("url") or "")
        title = job.get("title") or apply_url
        print(f"\n--- {title} ---")

        try:
            resume = resolve_resume_pdf(job.get("tailored_resume_path"))
        except FileNotFoundError as e:
            results.append(
                FillResult(ok=False, apply_url=apply_url, job_url=job.get("url"), error=str(e))
            )
            continue

        result = fill_lever_job(
            apply_url,
            profile=profile,
            resume_path=resume,
            submit=submit,
            headless=headless,
            pause_for_review=not submit,
        )
        result.job_url = job.get("url")
        result.title = title
        results.append(result)

        if mark_applied and result.ok and submit:
            from applypilot.apply.launcher import mark_job

            mark_job(job["url"], "applied")

    return results
