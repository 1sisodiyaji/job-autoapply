"""Auto-apply agent: browser-use + local Ollama (default), or legacy Playwright MCP."""

from __future__ import annotations

import logging
import os
import threading
from typing import Any, Callable

from applypilot.apply.agent_mcp import map_final_to_status, run_apply_agent_mcp
from applypilot.config import (
    apply_engine,
    apply_flash_mode,
    apply_llm_timeout,
    apply_ollama_num_ctx,
    apply_ollama_num_predict,
    apply_step_timeout,
    apply_use_vision,
    browser_session_kwargs,
    ollama_host,
    resolve_apply_model,
)

logger = logging.getLogger(__name__)

_BROWSER_USE_PREAMBLE = """You control a real web browser (navigate, click, type, scroll, upload files, switch tabs).
Follow the mission below. Use the exact PDF file paths given for resume/cover letter uploads.
Ignore references to MCP tool names (browser_navigate, etc.) — perform the equivalent browser actions directly.
When completely finished, your final answer MUST include exactly one line starting with:
RESULT:APPLIED  or  RESULT:FAILED:<reason>
Use the RESULT codes defined in the instructions (expired, captcha, login_issue, sso_required, etc.).
"""


def _max_steps() -> int:
    raw = os.environ.get("APPLY_MAX_STEPS", "60").strip()
    try:
        return max(10, int(raw))
    except ValueError:
        return 60


def _ollama_num_ctx() -> int:
    return apply_ollama_num_ctx()


def _build_browser_use_llm(model: str):
    from browser_use import ChatOllama

    timeout_raw = os.environ.get("LLM_TIMEOUT", "900").strip()
    try:
        timeout = float(timeout_raw)
    except ValueError:
        timeout = 900.0

    return ChatOllama(
        model=model,
        host=ollama_host(),
        timeout=timeout,
        ollama_options={
            "num_ctx": _ollama_num_ctx(),
            "num_predict": apply_ollama_num_predict(),
            "temperature": 0.1,
        },
    )


def _history_transcript(history: Any) -> str:
    parts: list[str] = []
    try:
        final = history.final_result()
        if final:
            parts.append(f"[final]\n{final}")
    except Exception:
        pass
    try:
        for item in history.extracted_content() or []:
            if item:
                parts.append(str(item))
    except Exception:
        pass
    try:
        for err in history.errors() or []:
            if err:
                parts.append(f"[error] {err}")
    except Exception:
        pass
    if parts:
        return "\n\n".join(parts)
    return str(history)


def _result_text_from_history(history: Any) -> str:
    final = ""
    try:
        final = (history.final_result() or "").strip()
    except Exception:
        pass
    if final:
        return final
    return _history_transcript(history)


def run_apply_agent_browser_use(
    agent_prompt: str,
    *,
    model: str | None = None,
    dry_run: bool = False,
    headless: bool = False,
    worker_dir: str | None = None,
    on_tool_use: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> tuple[str, str, dict[str, Any]]:
    from browser_use import Agent, BrowserSession

    from applypilot.llm import get_provider_info

    model_name = resolve_apply_model(model or "")
    info = get_provider_info()
    stats: dict[str, Any] = {
        "turns": 0,
        "model": model_name,
        "provider": info["provider"],
        "engine": "browser_use",
    }

    task = _BROWSER_USE_PREAMBLE + "\n\n" + agent_prompt
    if dry_run:
        task += (
            "\n\nDRY RUN: Fill and verify the form but do NOT click the final Submit/Apply button. "
            "End with RESULT:APPLIED when the form is ready to submit."
        )

    browser_session = BrowserSession(**browser_session_kwargs(headless=headless))
    llm = _build_browser_use_llm(model_name)

    async def _on_step_start(agent: Agent) -> None:
        if cancel_event and cancel_event.is_set():
            agent.state.stopped = True

    async def _on_step_end(agent: Agent) -> None:
        stats["turns"] = stats.get("turns", 0) + 1
        if on_tool_use:
            on_tool_use(f"browser step {stats['turns']}")
        if cancel_event and cancel_event.is_set():
            agent.state.stopped = True

    agent = Agent(
        task=task,
        llm=llm,
        browser_session=browser_session,
        llm_timeout=apply_llm_timeout(),
        step_timeout=apply_step_timeout(),
        use_vision=apply_use_vision(),
        flash_mode=apply_flash_mode(),
        use_thinking=False,
        use_judge=False,
        enable_planning=False,
        max_actions_per_step=3,
    )

    if cancel_event and cancel_event.is_set():
        return "skipped", "", stats

    logger.info(
        "browser-use agent starting (model=%s, headless=%s, max_steps=%d, "
        "llm_timeout=%ds, vision=%s, flash=%s)",
        model_name,
        headless,
        _max_steps(),
        apply_llm_timeout(),
        apply_use_vision(),
        apply_flash_mode(),
    )

    history = agent.run_sync(
        max_steps=_max_steps(),
        on_step_start=_on_step_start if cancel_event else None,
        on_step_end=_on_step_end,
    )
    output = _history_transcript(history)
    result_text = _result_text_from_history(history)

    if cancel_event and cancel_event.is_set():
        return "skipped", output, stats

    if not result_text.strip():
        return "failed:no_result_line", output, stats

    status = map_final_to_status(result_text, output)
    return status, output, stats


def run_apply_agent(
    agent_prompt: str,
    cdp_port: int = 0,
    *,
    model: str | None = None,
    dry_run: bool = False,
    headless: bool = False,
    worker_dir: str | None = None,
    on_tool_use: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> tuple[str, str, dict[str, Any]]:
    """Run auto-apply for one job (browser-use by default).

    Returns:
        (status_string, full_transcript, stats)
    """
    if apply_engine() == "mcp":
        if not cdp_port:
            raise ValueError("cdp_port required when APPLY_ENGINE=mcp")
        return run_apply_agent_mcp(
            agent_prompt,
            cdp_port,
            model=model,
            dry_run=dry_run,
            worker_dir=worker_dir,
            on_tool_use=on_tool_use,
        )

    return run_apply_agent_browser_use(
        agent_prompt,
        model=model,
        dry_run=dry_run,
        headless=headless,
        worker_dir=worker_dir,
        on_tool_use=on_tool_use,
        cancel_event=cancel_event,
    )
