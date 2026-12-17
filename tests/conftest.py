from __future__ import annotations

from pathlib import Path

import pytest
from support import ROOT


@pytest.fixture
def contract_data() -> dict[str, object]:
    return {
        "id": "QA-07",
        "title": "Reject zero quantity",
        "goal": "A line with quantity 0 fails with a domain error",
        "inputs": ["src/app/domain.py"],
        "output": "Validation + regression test",
        "constraints": ["Do not change the public API"],
        "done_when": ["cmd: make check", "check: the new test fails before the fix"],
        "reversibility_tier": "tier-1-auto",
    }


@pytest.fixture
def policy_path() -> Path:
    return ROOT / "templates" / "project" / "factory.policy.json"
