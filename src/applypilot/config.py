"""ApplyPilot configuration: paths, platform detection, user data."""

import os
import platform
import shutil
from pathlib import Path

# User data directory — all user-specific files live here
APP_DIR = Path(os.environ.get("APPLYPILOT_DIR", Path.home() / ".applypilot"))

# Core paths
DB_PATH = APP_DIR / "applypilot.db"
PROFILE_PATH = APP_DIR / "profile.json"
RESUME_PATH = APP_DIR / "resume.txt"
RESUME_PDF_PATH = APP_DIR / "resume.pdf"
SEARCH_CONFIG_PATH = APP_DIR / "searches.yaml"
ENV_PATH = APP_DIR / ".env"

# Generated output
TAILORED_DIR = APP_DIR / "tailored_resumes"
COVER_LETTER_DIR = APP_DIR / "cover_letters"
LOG_DIR = APP_DIR / "logs"

# Chrome worker isolation
CHROME_WORKER_DIR = APP_DIR / "chrome-workers"
APPLY_WORKER_DIR = APP_DIR / "apply-workers"

# Package-shipped config (YAML registries)
PACKAGE_DIR = Path(__file__).parent
CONFIG_DIR = PACKAGE_DIR / "config"


def get_chrome_path() -> str:
    """Auto-detect Chrome/Chromium executable path, cross-platform.

    Override with CHROME_PATH environment variable.
    """
    env_path = os.environ.get("CHROME_PATH")
    if env_path and Path(env_path).exists():
        return env_path

    system = platform.system()

    if system == "Windows":
        candidates = [
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        ]
    elif system == "Darwin":
        candidates = [
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
        ]
    else:  # Linux
        candidates = []
        for name in ("google-chrome", "google-chrome-stable", "chromium-browser", "chromium"):
            found = shutil.which(name)
            if found:
                candidates.append(Path(found))

    for c in candidates:
        if c and c.exists():
            return str(c)

    # Fall back to PATH search
    for name in ("google-chrome", "google-chrome-stable", "chromium-browser", "chromium", "chrome"):
        found = shutil.which(name)
        if found:
            return found

    raise FileNotFoundError(
        "Chrome/Chromium not found. Install Chrome or set CHROME_PATH environment variable."
    )


def get_chrome_user_data() -> Path:
    """Default Chrome user data directory, cross-platform."""
    system = platform.system()
    if system == "Windows":
        return Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "User Data"
    elif system == "Darwin":
        return Path.home() / "Library" / "Application Support" / "Google" / "Chrome"
    else:
        return Path.home() / ".config" / "google-chrome"


def playwright_launch_kwargs(**overrides) -> dict:
    """Kwargs for ``playwright.chromium.launch``.

    Uses installed Google Chrome when available so Playwright works on platforms
    without bundled Chromium builds (e.g. Ubuntu 26.04).
    """
    opts = dict(overrides)
    if "channel" not in opts and "executable_path" not in opts:
        try:
            get_chrome_path()
            opts["channel"] = "chrome"
        except FileNotFoundError:
            pass
    return opts


def resolve_apply_model(model: str) -> str:
    """Return the LLM model name for auto-apply (APPLY_LLM_MODEL or LLM_MODEL)."""
    return (
        (model or "").strip()
        or os.environ.get("APPLY_LLM_MODEL", "").strip()
        or os.environ.get("LLM_MODEL", "").strip()
        or "smollm2:latest"
    )


def apply_llm_timeout() -> int:
    """Per-step LLM timeout for browser-use (separate from ChatOllama HTTP timeout)."""
    raw = os.environ.get("APPLY_LLM_TIMEOUT", os.environ.get("LLM_TIMEOUT", "180")).strip()
    try:
        return max(60, int(float(raw)))
    except ValueError:
        return 180


def apply_step_timeout() -> int:
    raw = os.environ.get("APPLY_STEP_TIMEOUT", "").strip()
    if raw:
        try:
            return max(90, int(float(raw)))
        except ValueError:
            pass
    return apply_llm_timeout() + 60


def apply_use_vision() -> bool:
    """Screenshots in prompts — off by default for local/small Ollama models."""
    flag = os.environ.get("APPLY_USE_VISION", "0").strip().lower()
    return flag in ("1", "true", "yes", "on")


def apply_flash_mode() -> bool:
    """browser-use fast mode — shorter prompts, fewer tokens."""
    flag = os.environ.get("APPLY_FLASH_MODE", "1").strip().lower()
    return flag in ("1", "true", "yes", "on")


