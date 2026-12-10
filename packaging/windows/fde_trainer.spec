# PyInstaller recipe for FDE Trainer.exe (a folder build: faster start, fewer antivirus false alarms).
# Build from the repo root:  pyinstaller packaging/windows/fde_trainer.spec --noconfirm
# The CI job .github/workflows/windows-installer.yml builds it and wraps it in an installer.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent.parent

a = Analysis(
    [str(ROOT / "packaging" / "windows" / "entry.py")],
    pathex=[str(ROOT)],
    datas=[
        (str(ROOT / "content"), "content"),
        (str(ROOT / "static"), "static"),
        (str(ROOT / ".env.example"), "."),
        (str(ROOT / "learner_profile.example.md"), "."),
    ],
    hiddenimports=collect_submodules("uvicorn") + collect_submodules("server"),
    excludes=["tkinter", "pytest", "playwright", "pandas", "numpy", "mypy", "ruff"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FDE Trainer",
    console=True,  # the window shows the address and your data folder; closing it stops the app
    icon=str(ROOT / "static" / "favicon.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="FDE Trainer")
