# Install or update FDE Trainer on Windows with one command (PowerShell):
#
#   irm https://raw.githubusercontent.com/humzamalak/FDE-Trainer-/main/install.ps1 | iex
#
# What it does:
# 1. Gets the code into %USERPROFILE%\FDE-Trainer (set FDE_DIR to use another folder).
#    With Git: clone, or "git pull" when the folder is already there. Without Git: the ZIP from GitHub.
# 2. Makes "FDE Trainer" shortcuts on the desktop and in the Start menu.
# 3. Starts the app (start.cmd). The first start gets Python if needed, installs the packages
#    and opens the browser.
# Run it again at any time to update. Your data (data\, .env, learner_profile.md) is never touched.
$ErrorActionPreference = "Stop"
$Repo = "humzamalak/FDE-Trainer-"
$Dir = if ($env:FDE_DIR) { $env:FDE_DIR } else { Join-Path $env:USERPROFILE "FDE-Trainer" }
$Ref = if ($env:FDE_REF) { $env:FDE_REF } else { "main" }   # a branch, for testing

Write-Host "FDE Trainer: installing into $Dir"

if (Get-Command git -ErrorAction SilentlyContinue) {
    if (Test-Path (Join-Path $Dir ".git")) {
        Write-Host "Updating the code (git pull)..."
        git -C $Dir pull --ff-only
        if ($LASTEXITCODE -ne 0) { throw "git pull failed (you changed files in $Dir?). Fix it, or set FDE_DIR to a new folder." }
    } elseif ((Test-Path $Dir) -and (Get-ChildItem $Dir -Force | Select-Object -First 1)) {
        throw "$Dir exists and is not a Git folder. Move it away, or set FDE_DIR to another folder, then run this again."
    } else {
        git clone --depth 1 --branch $Ref "https://github.com/$Repo.git" $Dir
        if ($LASTEXITCODE -ne 0) { throw "git clone failed. Check your internet connection." }
    }
} else {
    Write-Host "Git is not installed: downloading the code as a ZIP..."
    $tmp = Join-Path $env:TEMP ("fde-trainer-" + [guid]::NewGuid())
    New-Item -ItemType Directory -Path $tmp | Out-Null
    $zip = Join-Path $tmp "code.zip"
    Invoke-WebRequest -UseBasicParsing "https://github.com/$Repo/archive/refs/heads/$Ref.zip" -OutFile $zip
    Expand-Archive $zip -DestinationPath $tmp
    $src = Get-ChildItem $tmp -Directory | Select-Object -First 1
    New-Item -ItemType Directory -Path $Dir -Force | Out-Null
    # Copy over the old code. data\, .env, .venv and learner_profile.md are not in the ZIP, so they stay.
    Copy-Item -Path (Join-Path $src.FullName "*") -Destination $Dir -Recurse -Force
    Remove-Item $tmp -Recurse -Force
}

# Shortcuts: desktop and Start menu.
$shell = New-Object -ComObject WScript.Shell
foreach ($folder in @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))) {
    $lnk = $shell.CreateShortcut((Join-Path $folder "FDE Trainer.lnk"))
    $lnk.TargetPath = Join-Path $Dir "start.cmd"
    $lnk.WorkingDirectory = $Dir
    $lnk.Description = "Start FDE Trainer"
    $icon = Join-Path $Dir "static\favicon.ico"
    if (Test-Path $icon) { $lnk.IconLocation = "$icon,0" }
    $lnk.Save()
}
Write-Host "Made 'FDE Trainer' shortcuts on the desktop and in the Start menu."

if ($env:FDE_NO_START -eq "1") { Write-Host "Installed. Start it with the 'FDE Trainer' shortcut."; return }
Write-Host "Starting the app. The first start takes a few minutes; the browser opens when it is ready."
Start-Process -FilePath (Join-Path $Dir "start.cmd") -WorkingDirectory $Dir
