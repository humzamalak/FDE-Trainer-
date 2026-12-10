# Start FDE Trainer on Windows (PowerShell).
# - First run: creates .venv and installs packages.
# - When requirements.txt changes (after a git pull), packages are installed again automatically.
# - The browser opens only when the server answers, so the first page always loads.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$Python = ".\.venv\Scripts\python.exe"
$Stamp = ".venv\requirements.sha256"
$Url = "http://127.0.0.1:8765"

# A Python 3.12+ that really runs. The "python" of the Microsoft Store alias only opens the Store, so it fails the test.
function Find-Python {
    if ($env:FDE_TEST_NO_PYTHON -eq "1") { return $null }   # CI: act as a computer with no Python (py.exe is in C:\Windows there)
    foreach ($line in @("python", "py -3.13", "py -3.12", "python3")) {
        $t = $line -split " "
        if (-not (Get-Command $t[0] -ErrorAction SilentlyContinue)) { continue }
        try {
            $args2 = @($t | Select-Object -Skip 1) + @("-c", "import sys; print(sys.version_info >= (3, 12))")
            $ok = & $t[0] @args2 2>$null
            if ($LASTEXITCODE -eq 0 -and "$ok".Trim() -eq "True") { return ,$t }
        } catch { }
    }
    return $null
}

# uv: a small tool that downloads its own Python. Used only when no Python 3.12+ is installed.
function Find-Uv {
    $uv = Get-Command uv -ErrorAction SilentlyContinue
    if ($uv) { return $uv.Source }
    foreach ($p in @("$env:USERPROFILE\.local\bin\uv.exe", "$env:USERPROFILE\.cargo\bin\uv.exe")) { if (Test-Path $p) { return $p } }
    return $null
}

if (-not (Test-Path $Python)) {
    $py = Find-Python
    if ($py) {
        Write-Host "Creating virtual environment with $($py -join ' ')..."
        $rest = @($py | Select-Object -Skip 1)
        & $py[0] @rest -m venv .venv
    } else {
        Write-Host "Python 3.12 or newer is not installed. Getting it with uv (no admin rights, about 30 MB, once)..."
        $uv = Find-Uv
        if (-not $uv) {
            powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
            $uv = Find-Uv
        }
        if (-not $uv) { throw "Could not install uv. Install Python 3.12+ from python.org (tick 'Add python.exe to PATH'), then run start.cmd again." }
        & $uv venv --seed --python 3.12 .venv
    }
    if (-not (Test-Path $Python)) { throw "Could not create the virtual environment in .venv. See the error above." }
}

$want = (Get-FileHash requirements.txt -Algorithm SHA256).Hash
$have = if (Test-Path $Stamp) { (Get-Content $Stamp -Raw).Trim() } else { "" }
if ($want -ne $have) {
    Write-Host "Installing packages (requirements.txt changed or first run)..."
    & $Python -m pip install --upgrade pip --quiet
    & $Python -m pip install -r requirements.txt --quiet --disable-pip-version-check
    if ($LASTEXITCODE -ne 0) { throw "pip install failed. Fix the error above and run start.cmd again." }
    Set-Content -Path $Stamp -Value $want   # written only after a successful install
}

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env. To use the AI features, open Settings in the app (no need to edit .env)."
}

# Already running (a second start, or the window was hidden): open the browser and stop here.
try {
    $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "$Url/api/health"
    if ($r.Content -match '"ok"') {
        Write-Host "FDE Trainer already runs at $Url. Opening the browser."
        Start-Process $Url
        exit 0
    }
} catch { }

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

Write-Host ""
Write-Host "  FDE Trainer runs at $Url"
Write-Host "  Keep this window open while you study. Close it (or press Ctrl+C) to stop."
Write-Host ""
& $Python -m uvicorn server.app:app --host 127.0.0.1 --port 8765 --log-level warning
