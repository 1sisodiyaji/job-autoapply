# ApplyPilot

AI-powered job pipeline: discover jobs (JobSpy), score fit, tailor resumes, export PDFs, auto-apply.

Config and data live in:

- **Windows:** `%USERPROFILE%\.applypilot\` (e.g. `C:\Users\You\.applypilot\`)
- **Linux / macOS:** `~/.applypilot/`

Profile, resume, searches, SQLite DB, and `.env` are stored there.

## Prerequisites

- Python 3.11+
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) with **Model Runner** enabled (for local LLM)
- Google Chrome (required for auto-apply)
- Node.js 18+ / `npx` (required for auto-apply — Playwright MCP)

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

### Auto-apply (Tier 3 — LLM + Chrome + Node.js)

```powershell
applypilot apply --min-score 7
applypilot apply --continuous    # keep applying as jobs become ready
```

Windows shortcut:

```powershell
.\scripts\run.ps1 apply-all
```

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
