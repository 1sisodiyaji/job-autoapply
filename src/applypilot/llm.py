"""
Unified LLM client for ApplyPilot.

Auto-detects provider from environment (priority order):
  LLM_URL / LLM_PROVIDER=local|docker  -> Docker Model Runner / OpenAI-compatible local endpoint
  GEMINI_API_KEY                       -> Google Gemini (default: gemini-2.0-flash)
  OPENAI_API_KEY                       -> OpenAI (default: gpt-4o-mini)

Set LLM_PROVIDER=gemini|openai|local|docker to force a specific backend.
LLM_MODEL env var overrides the model name for any provider.
"""

import logging
import os
import time

import httpx

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Provider detection
# ---------------------------------------------------------------------------

_DEFAULT_LOCAL_URL = "http://127.0.0.1:11434/v1"
_DEFAULT_LOCAL_MODEL = "smollm2:latest"


def _is_local_provider(provider: str, local_url: str, base_url: str = "") -> bool:
    """True when using a local OpenAI-compatible endpoint (Docker Model Runner, etc.)."""
    if provider in ("local", "docker", "dmr", "ollama"):
        return True
    url = local_url or base_url
    return bool(url) and provider not in ("gemini", "openai")


def _detect_provider() -> tuple[str, str, str]:
    """Return (base_url, model, api_key) based on environment variables.

    Reads env at call time (not module import time) so that load_env() called
    in _bootstrap() is always visible here.

    Local/Docker Model Runner is preferred when LLM_URL is set or LLM_PROVIDER=local|docker.
    """
    provider = os.environ.get("LLM_PROVIDER", "").strip().lower()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    local_url = os.environ.get("LLM_URL", "").strip()
    model_override = os.environ.get("LLM_MODEL", "").strip()

    use_local = _is_local_provider(provider, local_url)

    if use_local:
        return (
            (local_url or _DEFAULT_LOCAL_URL).rstrip("/"),
            model_override or _DEFAULT_LOCAL_MODEL,
            os.environ.get("LLM_API_KEY", "local"),
        )

    if provider == "openai" or (openai_key and provider != "gemini"):
        return (
            "https://api.openai.com/v1",
            model_override or "gpt-4o-mini",
            openai_key,
        )

    if provider == "gemini" or gemini_key:
        return (
            "https://generativelanguage.googleapis.com/v1beta/openai",
            model_override or "gemini-2.0-flash",
            gemini_key,
        )

    if local_url:
        return (
            local_url.rstrip("/"),
            model_override or _DEFAULT_LOCAL_MODEL,
            os.environ.get("LLM_API_KEY", "local"),
        )

    raise RuntimeError(
        "No LLM provider configured. "
        "Set LLM_URL (Docker Model Runner), GEMINI_API_KEY, or OPENAI_API_KEY in ~/.applypilot/.env"
    )


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------

_MAX_RETRIES = 5
_DEFAULT_CLOUD_TIMEOUT = 120  # seconds
_DEFAULT_LOCAL_TIMEOUT = 300  # seconds — local CPU inference can be slow


def _resolve_timeout() -> float:
    """Return LLM HTTP timeout in seconds (env: LLM_TIMEOUT)."""
    raw = os.environ.get("LLM_TIMEOUT", "").strip()
    if raw:
        return float(raw)

    provider = os.environ.get("LLM_PROVIDER", "").strip().lower()
    local_url = os.environ.get("LLM_URL", "").strip()
    if _is_local_provider(provider, local_url):
        return _DEFAULT_LOCAL_TIMEOUT
    return _DEFAULT_CLOUD_TIMEOUT

# Base wait on first 429/503 (doubles each retry, caps at 60s).
# Gemini free tier is 15 RPM = 4s minimum between requests; 10s gives headroom.
_RATE_LIMIT_BASE_WAIT = 10


_GEMINI_COMPAT_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
_GEMINI_NATIVE_BASE = "https://generativelanguage.googleapis.com/v1beta"


