"""Out-of-the-box behavior with no user config, tuned defaults, runner --path, and argv safety."""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from git_scan.cli.main import cli
from git_scan.sdk import config as cfg_sdk
from git_scan.sdk import review as review_sdk
from git_scan.sdk.hooks import hook_state
from git_scan.sdk.scanner import run_scan


def _run(*args):
    return CliRunner().invoke(cli, list(args))


def _git(repo, *args, check=True):
    return subprocess.run(["git", "-C", str(repo), *args], check=check,
                          capture_output=True, text=True)


def _fresh_repo(tmp_path, monkeypatch):
    """A clean repo with NO user config file at all."""
    user_file = Path(os.environ["XDG_CONFIG_HOME"]) / "git-scan" / "git-scan.yaml"
    if user_file.exists():
        user_file.unlink()
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    monkeypatch.chdir(repo)
    return repo


def test_oob_clean_scan_passes_with_no_user_config(tmp_path, monkeypatch):
    repo = _fresh_repo(tmp_path, monkeypatch)
    (repo / "hello.py").write_text("print('hello world')\n")
    _git(repo, "add", "hello.py")
    r = _run("run")
    assert r.exit_code == 0, r.output
    assert "none configured" in r.output
    assert "PASSED" in r.output


def test_oob_catches_builtin_token_and_derived_identity_with_no_user_config(tmp_path, monkeypatch):
    repo = _fresh_repo(tmp_path, monkeypatch)
    token = "ghp_" + "x" * 36
    (repo / "leak.py").write_text(f"TOKEN = '{token}'\nEMAIL = 'quill@example.com'\n")
    _git(repo, "add", "leak.py")
    r = _run("run")
    assert r.exit_code == 1
    assert "leak.py:1 [token]" in r.output
    assert "leak.py:2 [email]" in r.output


def test_oob_uuids_and_hex40_are_judgment_not_block(tmp_path, monkeypatch):
    repo = _fresh_repo(tmp_path, monkeypatch)
    fake_uuid = "a1b2c3d4-" + "e5f6-7890-" + "abcd-ef1234567890"
    (repo / "fixture.json").write_text(f'{{"id": "{fake_uuid}"}}\n')
    _git(repo, "add", "fixture.json")
    report = run_scan(str(repo))
    by_name = {c.name: c for c in report.checks}
    assert by_name["Patterns"].passed
    assert not by_name["Judgment"].passed
    assert any("uuid-dashed" in line for line in by_name["Judgment"].findings)


def test_oob_dollar_amounts_warn_by_default_and_block_when_configured(tmp_path, monkeypatch):
    repo = _fresh_repo(tmp_path, monkeypatch)
    large = f"${500 * 1000:,.2f}"
    cents = f"${3847 + 0.23:,.2f}"
    (repo / "pricing.md").write_text(f"Enterprise tier: {large} or {cents}\n")
    _git(repo, "add", "pricing.md")
    r = _run("run")
    assert r.exit_code == 0, r.output
    assert "[WARN]" in r.output
    assert large in r.output

    # Opting into block mode restores hard failure (e.g. personal finance repos)
    (repo / "git-scan.yaml").write_text("thresholds:\n  match: block\n")
    r_block = _run("run")
    assert r_block.exit_code == 1
    assert "[FAIL] Large amounts" in r_block.output


def test_require_user_config_opt_in_refuses_when_missing(tmp_path, monkeypatch):
    repo = _fresh_repo(tmp_path, monkeypatch)
    hooks = tmp_path / "hooks"
    r = _run("hook", "install", "--hooks-dir", str(hooks), "--commit-only", "--require-user-config")
    assert r.exit_code == 0, r.output
    assert cfg_sdk.require_user_config_enabled()

    (repo / "a.txt").write_text("clean\n")
    _git(repo, "add", "a.txt")
    scan = _run("run")
    assert scan.exit_code == 1
    assert "no user config on this machine" in scan.output and "Commit refused" in scan.output


