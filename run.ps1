# Start FDE Trainer on Windows (PowerShell).
# - First run: creates .venv and installs packages.
# - When requirements.txt changes (after a git pull), packages are installed again automatically.
# - The browser opens only when the server answers, so the first page always loads.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$Python = ".\.venv\Scripts\python.exe"
$Stamp = ".venv\requirements.sha256"
$Url = "http://127.0.0.1:8765"

# Already running (a second double-click, or a window left open): open it instead of failing on the port.
try {
    $health = Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 "$Url/api/health"
    if ($health.Content -match '"ok"') {
        Write-Host "FDE Trainer is already running. Opening $Url"
        Start-Process $Url
        return
    }
} catch { }

if (-not (Test-Path $Python)) {
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw "Python is not installed or not on PATH. Install Python 3.12+ from python.org and tick 'Add python.exe to PATH'." }
    $v = & python -c "import sys; print(sys.version_info >= (3, 12))" 2>$null
    # Windows has a "python" that only opens the Microsoft Store and prints nothing: that is not Python.
    if (-not $v) { throw "The 'python' on PATH does not run (on Windows it may be the Microsoft Store shortcut). Install Python 3.12+ from python.org and tick 'Add python.exe to PATH', then run start.cmd again." }
    if ($v -ne "True") { throw "Python 3.12 or newer is needed. You have: $(& python --version 2>&1). Install a newer one from python.org." }
    Write-Host "Creating virtual environment..."
    python -m venv .venv
}

$want = (Get-FileHash requirements.txt -Algorithm SHA256).Hash
$have = if (Test-Path $Stamp) { (Get-Content $Stamp -Raw).Trim() } else { "" }
if ($want -ne $have) {
    Write-Host "Installing packages (requirements.txt changed or first run)..."
    & $Python -m pip install --upgrade pip --quiet
    & $Python -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "pip install failed. Fix the error above and run start.cmd again." }
    Set-Content -Path $Stamp -Value $want   # written only after a successful install
}

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env. To use the AI features, open Settings in the app (no need to edit .env)."
}

# Open the browser in the background as soon as /api/health answers (max 60 s).
Start-Job -ArgumentList $Url -ScriptBlock {
    param($u)
    for ($i = 0; $i -lt 120; $i++) {
        try {
            Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 "$u/api/health" | Out-Null
            Start-Process $u
            return
        } catch { Start-Sleep -Milliseconds 500 }
    }
} | Out-Null

Write-Host "Starting FDE Trainer at $Url  (close this window or press Ctrl+C to stop)"
& $Python -m uvicorn server.app:app --host 127.0.0.1 --port 8765
