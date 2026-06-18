# ApplyPilot

AI-powered job pipeline: discover jobs (JobSpy), score fit, tailor resumes, export PDFs.

Config and data live in `~/.applypilot/` (profile, resume, searches, SQLite DB, `.env`).

## Setup

```bash
cd job-autoapply

# Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install package (editable)
pip install -e .

# Optional: browser tools for enrichment / Lever fill (not needed for discover + score + tailor + pdf)
playwright install chromium
```

### First-time config

```bash
applypilot init          # wizard: profile, resume, searches
applypilot doctor        # check profile, resume, LLM, dependencies
```

Edit `~/.applypilot/.env` for your LLM (local Ollama example):

```env
LLM_PROVIDER=ollama
LLM_URL=http://localhost:11434/v1
LLM_MODEL=gemma3:4b
LLM_TIMEOUT=900
LLM_DELAY_SECONDS=15
USE_BASE_RESUME=0
AUTO_APPLY_ENABLED=0
```

Pull the model once:

```bash
ollama pull gemma3:4b
```

## Run the pipeline (CLI)

Stages (in order): `discover` → `enrich` → `score` → `tailor` → `cover` → `pdf`

Common flags:

- `--min-score 7` — only tailor/PDF jobs scoring 7+
- `--validation lenient` — fastest tailoring (recommended for small local models)
- `-w 1` — worker count for discover/enrich

### Discover only (fetch jobs)

```bash
source .venv/bin/activate
applypilot run discover
```

### Score & process jobs already in the DB (no new scrape)

```bash
applypilot run enrich score tailor pdf --min-score 7 --validation lenient
```

### Full pipeline (discover → PDF)

```bash
applypilot run discover enrich score tailor pdf --min-score 7 --validation lenient -w 1
```

### All default stages (includes cover letter)

```bash
applypilot run all --min-score 7 --validation lenient
```

### Individual stages

```bash
applypilot run discover
applypilot run enrich
applypilot run score
applypilot run tailor --min-score 7 --validation lenient
applypilot run pdf --min-score 7
```

## Web UI

```bash
source .venv/bin/activate
applypilot serve
```

Open http://127.0.0.1:8080 — dashboard, jobs table, JobSpy settings, setup.

## Useful commands

```bash
applypilot status              # job counts, score distribution
applypilot clear-jobs -y       # delete all jobs from DB
applypilot assign-resume       # use base CV instead of AI tailor (USE_BASE_RESUME=1)
applypilot --version
```

## Typical workflow

```bash
source .venv/bin/activate

# 1. Fetch up to 50 jobs (see ~/.applypilot/searches.yaml)
applypilot run discover

# 2. Check what was saved
applypilot status

# 3. Score, tailor, PDF for strong matches
applypilot run enrich score tailor pdf --min-score 7 --validation lenient

# 4. Or browse in the UI
applypilot serve
```

Tailored PDFs are saved under `~/.applypilot/tailored_resumes/`.
