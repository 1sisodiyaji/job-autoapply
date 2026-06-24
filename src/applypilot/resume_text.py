"""Extract plain text from resume PDFs for AI scoring."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)


def extract_pdf_text(pdf_path: Path) -> str:
    """Best-effort text extraction from a PDF file."""
    if not pdf_path.is_file():
        return ""

    try:
        proc = subprocess.run(
            ["pdftotext", "-layout", str(pdf_path), "-"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except FileNotFoundError:
        pass
    except Exception as e:
        log.debug("pdftotext failed: %s", e)

    try:
        from pypdf import PdfReader

        reader = PdfReader(str(pdf_path))
        parts: list[str] = []
        for page in reader.pages:
            text = page.extract_text() or ""
            if text.strip():
                parts.append(text.strip())
        return "\n\n".join(parts).strip()
    except ImportError:
        log.warning("Install pypdf for PDF→text: pip install pypdf")
    except Exception as e:
        log.warning("PDF text extraction failed for %s: %s", pdf_path, e)

    return ""


def ensure_resume_txt_from_pdf(pdf_path: Path, txt_path: Path) -> bool:
    """Write resume.txt from PDF if missing or PDF is newer."""
    if not pdf_path.is_file():
        return False
    if txt_path.is_file() and txt_path.stat().st_mtime >= pdf_path.stat().st_mtime:
        return True
    text = extract_pdf_text(pdf_path)
    if not text:
        return False
    txt_path.parent.mkdir(parents=True, exist_ok=True)
    txt_path.write_text(text, encoding="utf-8")
    log.info("Extracted resume text → %s (%d chars)", txt_path, len(text))
    return True