def apply_ollama_num_ctx() -> int:
    raw = os.environ.get("APPLY_OLLAMA_NUM_CTX", os.environ.get("OLLAMA_NUM_CTX", "4096")).strip()
    try:
        return max(2048, int(raw))
    except ValueError:
        return 4096


def apply_ollama_num_predict() -> int:
    """Cap generated tokens per step — helps small models finish faster."""
    raw = os.environ.get("APPLY_OLLAMA_NUM_PREDICT", "512").strip()
    try:
        return max(128, int(raw))
    except ValueError:
        return 512


def apply_engine() -> str:
    """Auto-apply backend: browser_use (default) or legacy mcp."""
    return os.environ.get("APPLY_ENGINE", "browser_use").strip().lower()


def ollama_host() -> str | None:
    """Ollama base URL without /v1 suffix (for browser-use ChatOllama)."""
    url = os.environ.get("LLM_URL", "").strip()
    if not url:
        return "http://127.0.0.1:11434"
    return url.rstrip("/").removesuffix("/v1")


def browser_session_kwargs(headless: bool) -> dict:
    """BrowserSession options for browser-use auto-apply."""
    kwargs: dict = {"headless": headless}
    try:
        kwargs["executable_path"] = get_chrome_path()
    except FileNotFoundError:
        pass
    return kwargs


def ensure_dirs():
    """Create all required directories."""
    for d in [APP_DIR, TAILORED_DIR, COVER_LETTER_DIR, LOG_DIR, CHROME_WORKER_DIR, APPLY_WORKER_DIR]:
        d.mkdir(parents=True, exist_ok=True)


def load_profile() -> dict:
    """Load user profile from ~/.applypilot/profile.json."""
    import json
    if not PROFILE_PATH.exists():
        raise FileNotFoundError(
            f"Profile not found at {PROFILE_PATH}. Run `applypilot init` first."
        )
    return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))


def load_search_config() -> dict:
    """Load search configuration from ~/.applypilot/searches.yaml."""
    import yaml
    if not SEARCH_CONFIG_PATH.exists():
        # Fall back to package-shipped example
        example = CONFIG_DIR / "searches.example.yaml"
        if example.exists():
            return yaml.safe_load(example.read_text(encoding="utf-8"))
        return {}
    return yaml.safe_load(SEARCH_CONFIG_PATH.read_text(encoding="utf-8"))


def load_sites_config() -> dict:
    """Load sites.yaml configuration (sites list, manual_ats, blocked, etc.)."""
    import yaml
    path = CONFIG_DIR / "sites.yaml"
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def is_manual_ats(url: str | None) -> bool:
    """Check if a URL routes through an ATS that requires manual application."""
    if not url:
        return False
    sites_cfg = load_sites_config()
    domains = sites_cfg.get("manual_ats", [])
    url_lower = url.lower()
    return any(domain in url_lower for domain in domains)


def load_blocked_sites() -> tuple[set[str], list[str]]:
    """Load blocked sites and URL patterns from sites.yaml.

    Returns:
        (blocked_site_names, blocked_url_patterns)
    """
    cfg = load_sites_config()
    blocked = cfg.get("blocked", {})
    sites = set(blocked.get("sites", []))
    patterns = blocked.get("url_patterns", [])
    return sites, patterns


def load_blocked_sso() -> list[str]:
    """Load blocked SSO domains from sites.yaml."""
    cfg = load_sites_config()
    return cfg.get("blocked_sso", [])


def load_base_urls() -> dict[str, str | None]:
    """Load site base URLs for URL resolution from sites.yaml."""
    cfg = load_sites_config()
    return cfg.get("base_urls", {})


# ---------------------------------------------------------------------------
# Default values — referenced across modules instead of magic numbers
# ---------------------------------------------------------------------------

DEFAULTS = {
    "min_score": 7,
    "max_apply_attempts": 3,
    "max_tailor_attempts": 5,
    "poll_interval": 60,
    "apply_timeout": 300,
    "viewport": "1280x900",
}


# Project .env may override these keys when running from a repo (not runtime state).
_PROJECT_ENV_OVERRIDE_KEYS = frozenset({
    "LLM_PROVIDER",
    "LLM_URL",
    "LLM_MODEL",
    "APPLY_LLM_MODEL",
    "LLM_TIMEOUT",
    "LLM_DELAY_SECONDS",
    "OLLAMA_NUM_CTX",
    "USE_BASE_RESUME",
    "AUTO_APPLY_ENABLED",
    "SCHEDULE_ENABLED",
    "APPLY_ENGINE",
    "APPLY_MAX_STEPS",
    "APPLY_LLM_TIMEOUT",
    "APPLY_USE_VISION",
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "CAPSOLVER_API_KEY",
    "REPORT_EMAIL_EXTRA",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USER",
    "SMTP_PASSWORD",
    "SMTP_FROM",
    "EMAIL_REPORT_ENABLED",
    "REPORT_EMAIL_TO",
})