def test_hook_install_defaults_to_push_gate_and_review_with_commit_only_opt_out(tmp_path, monkeypatch):
    _fresh_repo(tmp_path, monkeypatch)
    hooks = tmp_path / "hooks"
    r = _run("hook", "install", "--hooks-dir", str(hooks))
    assert r.exit_code == 0, r.output
    for name in ("pre-commit", "commit-msg", "post-commit", "pre-push"):
        assert hook_state(hooks / name) == "installed", name
    assert cfg_sdk.load_config(".").review_required is True
    assert cfg_sdk.load_config(".").push_review_mode == "auto"

    for val, expected in [("manual", "manual"), ("off", "off"), ("on", "auto"), ("auto", "auto")]:
        res = _run("config", "require-review", val)
        assert res.exit_code == 0, res.output
        assert f"set to {expected}" in res.output
        assert _run("config", "require-review").output.strip() == expected
    bad_mode = _run("config", "require-review", "sometimes")
    assert bad_mode.exit_code == 1 and "auto, manual, or off" in bad_mode.output

    hooks2 = tmp_path / "hooks2"
    r2 = _run("hook", "install", "--hooks-dir", str(hooks2), "--commit-only")
    assert r2.exit_code == 0, r2.output
    assert hook_state(hooks2 / "pre-commit") == "installed"
    assert hook_state(hooks2 / "commit-msg") == "installed"
    assert hook_state(hooks2 / "pre-push") == "absent"
    assert hook_state(hooks2 / "post-commit") == "absent"

    bad = _run("hook", "install", "--hooks-dir", str(hooks2), "--commit-only", "--require-review")
    assert bad.exit_code == 1 and "cannot be combined" in bad.output


def test_config_review_runner_path_option_and_display(tmp_path, monkeypatch):
    _fresh_repo(tmp_path, monkeypatch)
    stub = tmp_path / "custom-cli"
    stub.write_text("#!/bin/sh\nexit 0\n")
    stub.chmod(0o755)

    r = _run("config", "review-runner", "agy", "--path", str(stub))
    assert r.exit_code == 0, r.output
    user_file = Path(os.environ["XDG_CONFIG_HOME"]) / "git-scan" / "git-scan.yaml"
    data = yaml.safe_load(user_file.read_text())
    assert data["review"]["runner"] == {"preset": "agy", "command": str(stub)}

    shown = _run("config", "review-runner")
    assert shown.exit_code == 0 and f"agy ({stub})" in shown.output

    path_out = _run("config", "path").output
    assert "runner" in path_out and str(stub) in path_out

    bad = _run("config", "review-runner", "unknown-cli", "--path", str(stub))
    assert bad.exit_code == 1 and "known preset" in bad.output


def test_oob_review_runs_without_user_config_and_includes_new_builtin_specifics(tmp_path, monkeypatch):
    repo = _fresh_repo(tmp_path, monkeypatch)
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    _git(repo, "remote", "add", "origin", str(remote))
    (repo / "README.md").write_text("# Tool\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-q", "-m", "Initial")
    _git(repo, "push", "-q", "origin", "main")

    (repo / "notes.md").write_text("Simple note\n")
    _git(repo, "add", "notes.md")
    _git(repo, "commit", "-q", "-m", "Add note")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()

    captured = tmp_path / "prompt.txt"
    stub = tmp_path / "stub-runner.py"
    stub.write_text(
        f"#!/usr/bin/env python3\nimport json, sys\n"
        f"open({str(captured)!r}, 'w').write(sys.stdin.read())\n"
        f"print(json.dumps({{'status': 'completed', 'findings': [], 'commits_reviewed': [{sha!r}], 'summary': 'clean'}}))\n"
    )
    stub.chmod(0o755)

    res = review_sdk.review(str(repo), runner=str(stub))
    assert res.clean
    prompt_text = captured.read_text()
    assert "confidential-business" in prompt_text
    assert "sensitive-commentary" in prompt_text


def test_agy_argv_prompt_size_guard_prevents_e2big():
    argv = review_sdk.preset_argv("agy", command="/bin/true")
    huge = "x" * (review_sdk.ARGV_PROMPT_MAX_BYTES + 100)
    with pytest.raises(review_sdk.ReviewError, match="single-argument limit"):
        review_sdk.run_batch(argv, huge, timeout=5)
