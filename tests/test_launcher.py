"""The Windows app launcher (server/launcher.py): data goes to the user folder, not the program folder."""

from __future__ import annotations

from server import launcher


def test_user_home_uses_fde_home(tmp_path, monkeypatch):
    monkeypatch.setenv("FDE_HOME", str(tmp_path / "mine"))
    assert launcher.user_home() == tmp_path / "mine"
    assert (tmp_path / "mine").is_dir()


def test_user_home_default_is_in_local_app_data(tmp_path, monkeypatch):
    monkeypatch.delenv("FDE_HOME", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert launcher.user_home() == tmp_path / "FDE Trainer"


def test_prepare_points_every_file_at_the_user_folder(tmp_path, monkeypatch):
    for name in ("FDE_DATA_DIR", "FDE_ENV_FILE", "FDE_PROFILE_FILE", "FDE_PORT"):
        monkeypatch.delenv(name, raising=False)
    launcher.prepare(tmp_path)
    import os

    assert os.environ["FDE_DATA_DIR"] == str(tmp_path / "data")
    assert os.environ["FDE_ENV_FILE"] == str(tmp_path / ".env")
    assert os.environ["FDE_PROFILE_FILE"] == str(tmp_path / "learner_profile.md")
    assert os.environ["FDE_PORT"] == "8765"


def test_app_is_running_is_false_when_nothing_answers(monkeypatch):
    monkeypatch.setattr(launcher, "URL", "http://127.0.0.1:9")  # nothing listens on port 9
    assert launcher.app_is_running(timeout=0.2) is False