def load_env():
    """Load ~/.applypilot/.env, then optional project .env for dev keys only."""
    from dotenv import dotenv_values, load_dotenv

    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)

    cwd_env = Path.cwd() / ".env"
    if cwd_env.is_file() and cwd_env.resolve() != ENV_PATH.resolve():
        for key, value in dotenv_values(cwd_env).items():
            if value is not None and key in _PROJECT_ENV_OVERRIDE_KEYS:
                os.environ[key] = value

    load_dotenv(override=False)


def _parse_env_file(path: Path | None = None) -> dict[str, str]:
    """Read key=value pairs from the ApplyPilot .env file."""
    p = path or ENV_PATH
    if not p.exists():
        return {}
    result: dict[str, str] = {}
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        result[key.strip()] = value.strip().strip('"').strip("'")
    return result


def _env_get(key: str, default: str = "") -> str:
    """Prefer os.environ; fall back to ~/.applypilot/.env on disk."""
    val = os.environ.get(key, "").strip()
    if val and val != "***":
        return val
    file_val = _parse_env_file().get(key, "").strip()
    if file_val and file_val != "***":
        os.environ[key] = file_val
        return file_val
    return default


def auto_apply_enabled() -> bool:
    """When false, hide/disable AI browser auto-apply UI."""
    flag = os.environ.get("AUTO_APPLY_ENABLED", "0").strip().lower()
    if flag in ("0", "false", "no", "off"):
        return False
    if flag in ("1", "true", "yes", "on"):
        return True
    return get_tier() >= 3


def schedule_enabled() -> bool:
    flag = os.environ.get("SCHEDULE_ENABLED", "1").strip().lower()
    return flag in ("1", "true", "yes", "on")


def schedule_interval_hours() -> float:
    raw = os.environ.get("SCHEDULE_INTERVAL_HOURS", "5").strip()
    try:
        return max(0.5, float(raw))
    except ValueError:
        return 5.0


def schedule_clear_before_run() -> bool:
    flag = os.environ.get("SCHEDULE_CLEAR_BEFORE_RUN", "0").strip().lower()
    return flag in ("1", "true", "yes", "on")


def schedule_run_on_startup() -> bool:
    """When false (default), restarting the web server does not wipe DB or re-run pipeline."""
    flag = os.environ.get("SCHEDULE_RUN_ON_STARTUP", "0").strip().lower()
    return flag in ("1", "true", "yes", "on")


def report_email_enabled() -> bool:
    flag = os.environ.get("EMAIL_REPORT_ENABLED", "1").strip().lower()
    return flag in ("1", "true", "yes", "on")


def smtp_host() -> str:
    return _env_get("SMTP_HOST", "smtp.gmail.com")


def smtp_port() -> int:
    raw = _env_get("SMTP_PORT", "587")
    try:
        return int(raw)
    except ValueError:
        return 587


def smtp_user() -> str:
    return _env_get("SMTP_USER")


def smtp_password() -> str:
    return _env_get("SMTP_PASSWORD").replace(" ", "")


def smtp_from() -> str:
    return _env_get("SMTP_FROM") or smtp_user()


def report_email_to() -> str:
    addrs = report_email_recipients()
    return addrs[0] if addrs else ""


def report_email_recipients() -> list[str]:
    """Primary + extra report inboxes (comma-separated in env)."""
    raw_primary = _env_get("REPORT_EMAIL_TO")
    raw_extra = _env_get("REPORT_EMAIL_EXTRA")
    addrs: list[str] = []
    for raw in (raw_primary, raw_extra):
        for part in raw.replace(";", ",").split(","):
            part = part.strip()
            if part and part not in addrs:
                addrs.append(part)
    if addrs:
        return addrs
    try:
        fallback = load_profile().get("personal", {}).get("email", "")
        return [fallback] if fallback else []
    except Exception:
        return []


def smtp_config_status() -> dict[str, bool | str]:
    """Which SMTP fields are set (for UI / diagnostics)."""
    load_env()
    return {
        "host": bool(smtp_host()),
        "user": bool(smtp_user()),
        "password": bool(smtp_password()),
        "to": bool(report_email_recipients()),
        "configured": bool(smtp_host() and smtp_user() and smtp_password() and report_email_recipients()),
        "report_to": ", ".join(report_email_recipients()),
        "env_path": str(ENV_PATH),
    }


