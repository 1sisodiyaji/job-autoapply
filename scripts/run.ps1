# ApplyPilot — run helper (activates .venv automatically)
# Usage:
#   .\scripts\run.ps1                    # Web UI
#   .\scripts\run.ps1 discover           # Fetch new jobs only
#   .\scripts\run.ps1 process            # Score + assign your CV (no scrape)
#   .\scripts\run.ps1 assign-resume      # Point jobs at ~/.applypilot/resume.txt
#   .\scripts\run.ps1 apply-all          # Auto-apply all ready jobs
#   .\scripts\run.ps1 llm               # Check / pull Docker Model Runner (smollm2)
#   .\scripts\run.ps1 status             # DB stats

param(
    [Parameter(Position = 0)]
    [ValidateSet("serve", "discover", "process", "assign-resume", "apply-all", "llm", "ollama", "status", "help")]
    [string]$Action = "serve",

    [int]$MinScore = 7,
    [int]$Port = 8080
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
$VenvApply = Join-Path $Root ".venv\Scripts\applypilot.exe"

if (-not (Test-Path $VenvApply)) {
    Write-Host "Virtual env not found. Run from project root:" -ForegroundColor Red
    Write-Host "  python -m venv .venv" -ForegroundColor Yellow
    Write-Host "  .\.venv\Scripts\pip install -e ." -ForegroundColor Yellow
    exit 1
}

# Load user .env into this shell (optional)
$EnvFile = Join-Path $env:USERPROFILE ".applypilot\.env"
if (Test-Path $EnvFile) {
    Get-Content $EnvFile | ForEach-Object {
        if ($_ -match '^\s*([^#=]+)=(.*)$') {
            $name = $matches[1].Trim()
            $value = $matches[2].Trim()
            [Environment]::SetEnvironmentVariable($name, $value, "Process")
        }
    }
}

Set-Location $Root

function Show-Help {
    Write-Host @"

ApplyPilot run script
=====================
  .\scripts\run.ps1 serve           Open web UI at http://127.0.0.1:$Port
  .\scripts\run.ps1 discover        JobSpy discover (new URLs only)
  .\scripts\run.ps1 process         Enrich + score + assign CV (no scrape)
  .\scripts\run.ps1 assign-resume   Use resume.txt for score >= $MinScore jobs
  .\scripts\run.ps1 apply-all       Auto-apply all ready jobs
  .\scripts\run.ps1 llm             Docker Model Runner — pull/check smollm2
  .\scripts\run.ps1 ollama          alias for llm
  .\scripts\run.ps1 status          Show job counts

Setup (once):
  1. Set USE_BASE_RESUME=1 in ~/.applypilot/.env  (skip AI tailor loop)
  2. Upload resume in Setup tab
  3. Customize searches.yaml in Setup -> Searches

"@
}

switch ($Action) {
    "help" {
        Show-Help
    }
    "serve" {
        Write-Host "ApplyPilot Web UI -> http://127.0.0.1:$Port" -ForegroundColor Cyan
        & $VenvApply serve --port $Port
    }
    "discover" {
        & $VenvApply run discover
    }
    "process" {
        if ($env:USE_BASE_RESUME -notin @("1", "true", "yes", "on")) {
            Write-Host "Tip: set USE_BASE_RESUME=1 in ~/.applypilot/.env to skip AI tailoring" -ForegroundColor Yellow
        }
        & $VenvApply run enrich score tailor --min-score $MinScore --validation lenient
    }
    "assign-resume" {
        & $VenvApply assign-resume --min-score $MinScore
    }
    "apply-all" {
        & $VenvPython -c @"
from applypilot.config import load_env, ensure_dirs
from applypilot.database import init_db, count_auto_apply_queue
from applypilot.apply.launcher import main
load_env(); ensure_dirs(); init_db()
n = count_auto_apply_queue($MinScore)
if not n:
    print('No jobs ready for auto-apply. Run assign-resume first.')
    raise SystemExit(1)
print(f'Auto-applying to {n} job(s)...')
main(limit=n, min_score=$MinScore)
"@
    }
    { "llm"; "ollama" } {
        Write-Host "Docker Model Runner (smollm2)" -ForegroundColor Cyan
        $models = docker model ls 2>&1
        if ($LASTEXITCODE -ne 0) {
            Write-Host "docker model not available — enable Model Runner in Docker Desktop" -ForegroundColor Red
            exit 1
        }
        Write-Host $models
        if ($models -notmatch "smollm") {
            Write-Host "Pulling ai/smollm2..." -ForegroundColor Yellow
            docker model pull ai/smollm2
        }
        try {
            $resp = Invoke-RestMethod -Uri "http://127.0.0.1:12434/engines/v1/models" -TimeoutSec 10
            Write-Host "API OK: http://127.0.0.1:12434/engines/v1" -ForegroundColor Green
            $resp.data | ForEach-Object { Write-Host "  model: $($_.id)" }
        } catch {
            Write-Host "Model API not reachable at :12434 — is Docker Desktop running?" -ForegroundColor Red
            Write-Host $_.Exception.Message
            exit 1
        }
        Write-Host ""
        Write-Host "Add to ~/.applypilot/.env:" -ForegroundColor Cyan
        Write-Host "  LLM_PROVIDER=local"
        Write-Host "  LLM_URL=http://127.0.0.1:12434/engines/v1"
        Write-Host "  LLM_MODEL=ai/smollm2"
        Write-Host "  USE_BASE_RESUME=1"
    }
    "status" {
        & $VenvPython -c @"
from applypilot.database import get_stats, count_auto_apply_queue
s = get_stats()
print('Total:', s['total'])
print('Scored:', s['scored'])
print('Tailored/assigned:', s['tailored'])
print('Ready to apply:', s['ready_to_apply'])
print('Applied:', s['applied'])
print('Apply queue (score>=$MinScore):', count_auto_apply_queue($MinScore))
"@
    }
}
