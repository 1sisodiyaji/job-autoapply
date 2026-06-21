"""Minimal MCP stdio client for Playwright MCP (JSON-RPC + Content-Length framing)."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import threading
from typing import Any

from applypilot import config

logger = logging.getLogger(__name__)

_PROTOCOL_VERSION = "2024-11-05"


class McpError(RuntimeError):
    pass


class McpSession:
    """Talk to an MCP server over stdin/stdout."""

    def __init__(
        self,
        command: list[str],
        *,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
    ) -> None:
        self._command = command
        self._cwd = cwd
        self._env = env
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._next_id = 1
        self._tools: list[dict[str, Any]] | None = None

    def __enter__(self) -> McpSession:
        self.start()
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def start(self) -> None:
        if self._proc is not None:
            return
        self._proc = subprocess.Popen(
            self._command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=False,
            cwd=self._cwd,
            env=self._env,
        )
        self._initialize()

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    @property
    def tools(self) -> list[dict[str, Any]]:
        if self._tools is None:
            self._tools = self._list_tools()
        return self._tools

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> str:
        """Invoke an MCP tool and return text content."""
        result = self._request(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
        )
        if result.get("isError"):
            raise McpError(self._content_to_text(result.get("content", [])))
        return self._content_to_text(result.get("content", []))

    # -- protocol -----------------------------------------------------------

    def _initialize(self) -> None:
        self._request(
            "initialize",
            {
                "protocolVersion": _PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "applypilot", "version": "0.3.0"},
            },
        )
        self._notify("notifications/initialized", {})

    def _list_tools(self) -> list[dict[str, Any]]:
        result = self._request("tools/list", {})
        return list(result.get("tools", []))

    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            req_id = self._next_id
            self._next_id += 1
            self._send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "method": method,
                    "params": params,
                }
            )
            while True:
                msg = self._read_message()
                if msg is None:
                    raise McpError("MCP server closed the connection")
                if msg.get("id") == req_id:
                    if "error" in msg:
                        err = msg["error"]
                        raise McpError(f"{err.get('code')}: {err.get('message')}")
                    return msg.get("result", {})
                # Ignore notifications / unrelated messages

    def _notify(self, method: str, params: dict[str, Any]) -> None:
        with self._lock:
            self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def _send(self, payload: dict[str, Any]) -> None:
        if not self._proc or not self._proc.stdin:
            raise McpError("MCP process is not running")
        body = json.dumps(payload).encode("utf-8")
        header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
        self._proc.stdin.write(header)
        self._proc.stdin.write(body)
        self._proc.stdin.flush()

    def _read_message(self) -> dict[str, Any] | None:
        if not self._proc or not self._proc.stdout:
            return None
        stdout = self._proc.stdout
        while True:
            line = stdout.readline()
            if not line:
                return None
            text = line.decode("utf-8", errors="replace").strip()
            if not text:
                continue
            if not text.lower().startswith("content-length:"):
                continue
            length = int(text.split(":", 1)[1].strip())
            stdout.readline()  # blank line after header
            body = stdout.read(length)
            if not body:
                return None
            return json.loads(body.decode("utf-8"))

    @staticmethod
    def _content_to_text(content: list[dict[str, Any]]) -> str:
        parts: list[str] = []
        for block in content:
            if block.get("type") == "text":
                parts.append(block.get("text", ""))
            else:
                parts.append(json.dumps(block, ensure_ascii=False))
        return "\n".join(parts).strip()


def playwright_mcp_command(cdp_port: int) -> list[str]:
    """Build npx command to start Playwright MCP attached to Chrome CDP."""
    npx = shutil.which("npx")
    if not npx:
        raise FileNotFoundError("'npx' not found in PATH. Install Node.js for Playwright MCP.")
    viewport = config.DEFAULTS["viewport"]
    return [
        npx,
        "-y",
        "@playwright/mcp@latest",
        f"--cdp-endpoint=http://localhost:{cdp_port}",
        f"--viewport-size={viewport}",
    ]


def format_tools_for_prompt(tools: list[dict[str, Any]]) -> str:
    """Compact tool list for the LLM system prompt."""
    lines = ["Available MCP tools (use exact names):"]
    for tool in tools:
        name = tool.get("name", "")
        desc = (tool.get("description") or "").strip().replace("\n", " ")
        if len(desc) > 200:
            desc = desc[:197] + "..."
        lines.append(f"- {name}: {desc}")
    return "\n".join(lines)
