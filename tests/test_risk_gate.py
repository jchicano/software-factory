from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from factory.risk_gate import (
    FileChange,
    PolicyError,
    classify,
    git_changes,
    glob_to_regex,
    load_policy,
    main,
    parse_policy,
    parse_unified_diff,
)


@pytest.mark.parametrize(
    ("pattern", "path", "matches"),
    [
        ("docs/**", "docs/a/b.md", True),
        ("**/*.md", "README.md", True),
        ("**/*.md", "a/b/c.md", True),
        ("**/migrations/**", "migrations/001.sql", True),
        ("**/migrations/**", "app/migrations/001.sql", True),
        ("src/*.py", "src/a/b.py", False),
        ("tests/test_?.py", "tests/test_a.py", True),
        (".github/**", ".github/workflows/ci.yml", True),
        ("**/.env", "config/.env", True),
        ("**/.env", "config/.envrc", False),
    ],
)
def test_glob(pattern: str, path: str, matches: bool) -> None:
    assert bool(glob_to_regex(pattern).match(path)) is matches


def tier_of(policy_path: Path, *paths: str) -> str:
    return classify([FileChange(path=p) for p in paths], load_policy(policy_path)).tier


@pytest.mark.parametrize(
    ("paths", "tier"),
    [
        (["docs/guide.md"], "tier-1-auto"),
        (["tests/test_x.py", "README.md"], "tier-1-auto"),
        (["src/app/orders.py"], "tier-2-review"),
        (["pyproject.toml"], "tier-2-review"),
        (["AGENTS.md"], "tier-2-review"),
        (["docs/a.md", "src/app/auth/login.py"], "tier-3-human"),
        (["db/migrations/0002_add.sql"], "tier-3-human"),
        ([".github/workflows/ci.yml"], "tier-3-human"),
        (["factory.policy.json"], "tier-3-human"),
        (["deploy/.env"], "tier-3-human"),
        ([".agents/skills/x/SKILL.md"], "tier-3-human"),
        ([], "tier-1-auto"),
    ],
)
def test_path_rules(policy_path: Path, paths: list[str], tier: str) -> None:
    assert tier_of(policy_path, *paths) == tier


DIFF = """diff --git a/tests/test_orders.py b/tests/test_orders.py
index 1..2 100644
--- a/tests/test_orders.py
+++ b/tests/test_orders.py
@@ -10,2 +10,1 @@ def test_total():
-    assert order.total == 121
+    order.total
diff --git a/src/app/config.py b/src/app/config.py
new file mode 100644
--- /dev/null
+++ b/src/app/config.py
@@ -0,0 +1,2 @@
+API_KEY = "sk-live-1234567890abcdef"
+DEBUG = False
diff --git a/docs/old.md b/docs/old.md
deleted file mode 100644
--- a/docs/old.md
+++ /dev/null
@@ -1 +0,0 @@
-goodbye
diff --git a/docs/a.md b/docs/b.md
similarity index 100%
rename from docs/a.md
rename to docs/b.md
diff --git a/img/logo.png b/img/logo.png
Binary files a/img/logo.png and b/img/logo.png differ
"""


def test_parse_unified_diff() -> None:
    changes = {c.path: c for c in parse_unified_diff("basura previa\n" + DIFF)}
    assert set(changes) == {"tests/test_orders.py", "src/app/config.py", "docs/old.md", "docs/b.md", "img/logo.png"}
    assert changes["tests/test_orders.py"].removed == ["    assert order.total == 121"]
    assert changes["src/app/config.py"].status == "added"
    assert changes["docs/old.md"].status == "deleted"
    assert changes["docs/b.md"].status == "renamed"
    assert changes["docs/b.md"].old_path == "docs/a.md"


def test_content_rules_and_deletions(policy_path: Path) -> None:
    verdict = classify(parse_unified_diff(DIFF), load_policy(policy_path))
    by_path = {f.path: f for f in verdict.files}
    assert by_path["tests/test_orders.py"].tier == "tier-2-review"
    assert "a test assertion is removed" in by_path["tests/test_orders.py"].reasons[0]
    assert by_path["src/app/config.py"].tier == "tier-3-human"
    assert any("secret" in r for r in by_path["src/app/config.py"].reasons)
    assert by_path["docs/old.md"].tier == "tier-2-review"
    assert by_path["docs/b.md"].tier == "tier-1-auto"
    assert verdict.tier == "tier-3-human"
    assert verdict.label == "factory:tier-3-human"


