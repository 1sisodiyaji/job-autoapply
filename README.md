# ApplyPilot

Fetch jobs for your role, rank them against your CV, AI-tailor a resume per job (or mark **No**), then **email you the ranked list** with PDF attachments.

Config and data: `~/.applypilot/` (SQLite DB, profile, resume, `.env`).

## Flow

1. **Discover** — JobSpy from `searches.yaml` (your role & constraints)
2. **Score** — local LLM ranks fit 1–10 vs your CV
3. **Tailor** — new resume per eligible job; failed jobs show **No** in report
4. **PDF** — tailored resumes converted to PDF
5. **Email** — ranked table sent to `REPORT_EMAIL_TO` with PDFs attached

## Email setup (Gmail)

```env
EMAIL_REPORT_ENABLED=1
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=you@gmail.com
SMTP_PASSWORD=your-16-char-app-password
REPORT_EMAIL_TO=you@gmail.com
```

Create an app password: Google Account → Security → 2-Step Verification → App passwords.

## Commands

```bash
applypilot serve              # Web UI http://127.0.0.1:8080
applypilot run discover enrich score tailor pdf report
applypilot report             # Email current ranked list only
```


Config and data live in:

- **Windows:** `%USERPROFILE%\.applypilot\` (e.g. `C:\Users\You\.applypilot\`)
- **Linux / macOS:** `~/.applypilot/`

Profile, resume, searches, SQLite DB, and `.env` are stored there.

### Data storage (persists across server restarts)

| What | Path | Format |
|------|------|--------|
| **Jobs database** | `~/.applypilot/applypilot.db` | **SQLite** (only DB supported) |
| Profile | `~/.applypilot/profile.json` | JSON |
| Resume | `~/.applypilot/resume.txt` / `resume.pdf` | text / PDF |
| Search config | `~/.applypilot/searches.yaml` | YAML |
| Settings | `~/.applypilot/.env` | env |
| Apply logs | `~/.applypilot/logs/` | text |

Jobs (scores, CV assignment, apply status) live in **SQLite** on disk. Restarting `applypilot serve` does **not** delete the DB by itself.

If stats jump to **0** after restart, check `~/.applypilot/.env`:

- `SCHEDULE_CLEAR_BEFORE_RUN=1` — **deletes all jobs** before each scheduled run
- `SCHEDULE_RUN_ON_STARTUP=1` — runs the full pipeline immediately when the server starts

**Keep data on restart (recommended):**

```env
SCHEDULE_CLEAR_BEFORE_RUN=0
SCHEDULE_RUN_ON_STARTUP=0
SCHEDULE_ENABLED=1   # still runs every N hours, without wiping first
```

Override data directory: `APPLYPILOT_DIR=/path/to/data` (default `~/.applypilot`).

## Prerequisites

- Python 3.11+
- [Ollama](https://ollama.com/) running locally (`ollama pull gemma3:4b` or your model)
- Google Chrome (optional — browser-use can use bundled Chromium)

## Setup

### Windows (PowerShell)

From the project root (`D:\Projects\ApplyPilot` or wherever you cloned it):

```powershell
cd D:\Projects\ApplyPilot

# Create virtual environment (use python, not python3, on Windows)
python -m venv .venv

# Activate venv
.\.venv\Scripts\Activate.ps1

# Install package (editable)
pip install -e .

# Optional: browser tools for enrichment / Lever fill
playwright install chromium
```

If venv creation fails with `Permission denied` on `.venv\Scripts\python.exe`, close any terminal or IDE using that venv, then remove and recreate it:

```powershell
Remove-Item -Recurse -Force .venv
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

If activation is blocked by execution policy, run once in an **Administrator** PowerShell:

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

### Linux / macOS

```bash
cd ApplyPilot

python3 -m venv .venv
source .venv/bin/activate

pip install -e .

# Optional: browser tools for enrichment / Lever fill
playwright install chromium
```

### First-time config

**Windows (PowerShell):**

```powershell
applypilot init          # wizard: profile, resume, searches
applypilot doctor        # check profile, resume, LLM, dependencies
```

**Linux / macOS:**

```bash
applypilot init
applypilot doctor
```

Edit your `.env` file for the local LLM (Docker Model Runner / smollm2):

- Windows: `%USERPROFILE%\.applypilot\.env`
- Linux / macOS: `~/.applypilot/.env`

```env
LLM_PROVIDER=local
LLM_URL=http://127.0.0.1:12434/engines/v1
LLM_MODEL=ai/smollm2
LLM_TIMEOUT=900
LLM_DELAY_SECONDS=15
USE_BASE_RESUME=1
AUTO_APPLY_ENABLED=0
```

Pull the model once (Docker Desktop with Model Runner enabled):

```powershell
docker model pull ai/smollm2
docker model ls
```

On Windows you can also verify the model API with the helper script:

```powershell
.\scripts\run.ps1 llm
```

## Run the pipeline (CLI)

Stages (in order): `discover` → `enrich` → `score` → `tailor` → `cover` → `pdf`

Common flags:

