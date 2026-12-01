"""Save slots: three separate learner profiles, each with its own progress, chats, generated
exercises, mock interviews and learner profile text.

Slot 1 uses the places the app always used (data/*.json and learner_profile.md), so an existing
install needs no migration. Slots 2 and 3 use data/slots/2/ and data/slots/3/. The AI settings
(.env) and the AI spend (data/usage.json) are for the whole app, not for one slot.
data/slots.json keeps the active slot and the slot names."""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from server import config

SLOTS = (1, 2, 3)
DATA_FILES = ("progress.json", "chats.json", "generated.json", "mocks.json")
NAME_LIMIT = 40
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def index_file() -> Path:
    """data/slots.json. Read from config on each call: the tests change DATA_DIR."""
    return config.DATA_DIR / "slots.json"


def data_dir(slot: int) -> Path:
    """The folder with the data files of one slot."""
    return config.DATA_DIR if slot == 1 else config.DATA_DIR / "slots" / str(slot)


def profile_file(slot: int, base: Path) -> Path:
    """The learner profile of one slot. base: the profile of slot 1 (learner_profile.md)."""
    return base if slot == 1 else data_dir(slot) / "learner_profile.md"


def clean_name(name: object) -> str:
    """A slot name as it is saved: text, no control characters, at most NAME_LIMIT characters."""
    return _CONTROL.sub("", str(name or "")).strip()[:NAME_LIMIT]


def read_index() -> dict:
    """{"active": slot number, "names": {"1": name, ...}}. A missing or damaged file gives slot 1."""
    data = config.load_json(index_file(), {})
    active = data.get("active")
    names = data.get("names")
    names = names if isinstance(names, dict) else {}
    return {
        "active": active if active in SLOTS else 1,
        "names": {str(n): clean_name(names.get(str(n))) for n in SLOTS},
    }


def write_index(index: dict) -> None:
    """Save the active slot and the names (atomic write)."""
    config.write_text_atomic(index_file(), json.dumps(index, indent=2))


def summary(slot: int, base_profile: Path) -> dict:
    """What the slot picker shows for one slot: lessons done, the last study day, empty or not.
    It only reads: a damaged file is not set aside here (that happens when the slot is used)."""
    folder = data_dir(slot)
    progress: dict = {}
    try:
        loaded = json.loads((folder / "progress.json").read_text(encoding="utf-8"))
        progress = loaded if isinstance(loaded, dict) else {}
    except (OSError, ValueError):
        pass
    lessons = progress.get("lessons")
    lessons = lessons if isinstance(lessons, dict) else {}
    activity = progress.get("activity")
    activity = activity if isinstance(activity, dict) else {}
    has_files = any((folder / name).exists() for name in DATA_FILES) or profile_file(slot, base_profile).exists()
    return {
        "lessons_done": sum(1 for v in lessons.values() if v),
        "last_active": max((k for k in activity if isinstance(k, str)), default=None),
        "empty": not has_files,
    }


def clear(slot: int, base_profile: Path) -> str | None:
    """Empty one slot: move its data files (and its learner profile, slots 2 and 3 only) to
    data/cleared/slot<n>-<date>-<time>/. Nothing is deleted, so a mistake can be undone by hand.
    Returns the folder name, or None when there was nothing to move."""
    folder = data_dir(slot)
    files = [folder / name for name in DATA_FILES]
    files += sorted(folder.glob("progress.backup*.json"))
    if slot != 1:
        files.append(profile_file(slot, base_profile))
    files = [f for f in files if f.exists()]
    if not files:
        return None
    target = config.DATA_DIR / "cleared" / f"slot{slot}-{time.strftime('%Y%m%d-%H%M%S')}"
    n = 1
    while target.exists():
        n += 1
        target = target.with_name(f"slot{slot}-{time.strftime('%Y%m%d-%H%M%S')}-{n}")
    target.mkdir(parents=True)
    for f in files:
        shutil.move(str(f), str(target / f.name))
    return f"{target.parent.name}/{target.name}"
