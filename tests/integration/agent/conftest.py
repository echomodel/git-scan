"""Live agent tests of git-scan review (Rung 2).

Excluded from bare pytest (pyproject addopts); run with ``make test-agent``.
Discovers a live headless runner (``GIT_SCAN_TEST_RUNNER`` env var, ``claude``
or ``agy`` on PATH, or the ``review.runner`` configured in the user's real
``git-scan.yaml`` captured at import time before ``isolate_config`` redirects
``XDG_CONFIG_HOME``). Every test still runs in full config isolation with no
personal patterns from the host machine.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Optional, Tuple

import pytest
import yaml


def _discover_live_runner() -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Return ``(runner_name, runner_path, model)`` or ``(None, None, None)``."""
    env_runner = os.environ.get("GIT_SCAN_TEST_RUNNER")
    if env_runner:
        env_path = os.environ.get("GIT_SCAN_TEST_RUNNER_PATH")
        env_model = os.environ.get("GIT_SCAN_TEST_MODEL")
        exe = env_path or env_runner
        if shutil.which(exe):
            return env_runner, env_path, env_model

    if shutil.which("claude"):
        return "claude", None, os.environ.get("GIT_SCAN_TEST_MODEL") or "claude-opus-5-5"

    if shutil.which("agy"):
        return "agy", None, os.environ.get("GIT_SCAN_TEST_MODEL")

    # Fall back to the machine's real user config (read once before tests isolate XDG_CONFIG_HOME)
    xdg = os.environ.get("XDG_CONFIG_HOME", "")
    base = Path(xdg) if xdg else Path.home() / ".config"
    real_cfg = base / "git-scan" / "git-scan.yaml"
    if real_cfg.is_file():
        try:
            data = yaml.safe_load(real_cfg.read_text()) or {}
        except Exception:
            data = {}
        rev = data.get("review") or {}
        model = os.environ.get("GIT_SCAN_TEST_MODEL") or rev.get("model")
        runner = rev.get("runner")
        candidates = runner if isinstance(runner, list) else ([runner] if runner else [])
        for c in candidates:
            if isinstance(c, dict):
                preset, cmd = c.get("preset"), c.get("command")
                if preset in ("claude", "agy") and isinstance(cmd, str) and shutil.which(cmd):
                    return preset, cmd, model
            elif isinstance(c, str) and shutil.which(c):
                return c, None, model

    return None, None, None


LIVE_RUNNER, LIVE_RUNNER_PATH, LIVE_MODEL = _discover_live_runner()

requires_runner = pytest.mark.skipif(
    LIVE_RUNNER is None,
    reason="no live review runner (claude, agy, or configured review.runner) found",
)
# Backward-compatible alias
requires_claude = requires_runner
MODEL = LIVE_MODEL or "claude-opus-5-5"


def configure_live_runner(run_cli) -> None:
    """Apply the discovered live runner and pinned model into the isolated test config."""
    assert LIVE_RUNNER is not None
    if LIVE_RUNNER_PATH:
        r = run_cli("config", "review-runner", LIVE_RUNNER, "--path", LIVE_RUNNER_PATH)
    else:
        r = run_cli("config", "review-runner", LIVE_RUNNER)
    assert r.exit_code == 0, r.output
    if LIVE_MODEL:
        rm = run_cli("config", "review-model", LIVE_MODEL)
        assert rm.exit_code == 0, rm.output
