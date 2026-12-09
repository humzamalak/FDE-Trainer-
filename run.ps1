# Start FDE Trainer on Windows (PowerShell).
# - First run: creates .venv and installs packages.
# - When requirements.txt changes (after a git pull), packages are installed again automatically.
# - The browser opens only when the server answers, so the first page always loads.
# - If the app already runs, this only opens the browser.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$Python = ".\.venv\Scripts\python.exe"
$Stamp = ".venv\requirements.sha256"
$Url = "http://127.0.0.1:8765"
$Port = 8765

function Test-AppRunning {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "$Url/api/health"
        return $r.Content -match '"ok"'
    } catch { return $false }
}

# Python 3.12 or newer, on the PATH or through the "py" launcher. A python.exe in WindowsApps is
# only a link to the Microsoft Store when Python is not installed, so it does not count.
function Find-Python {
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) { $candidates += , @("py", "-3.13"); $candidates += , @("py", "-3.12"); $candidates += , @("py", "-3") }
    $onPath = Get-Command python -ErrorAction SilentlyContinue
    if ($onPath -and $onPath.Source -notmatch "WindowsApps") { $candidates += , @("python") }
    foreach ($c in $candidates) {
        $exe = $c[0]; $rest = @($c | Select-Object -Skip 1)
        try {
            $ok = & $exe @rest -c "import sys; print(sys.version_info >= (3, 12))" 2>$null
            if ($ok -eq "True") { return , $c }
        } catch { }
    }
    return $null
}

# Already running (a second double-click, or a window that was left open): open the browser only.
if (Test-AppRunning) {
    Write-Host "FDE Trainer is already running. Opening $Url"
    Start-Process $Url
    exit 0
}
$busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($busy) {
    $name = (Get-Process -Id $busy.OwningProcess -ErrorAction SilentlyContinue).ProcessName
    throw "Port $Port is used by another program ($name, process $($busy.OwningProcess)). Close it, then run start.cmd again."
}

# A .venv from a Python that was removed or updated no longer works: make it again.
if (Test-Path $Python) {
    $works = $false
    try { $works = (& $Python -c "import sys; print(sys.version_info >= (3, 12))" 2>$null) -eq "True" } catch { }
    if (-not $works) {
        Write-Host "The .venv folder does not work with this computer's Python. Making it again..."
        Remove-Item -Recurse -Force .venv
    }
}

if (-not (Test-Path $Python)) {
    $py = Find-Python
    if (-not $py) { throw "Python 3.12 or newer is not installed. Install it from python.org (tick 'Add python.exe to PATH'), then run start.cmd again." }
    $exe = $py[0]; $rest = @($py | Select-Object -Skip 1)
    Write-Host "Creating virtual environment with $(& $exe @rest --version 2>&1)..."
    & $exe @rest -m venv .venv
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $Python)) { throw "Could not create .venv. Fix the error above and run start.cmd again." }
}

$want = (Get-FileHash requirements.txt -Algorithm SHA256).Hash
$have = if (Test-Path $Stamp) { (Get-Content $Stamp -Raw).Trim() } else { "" }
if ($want -ne $have) {
    Write-Host "Installing packages (requirements.txt changed or first run)..."
    & $Python -m pip install --upgrade pip --quiet
    & $Python -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "pip install failed. Check your internet connection, fix the error above and run start.cmd again." }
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
& $Python -m uvicorn server.app:app --host 127.0.0.1 --port $Port