class LLMClient:
    """Thin LLM client supporting OpenAI-compatible and native Gemini endpoints.

    For Gemini keys, starts on the OpenAI-compat layer. On a 403 (which
    happens with preview/experimental models not exposed via compat), it
    automatically switches to the native generateContent API and stays there
    for the lifetime of the process.
    """

    def __init__(self, base_url: str, model: str, api_key: str) -> None:
        self.base_url = base_url
        self.model = model
        self.api_key = api_key
        self._client = httpx.Client(timeout=_resolve_timeout())
        # True once we've confirmed the native Gemini API works for this model
        self._use_native_gemini: bool = False
        self._is_gemini: bool = base_url.startswith(_GEMINI_COMPAT_BASE)

    # -- Native Gemini API --------------------------------------------------

    def _chat_native_gemini(
        self,
        messages: list[dict],
        temperature: float,
        max_tokens: int,
    ) -> str:
        """Call the native Gemini generateContent API.

        Used automatically when the OpenAI-compat endpoint returns 403,
        which happens for preview/experimental models not exposed via compat.

        Converts OpenAI-style messages to Gemini's contents/systemInstruction
        format transparently.
        """
        contents: list[dict] = []
        system_parts: list[dict] = []

        for msg in messages:
            role = msg["role"]
            text = msg.get("content", "")
            if role == "system":
                system_parts.append({"text": text})
            elif role == "user":
                contents.append({"role": "user", "parts": [{"text": text}]})
            elif role == "assistant":
                # Gemini uses "model" instead of "assistant"
                contents.append({"role": "model", "parts": [{"text": text}]})

        payload: dict = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": system_parts}

        url = f"{_GEMINI_NATIVE_BASE}/models/{self.model}:generateContent"
        resp = self._client.post(
            url,
            json=payload,
            headers={"Content-Type": "application/json"},
            params={"key": self.api_key},
        )
        resp.raise_for_status()
        data = resp.json()
        return data["candidates"][0]["content"]["parts"][0]["text"]

    # -- OpenAI-compat API --------------------------------------------------

    def _chat_compat(
        self,
        messages: list[dict],
        temperature: float,
        max_tokens: int,
    ) -> str:
        """Call the OpenAI-compatible endpoint."""
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        resp = self._client.post(
            f"{self.base_url}/chat/completions",
            json=payload,
            headers=headers,
        )

        # 403 on Gemini compat = model not available on compat layer.
        # Raise a specific sentinel so chat() can switch to native API.
        if resp.status_code == 403 and self._is_gemini:
            raise _GeminiCompatForbidden(resp)

        return self._handle_compat_response(resp)

    @staticmethod
    def _handle_compat_response(resp: httpx.Response) -> str:
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]

    # -- public API ---------------------------------------------------------

    def chat(
        self,
        messages: list[dict],
        temperature: float = 0.0,
        max_tokens: int = 4096,
    ) -> str:
        """Send a chat completion request and return the assistant message text."""
        # Qwen3 optimization: prepend /no_think to skip chain-of-thought
        # reasoning, saving tokens on structured extraction tasks.
        if "qwen" in self.model.lower() and messages:
            first = messages[0]
            if first.get("role") == "user" and not first["content"].startswith("/no_think"):
                messages = [{"role": first["role"], "content": f"/no_think\n{first['content']}"}] + messages[1:]

        for attempt in range(_MAX_RETRIES):
            try:
                # Route to native Gemini if we've already confirmed it's needed
                if self._use_native_gemini:
                    return self._chat_native_gemini(messages, temperature, max_tokens)

                return self._chat_compat(messages, temperature, max_tokens)

            except _GeminiCompatForbidden as exc:
                # Model not available on OpenAI-compat layer — switch to native.
                log.warning(
                    "Gemini compat endpoint returned 403 for model '%s'. "
                    "Switching to native generateContent API. "
                    "(Preview/experimental models are often compat-only on native.)",
                    self.model,
                )
                self._use_native_gemini = True
                # Retry immediately with native — don't count as a rate-limit wait
                try:
                    return self._chat_native_gemini(messages, temperature, max_tokens)
                except httpx.HTTPStatusError as native_exc:
                    raise RuntimeError(
                        f"Both Gemini endpoints failed. Compat: 403 Forbidden. "
                        f"Native: {native_exc.response.status_code} — "
                        f"{native_exc.response.text[:200]}"
                    ) from native_exc

            except httpx.HTTPStatusError as exc:
                resp = exc.response
                if resp.status_code in (429, 503) and attempt < _MAX_RETRIES - 1:
                    # Respect Retry-After header if provided (Gemini sends this).
                    retry_after = (
                        resp.headers.get("Retry-After")
                        or resp.headers.get("X-RateLimit-Reset-Requests")
                    )
                    if retry_after:
                        try:
                            wait = float(retry_after)
                        except (ValueError, TypeError):
                            wait = _RATE_LIMIT_BASE_WAIT * (2 ** attempt)
                    else:
                        wait = min(_RATE_LIMIT_BASE_WAIT * (2 ** attempt), 60)

                    if _is_local_provider(
                        os.environ.get("LLM_PROVIDER", "").lower(),
                        os.environ.get("LLM_URL", ""),
                        self.base_url,
                    ):
                        rate_tip = (
                            "Local model rate limit — increase LLM_DELAY_SECONDS or LLM_TIMEOUT."
                        )
                    elif self._is_gemini:
                        rate_tip = (
                            "Gemini free tier ≈ 15 RPM — increase LLM_DELAY_SECONDS or use a paid tier."
                        )
                    else:
                        rate_tip = "Consider increasing LLM_DELAY_SECONDS or switching provider."

                    log.warning(
                        "LLM rate limited (HTTP %s via %s). Waiting %ds before retry %d/%d. %s",
                        resp.status_code,
                        self.base_url,
                        wait,
                        attempt + 1,
                        _MAX_RETRIES,
                        rate_tip,
                    )
                    time.sleep(wait)
                    continue
                raise

            except httpx.TimeoutException:
                if attempt < _MAX_RETRIES - 1:
                    wait = min(_RATE_LIMIT_BASE_WAIT * (2 ** attempt), 60)
                    log.warning(
                        "LLM request timed out, retrying in %ds (attempt %d/%d)",
                        wait, attempt + 1, _MAX_RETRIES,
                    )
                    time.sleep(wait)
                    continue
                raise

        raise RuntimeError("LLM request failed after all retries")

    def ask(self, prompt: str, **kwargs) -> str:
        """Convenience: single user prompt -> assistant response."""
        return self.chat([{"role": "user", "content": prompt}], **kwargs)

    def close(self) -> None:
        self._client.close()


