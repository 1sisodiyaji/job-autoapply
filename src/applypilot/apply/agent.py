"""Auto-apply agent: Docker LLM + Playwright MCP (no Claude Code)."""

from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, Callable

from applypilot.apply.mcp_session import McpSession, format_tools_for_prompt, playwright_mcp_command
from applypilot.llm import get_client

logger = logging.getLogger(__name__)

_TOOL_JSON_RE = re.compile(r"\{[^{}]*\"tool\"[^{}]*\}", re.DOTALL)
_FINAL_JSON_RE = re.compile(r"\{[^{}]*\"final\"[^{}]*\}", re.DOTALL)
_RESULT_RE = re.compile(r"RESULT:(?:APPLIED|EXPIRED|CAPTCHA|LOGIN_ISSUE|FAILED[^\s]*)")


_AGENT_SYSTEM = """You are an autonomous job-application browser agent.

You control Chrome ONLY through MCP tools listed below.
Each turn output EXACTLY ONE JSON object on a single line — no markdown, no prose.

To run a tool:
{"tool": "<exact_tool_name>", "arguments": {<json object>}}

When finished (success or failure), output:
{"final": "RESULT:APPLIED"}
Use the exact RESULT codes from the user instructions (RESULT:FAILED:reason, etc.).

Rules:
- After navigation or major clicks, use browser_snapshot before filling fields.
- Prefer browser_fill_form for multiple fields at once.
- Keep tool arguments minimal and valid.
- If stuck after several attempts, end with an appropriate RESULT:FAILED:... code.
"""


def _max_turns() -> int:
    raw = os.environ.get("APPLY_MAX_TURNS", "40").strip()
    try:
        return max(5, int(raw))
    except ValueError:
        return 40


def _truncate(text: str, limit: int = 12000) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...[truncated]..."


def _parse_agent_action(text: str) -> dict[str, Any] | None:
    """Extract tool call or final result JSON from model output."""
    for pattern in (_FINAL_JSON_RE, _TOOL_JSON_RE):
        match = pattern.search(text)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                continue
    # Fallback: bare RESULT line
    for line in text.splitlines():
        line = line.strip()
        if _RESULT_RE.search(line):
            return {"final": line[line.index("RESULT") :].split()[0] if "RESULT" in line else line}
    result_match = _RESULT_RE.search(text)
    if result_match:
        return {"final": result_match.group(0)}
    return None


def run_apply_agent(
    agent_prompt: str,
    cdp_port: int,
    *,
    model: str | None = None,
    dry_run: bool = False,
    worker_dir: str | None = None,
    on_tool_use: Callable[[str], None] | None = None,
) -> tuple[str, str, dict[str, Any]]:
    """Run the LLM + Playwright MCP loop for one job.

    Returns:
        (status_string, full_transcript, stats)
    """
    from applypilot.llm import get_provider_info

    info = get_provider_info()
    model_name = model or info["model"]
    llm = get_client()
    cmd = playwright_mcp_command(cdp_port)
    stats: dict[str, Any] = {"turns": 0, "model": model_name, "provider": info["provider"]}
    transcript_parts: list[str] = []

    with McpSession(cmd, cwd=worker_dir) as mcp:
        tool_block = format_tools_for_prompt(mcp.tools)
        messages: list[dict[str, str]] = [
            {"role": "system", "content": f"{_AGENT_SYSTEM}\n\n{tool_block}"},
            {"role": "user", "content": agent_prompt},
        ]
        if dry_run:
            messages.append(
                {
                    "role": "user",
                    "content": "DRY RUN: do everything except clicking final Submit. End with RESULT:APPLIED if the form is ready.",
                }
            )

        final_text = ""
        for turn in range(_max_turns()):
            stats["turns"] = turn + 1
            reply = llm.chat(messages, temperature=0.1, max_tokens=2048)
            transcript_parts.append(f"[assistant turn {turn + 1}]\n{reply}")
            action = _parse_agent_action(reply)

            if not action:
                messages.append({"role": "assistant", "content": reply})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Invalid response. Reply with ONE JSON object only: "
                            '{"tool":"...", "arguments":{...}} or {"final":"RESULT:..."}'
                        ),
                    }
                )
                continue

            if "final" in action:
                final_text = str(action["final"]).strip()
                transcript_parts.append(f"[final] {final_text}")
                break

            tool_name = action.get("tool") or action.get("name")
            arguments = action.get("arguments") or action.get("args") or {}
            if not tool_name:
                messages.append({"role": "assistant", "content": reply})
                messages.append(
                    {"role": "user", "content": 'Missing "tool" key. Send {"tool":"...", "arguments":{...}}'}
                )
                continue

            desc = tool_name
            if isinstance(arguments, dict):
                if "url" in arguments:
                    desc = f"{tool_name} {str(arguments['url'])[:60]}"
                elif "ref" in arguments:
                    desc = f"{tool_name} {arguments.get('element', arguments.get('text', ''))}"[:50]
                elif "fields" in arguments:
                    desc = f"{tool_name} ({len(arguments['fields'])} fields)"
            if on_tool_use:
                on_tool_use(desc)

            try:
                tool_result = mcp.call_tool(tool_name, arguments if isinstance(arguments, dict) else {})
            except Exception as exc:
                tool_result = f"TOOL ERROR: {exc}"
                logger.warning("MCP tool %s failed: %s", tool_name, exc)

            transcript_parts.append(f"[tool {tool_name}]\n{_truncate(tool_result, 4000)}")
            messages.append({"role": "assistant", "content": reply})
            messages.append(
                {"role": "user", "content": f"Tool result for {tool_name}:\n{_truncate(tool_result)}"}
            )
            time.sleep(0.3)

    output = "\n\n".join(transcript_parts)
    if not final_text:
        return "failed:no_result_line", output, stats

    status = _map_final_to_status(final_text, output)
    return status, output, stats


def _map_final_to_status(final_text: str, output: str) -> str:
    text = final_text.upper()
    for code in ("APPLIED", "EXPIRED", "CAPTCHA", "LOGIN_ISSUE"):
        if f"RESULT:{code}" in text or f"RESULT:{code}" in output.upper():
            return code.lower()
    if "RESULT:FAILED" in final_text.upper() or "RESULT:FAILED" in output.upper():
        combined = final_text if "RESULT:FAILED" in final_text.upper() else output
        for line in combined.splitlines():
            if "RESULT:FAILED" in line.upper():
                reason = line.split("RESULT:FAILED:", 1)[-1].strip() if "RESULT:FAILED:" in line else "unknown"
                reason = re.sub(r'[*`"]+$', "", reason).strip()
                promote = {"captcha", "expired", "login_issue"}
                if reason.lower() in promote:
                    return reason.lower()
                return f"failed:{reason or 'unknown'}"
        return "failed:unknown"
    return "failed:no_result_line"