def scheduled_pipeline_stages() -> list[str]:
    """Pipeline stages for scheduled runs (apply runs separately if enabled)."""
    from applypilot.scoring.base_resume import use_base_resume

    default = "discover,enrich,score,tailor,pdf,report"
    raw = os.environ.get("SCHEDULE_PIPELINE_STAGES", default).strip()
    stages = [s.strip() for s in raw.split(",") if s.strip()]
    if use_base_resume() and "pdf" in stages:
        stages = [s for s in stages if s != "pdf"]
    return stages


def schedule_min_score() -> int:
    raw = os.environ.get("SCHEDULE_MIN_SCORE", "7").strip()
    try:
        return max(1, min(10, int(raw)))
    except ValueError:
        return 7


def autopilot_enabled() -> bool:
    """Run full cycle (pipeline + apply) on schedule / loop."""
    flag = os.environ.get("AUTOPILOT_ENABLED", "").strip().lower()
    return flag in ("1", "true", "yes", "on")


def autopilot_restart_when_done() -> bool:
    """After apply queue finishes, start a new cycle (clear + discover)."""
    flag = os.environ.get("AUTOPILOT_RESTART_WHEN_DONE", "1").strip().lower()
    return flag in ("1", "true", "yes", "on")


def autopilot_cooldown_seconds() -> int:
    """Pause between autopilot cycles when restart is enabled."""
    raw = os.environ.get("AUTOPILOT_COOLDOWN_SECONDS", "120").strip()
    try:
        return max(30, int(raw))
    except ValueError:
        return 120


# ---------------------------------------------------------------------------
# Tier system — feature gating by installed dependencies
# ---------------------------------------------------------------------------

TIER_LABELS = {
    1: "Discovery",
    2: "AI Scoring & Tailoring",
    3: "Full Auto-Apply",
}

TIER_COMMANDS: dict[int, list[str]] = {
    1: ["init", "run discover", "run enrich", "status", "dashboard"],
    2: ["run score", "run tailor", "run cover", "run pdf", "run"],
    3: ["apply"],
}


def get_tier() -> int:
    """Detect the current tier based on available dependencies.

    Tier 1 (Discovery):            Python + pip
    Tier 2 (AI Scoring & Tailoring): + LLM (Ollama URL or API key)
    Tier 3 (Full Auto-Apply):       + browser-use + LLM (or legacy MCP + Chrome + npx)
    """
    load_env()

    has_llm = any(os.environ.get(k) for k in ("GEMINI_API_KEY", "OPENAI_API_KEY", "LLM_URL"))
    if not has_llm:
        return 1

    if apply_engine() == "mcp":
        has_npx = shutil.which("npx") is not None
        try:
            get_chrome_path()
            has_chrome = True
        except FileNotFoundError:
            has_chrome = False
        if has_npx and has_chrome:
            return 3
        return 2

    try:
        import browser_use  # noqa: F401
        return 3
    except ImportError:
        return 2


def check_tier(required: int, feature: str) -> None:
    """Raise SystemExit with a clear message if the current tier is too low.

    Args:
        required: Minimum tier needed (1, 2, or 3).
        feature: Human-readable description of the feature being gated.
    """
    current = get_tier()
    if current >= required:
        return

    from rich.console import Console
    _console = Console(stderr=True)

    missing: list[str] = []
    if required >= 2 and not any(os.environ.get(k) for k in ("GEMINI_API_KEY", "OPENAI_API_KEY", "LLM_URL")):
        missing.append("LLM API key — run [bold]applypilot init[/bold] or set GEMINI_API_KEY")
    if required >= 3:
        if apply_engine() == "mcp":
            if not shutil.which("npx"):
                missing.append("Node.js / npx — needed for Playwright MCP (APPLY_ENGINE=mcp)")
            try:
                get_chrome_path()
            except FileNotFoundError:
                missing.append("Chrome/Chromium — install or set CHROME_PATH")
        else:
            try:
                import browser_use  # noqa: F401
            except ImportError:
                missing.append("browser-use — run [bold]pip install -e .[/bold]")

    _console.print(
        f"\n[red]'{feature}' requires {TIER_LABELS.get(required, f'Tier {required}')} (Tier {required}).[/red]\n"
        f"Current tier: {TIER_LABELS.get(current, f'Tier {current}')} (Tier {current})."
    )
    if missing:
        _console.print("\n[yellow]Missing:[/yellow]")
        for m in missing:
            _console.print(f"  - {m}")
    _console.print()
    raise SystemExit(1)