def test_skip_marker_escalates_a_test_change(policy_path: Path) -> None:
    change = FileChange("tests/test_x.py", added=["@pytest.mark.skip(reason='flaky')"])
    assert classify([change], load_policy(policy_path)).tier == "tier-2-review"


def test_size_limits_escalate_tier1(policy_path: Path) -> None:
    policy = load_policy(policy_path)
    many = [FileChange(f"docs/{i}.md") for i in range(policy.tier1_max_files + 1)]
    assert "tier1_max_files" in classify(many, policy).reasons[0]
    big = [FileChange("docs/a.md", added=["x"] * (policy.tier1_max_changed_lines + 1))]
    verdict = classify(big, policy)
    assert verdict.tier == "tier-2-review"
    assert "tier1_max_changed_lines" in verdict.reasons[0]


def test_declared_tier_is_a_floor(policy_path: Path) -> None:
    policy = load_policy(policy_path)
    verdict = classify([FileChange("docs/a.md")], policy, declared_tier="tier-3-human")
    assert verdict.tier == "tier-3-human"
    assert "contract" in verdict.reasons[0]
    assert classify([FileChange(".github/x.yml")], policy, declared_tier="tier-1-auto").tier == "tier-3-human"


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ([], "object"),
        ({"version": 2}, "version"),
        ({"version": 1, "limits": []}, "limits"),
        ({"version": 1, "limits": {"tier1_max_files": 0}}, "tier1_max_files"),
        ({"version": 1, "path_rules": {}}, "path_rules"),
        ({"version": 1, "path_rules": ["x"]}, "object"),
        ({"version": 1, "path_rules": [{"tier": "tier-1-auto", "reason": "r", "globs": []}]}, "globs"),
        ({"version": 1, "path_rules": [{"tier": "nope", "reason": "r", "globs": ["a"]}]}, "tier"),
        ({"version": 1, "path_rules": [{"tier": "tier-1-auto", "globs": ["a"]}]}, "reason"),
        ({"version": 1, "content_rules": {}}, "content_rules"),
        ({"version": 1, "content_rules": [1]}, "object"),
        ({"version": 1, "content_rules": [{"tier": "tier-1-auto", "reason": "r", "regex": "("}]}, "regex"),
        ({"version": 1, "content_rules": [{"tier": "tier-1-auto", "reason": "r", "regex": ""}]}, "regex"),
        (
            {"version": 1, "content_rules": [{"tier": "tier-1-auto", "reason": "r", "regex": "x", "lines": "all"}]},
            "lines",
        ),
        ({"version": 1, "default_tier": "x"}, "default_tier"),
    ],
)
def test_policy_validation(data: object, message: str) -> None:
    with pytest.raises(PolicyError, match=message):
        parse_policy(data)


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path, policy_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "master")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    (tmp_path / "factory.policy.json").write_text(policy_path.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "README.md").write_text("hola\n", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "switch", "-qc", "factory/QA-01")
    return tmp_path


def test_git_mode_end_to_end(repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    (repo / "docs").mkdir()
    (repo / "docs" / "guide.md").write_text("rules\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "docs")
    assert [c.path for c in git_changes("master", cwd=repo)] == ["docs/guide.md"]

    monkeypatch.chdir(repo)
    out = repo / "gh_output"
    assert main(["--base", "master", "--format", "json", "--github-output", str(out)]) == 0
    assert json.loads(capsys.readouterr().out)["tier"] == "tier-1-auto"
    assert out.read_text(encoding="utf-8") == "tier=tier-1-auto\nlabel=factory:tier-1-auto\n"
    assert main(["--base", "master", "--fail-on", "tier-1-auto"]) == 3
    assert main(["--base", "does-not-exist"]) == 2
    assert "git diff failed" in capsys.readouterr().err


def test_cli_inputs(
    tmp_path: Path, policy_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pol = ["--policy", str(policy_path)]
    assert main([*pol, "--files", "src/auth/x.py", "--fail-on", "tier-3-human"]) == 3
    assert "authentication" in capsys.readouterr().out
    diff = tmp_path / "d.diff"
    diff.write_text(DIFF, encoding="utf-8")
    assert main([*pol, "--diff-file", str(diff), "--fail-on", "tier-2-review"]) == 3
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(DIFF))
    assert main([*pol, "--diff-file", "-"]) == 0
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    assert main(["--policy", str(bad), "--files", "a"]) == 2
