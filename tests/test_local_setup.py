"""scripts/local_setup.py: which local models fit which computer."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "local_setup", Path(__file__).resolve().parent.parent / "scripts" / "local_setup.py"
)
assert spec and spec.loader
local_setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(local_setup)


def plan(kind, memory):
    return local_setup.plan({"kind": kind, "name": "test", "memory_gb": memory})


def test_rtx_3080_gets_models_that_fit_10_gb():
    choice = plan("nvidia", 10.0)
    assert choice["budget_gb"] == 8.5
    assert choice["candidates"] == ["gemma4:12b", "qwen3.5:9b", "qwen3.5:4b"]  # normal builds, not MLX
    assert choice["context"] == 8192  # the card is nearly full: keep the context window small


def test_m4_pro_with_36_gb_gets_the_large_mlx_models():
    choice = plan("apple", 36.0)
    assert choice["budget_gb"] == 19.8
    assert choice["candidates"] == ["qwen3.8:27b-mlx", "gemma4:26b-mlx", "gemma4:12b-mlx"]
    assert choice["context"] == 8192
    assert all(size <= choice["budget_gb"] for size in choice["sizes_gb"].values())


def test_other_macs_and_small_computers():
    assert plan("apple", 24.0)["candidates"][0] == "gemma4:12b-mlx"  # 13 GB budget: no 18 GB model
    assert plan("apple", 48.0)["context"] == 16384  # room above an 18 GB model for a larger context
    assert plan("apple", 8.0)["candidates"] == ["qwen3.5:4b-mlx", "qwen3.5:2b-mlx"]
    assert plan("cpu", 0.0)["candidates"] == ["qwen3.5:4b", "qwen3.5:2b"]
    assert plan("nvidia", 2.0)["candidates"] == []  # nothing fits: the script says to use the API


def test_set_env_replaces_one_line(tmp_path):
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=keep\nLOCAL_CONTEXT=8192\n", encoding="utf-8")
    local_setup.set_env("LOCAL_CONTEXT", "16384", env)
    assert env.read_text(encoding="utf-8") == "ANTHROPIC_API_KEY=keep\nLOCAL_CONTEXT=16384\n"