class _GeminiCompatForbidden(Exception):
    """Sentinel: Gemini OpenAI-compat returned 403. Switch to native API."""
    def __init__(self, response: httpx.Response) -> None:
        self.response = response
        super().__init__(f"Gemini compat 403: {response.text[:200]}")


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_instance: LLMClient | None = None
_pending_reset = False


def reset_client(*, force: bool = False) -> bool:
    """Clear the cached LLM client (call after .env changes).

    When a pipeline is active, the reset is deferred until it finishes unless
    force=True. Returns True if reset happened now, False if deferred.
    """
    global _instance, _pending_reset
    if not force:
        from applypilot.pipeline_guard import is_pipeline_active

        if is_pipeline_active():
            _pending_reset = True
            log.info("LLM client reset deferred — pipeline active")
            return False
    _pending_reset = False
    if _instance is not None:
        _instance.close()
    _instance = None
    return True


def apply_pending_reset() -> None:
    """Apply a deferred client reset after pipeline finishes."""
    global _pending_reset
    if _pending_reset:
        log.info("Applying deferred LLM client reset")
        reset_client(force=True)


def get_client() -> LLMClient:
    """Return (or create) the module-level LLMClient singleton."""
    global _instance
    if _instance is None:
        base_url, model, api_key = _detect_provider()
        log.info("LLM provider: %s  model: %s", base_url, model)
        _instance = LLMClient(base_url, model, api_key)
    return _instance


def get_provider_info() -> dict[str, str]:
    """Return active LLM provider details for health checks / UI."""
    base_url, model, _ = _detect_provider()
    provider = os.environ.get("LLM_PROVIDER", "").strip().lower()
    if _is_local_provider(provider, os.environ.get("LLM_URL", ""), base_url):
        if "12434" in base_url or "engines/v1" in base_url:
            name = "docker-model"
        elif "11434" in base_url or provider == "ollama":
            name = "ollama"
        else:
            name = "local"
    elif "generativelanguage" in base_url:
        name = "gemini"
    elif "openai.com" in base_url:
        name = "openai"
    else:
        name = "local"
    return {"provider": name, "base_url": base_url, "model": model}