- `--min-score 7` — only tailor/PDF jobs scoring 7+
- `--validation lenient` — fastest tailoring (recommended for small local models)
- `-w 1` — worker count for discover/enrich

Activate the venv first:

| Platform | Activate |
|----------|----------|
| Windows | `.\.venv\Scripts\Activate.ps1` |
| Linux / macOS | `source .venv/bin/activate` |

### Discover only (fetch jobs)

**Windows:**

```powershell
applypilot run discover
# or, without activating venv manually:
.\scripts\run.ps1 discover
```

**Linux / macOS:**

```bash
applypilot run discover
```

### Score & process jobs already in the DB (no new scrape)

```powershell
applypilot run enrich score tailor pdf --min-score 7 --validation lenient
```

On Windows, shortcut:

```powershell
.\scripts\run.ps1 process
```

### Full pipeline (discover → PDF)

```powershell
applypilot run discover enrich score tailor pdf --min-score 7 --validation lenient -w 1
```

### All default stages (includes cover letter)

```powershell
applypilot run all --min-score 7 --validation lenient
```

### Auto-apply (Tier 3 — browser-use + Ollama)

Requires tailored resume PDFs and `AUTO_APPLY_ENABLED=1` in `~/.applypilot/.env`.

```bash
source .venv/bin/activate
ollama serve   # if not already running
applypilot apply --min-score 7
applypilot apply --continuous    # keep applying as jobs become ready
applypilot apply --dry-run --url "https://jobs.lever.co/..."  # test one job
```

Uses **browser-use** with your **local Ollama** model (`LLM_MODEL`, default from `.env`).
Legacy Playwright MCP: set `APPLY_ENGINE=mcp` (needs Chrome + npx).

### Individual stages

```powershell
applypilot run discover
applypilot run enrich
applypilot run score
applypilot run tailor --min-score 7 --validation lenient
applypilot run pdf --min-score 7
```

## Web UI

**Windows:**

```powershell
applypilot serve
# or:
.\scripts\run.ps1 serve
```

**Linux / macOS:**

```bash
applypilot serve
```

Open http://127.0.0.1:8080 — dashboard, jobs table, JobSpy settings, setup.

## Windows helper script (`scripts\run.ps1`)

The PowerShell script activates the venv and loads `%USERPROFILE%\.applypilot\.env` for you:

```powershell
.\scripts\run.ps1 serve           # Web UI (default)
.\scripts\run.ps1 discover        # Fetch jobs only
.\scripts\run.ps1 process           # Enrich + score + tailor (no scrape)
.\scripts\run.ps1 assign-resume     # Assign base CV to eligible jobs
.\scripts\run.ps1 apply-all         # Auto-apply all ready jobs
.\scripts\run.ps1 llm             # Pull / verify Docker Model Runner
.\scripts\run.ps1 status            # Job counts
.\scripts\run.ps1 help              # Show all actions
```

## Useful commands

```powershell
applypilot status              # job counts, score distribution
applypilot clear-jobs -y       # delete all jobs from DB
applypilot assign-resume       # use base CV instead of AI tailor (USE_BASE_RESUME=1)
applypilot --version
```

## Typical workflow

**Windows:**

```powershell
.\.venv\Scripts\Activate.ps1

# 1. Fetch jobs (see %USERPROFILE%\.applypilot\searches.yaml)
applypilot run discover

# 2. Check what was saved
applypilot status

# 3. Score, tailor, PDF for strong matches
applypilot run enrich score tailor pdf --min-score 7 --validation lenient

# 4. Or browse in the UI
applypilot serve
```

**Linux / macOS:**

```bash
source .venv/bin/activate

applypilot run discover
applypilot status
applypilot run enrich score tailor pdf --min-score 7 --validation lenient
applypilot serve
```

Tailored PDFs are saved under:

- Windows: `%USERPROFILE%\.applypilot\tailored_resumes\`
- Linux / macOS: `~/.applypilot/tailored_resumes/`

## Troubleshooting (Windows)

### `ModuleNotFoundError: No module named 'pydantic_core._pydantic_core'`

The virtual environment is corrupted — usually from running `python -m venv .venv` **while the venv is already active**, or from a failed/partial `pip install`.

**Fix:** deactivate, stop Python processes, delete `.venv`, reinstall:

```powershell
deactivate   # if (.venv) is shown in your prompt
Get-Process python* -ErrorAction SilentlyContinue | Stop-Process -Force
cd D:\Projects\ApplyPilot
cmd /c "rmdir /s /q .venv"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
pip install --no-deps python-jobspy
pip install pydantic tls-client requests markdownify regex
```

Verify:

```powershell
python -c "import pydantic; import pydantic_core; print('OK')"
applypilot doctor
```

### `Unable to copy ... venvlauncher.exe ... Permission denied`

Same root cause — `.venv\Scripts\python.exe` is locked. Close all terminals using the venv (including Cursor integrated terminals), then delete and recreate `.venv` as above.

**Rule:** never run `python -m venv .venv` while `(.venv)` is active in your prompt.
