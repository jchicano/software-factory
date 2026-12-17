"""Paths and helpers shared by the tests."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DUMMY = ROOT / "examples" / "dummy-service"
KANVAS_PY = DUMMY / ".agents" / "skills" / "kanvas" / "kanvas.py"


def write_json(path: Path, data: object) -> Path:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path
