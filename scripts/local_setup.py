"""Choose local models that fit THIS computer, for the `local` AI backend (Ollama).

    python scripts/local_setup.py          # show what this computer can run and the commands to use
    python scripts/local_setup.py --run    # download the candidates, benchmark them, save the best to .env

It looks at the graphics card (NVIDIA) or the memory of an Apple Silicon Mac, works out how large
a model can be, and picks candidates from a short list of models known to work with the app.
scripts/bench_local.py then measures them on your computer and picks the winner.
"""

from __future__ import annotations

import argparse
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (name, download size in GB, MLX name for Apple Silicon or "", its size in GB). Best first.
# Sizes are from ollama.com/library (November 2026). MLX builds run faster on a Mac.
LARGE = [
    ("qwen3.8:27b", 18.0, "qwen3.8:27b-mlx", 18.0),
    ("gemma4:26b", 18.0, "gemma4:26b-mlx", 18.0),
    ("gemma4:12b", 8.0, "gemma4:12b-mlx", 7.7),
    ("qwen3.5:9b", 6.6, "qwen3.5:9b-nvfp4", 7.2),
    ("qwen3.5:4b", 3.3, "qwen3.5:4b-mlx", 4.0),
    ("qwen3.5:2b", 2.7, "qwen3.5:2b-mlx", 3.1),
]
ROOM_FOR_CONTEXT_GB = 5.0  # free memory above the model that allows the larger context window


def _run(command: list[str]) -> str:
    """What a command prints, or "" when it cannot start or takes longer than 15 seconds."""
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=15, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def detect() -> dict:
    """This computer: {"kind": "nvidia" | "apple" | "cpu", "name", "memory_gb"} (memory the model can use from)."""
    if shutil.which("nvidia-smi"):
        first = _run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]).splitlines()[:1]
        if first and "," in first[0]:
            name, mib = first[0].rsplit(",", 1)
            try:
                return {"kind": "nvidia", "name": name.strip(), "memory_gb": round(float(mib) / 1024, 1)}
            except ValueError:
                pass
    if sys.platform == "darwin" and platform.machine() == "arm64":
        chip = _run(["sysctl", "-n", "machdep.cpu.brand_string"]) or "Apple Silicon"
        try:
            memory = round(int(_run(["sysctl", "-n", "hw.memsize"])) / 1024**3, 1)
        except ValueError:
            memory = 8.0
        return {"kind": "apple", "name": chip, "memory_gb": memory}
    return {"kind": "cpu", "name": platform.processor() or "processor only", "memory_gb": 0.0}


def budget_gb(machine: dict) -> float:
    """The largest model download that runs well.
    NVIDIA: the card's memory less 1.5 GB for the context window and the desktop.
    Apple Silicon: memory is shared with macOS, the browser and the app, so a little over half.
    No graphics card: small models only, and they are slow."""
    if machine["kind"] == "nvidia":
        return round(machine["memory_gb"] - 1.5, 1)
    if machine["kind"] == "apple":
        return round(machine["memory_gb"] * 0.55, 1)
    return 4.5


def plan(machine: dict) -> dict:
    """Up to three candidates that fit (the two best, and a smaller fast one), and the context window to use."""
    budget = budget_gb(machine)
    apple = machine["kind"] == "apple"
    fits = [(mlx or name, mlx_size if mlx else size) if apple else (name, size) for name, size, mlx, mlx_size in LARGE]
    fits = [(name, size) for name, size in fits if size <= budget]
    best = fits[:2]
    fast = [c for c in fits[2:] if c[1] <= (best[-1][1] if best else 0) / 2][:1] or fits[2:3]
    candidates = best + fast
    largest = max((size for _, size in candidates), default=0.0)
    return {
        "budget_gb": budget,
        "candidates": [name for name, _ in candidates],
        "sizes_gb": {name: size for name, size in candidates},
        "context": 16384 if candidates and budget - largest >= ROOM_FOR_CONTEXT_GB else 8192,
    }


def set_env(key: str, value: str, path: Path | None = None) -> None:
    """Set one name in the .env file (the project's, unless `path` is given). Every other line stays."""
    path = path or ROOT / ".env"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    lines = [line for line in lines if not line.startswith(f"{key}=")] + [f"{key}={value}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    """Print what this computer can run and the commands to use. With --run: download the candidates,
    save the context window to .env, and run the benchmark, which saves the best model."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--run", action="store_true", help="download the candidates, benchmark them and save the best to .env")
    args = parser.parse_args()

    machine = detect()
    choice = plan(machine)
    what = {"nvidia": "graphics memory", "apple": "memory (shared with macOS)", "cpu": "no graphics card found"}[machine["kind"]]
    print(
        f"This computer: {machine['name']}, {machine['memory_gb']:g} GB {what}."
        if machine["memory_gb"]
        else f"This computer: {machine['name']}, {what}."
    )
    print(f"Largest model that runs well: about {choice['budget_gb']:g} GB.")
    if not choice["candidates"]:
        print("No model on the list fits. Use the Claude API backend (AI_BACKEND=api).")
        return
    if machine["kind"] == "cpu":
        print("Without a graphics card a local model is slow. The Claude API backend is the better choice here.")
    print("Candidates:")
    for name in choice["candidates"]:
        print(f"  {name:<22} {choice['sizes_gb'][name]:g} GB download")
    bench = f"python scripts/bench_local.py {' '.join(choice['candidates'])} --write"
    if not args.run:
        print("\nTo download and test them yourself:")
        for name in choice["candidates"]:
            print(f"  ollama pull {name}")
        print(f"  {bench}")
        print(f"Then set in .env: AI_BACKEND=local and LOCAL_CONTEXT={choice['context']}")
        print("Or let this script do all of it:  python scripts/local_setup.py --run")
        return

    if not shutil.which("ollama"):
        sys.exit("Ollama is not installed. Get it from https://ollama.com, start it, then run this again.")
    total = sum(choice["sizes_gb"].values())
    print(f"\nDownloading {len(choice['candidates'])} models (about {total:g} GB in total). Models you already have are skipped.")
    for name in choice["candidates"]:
        if subprocess.run(["ollama", "pull", name], check=False).returncode != 0:
            sys.exit(f"Could not download {name}. Is Ollama running and up to date?")
    set_env("LOCAL_CONTEXT", str(choice["context"]))
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "bench_local.py"), *choice["candidates"], "--write"], check=False
    )
    if result.returncode != 0:
        sys.exit("The benchmark did not finish. Read the message above, then run it again.")
    print(f"\nSaved LOCAL_MODEL and LOCAL_CONTEXT={choice['context']} to .env.")
    print("Last step: set AI_BACKEND=local in .env (or one feature, for example AI_BACKEND_TUTOR=local) and restart the app.")
    print("You can remove the models that did not win with:  ollama rm <name>")


if __name__ == "__main__":
    main()
