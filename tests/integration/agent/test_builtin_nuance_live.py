"""Live eval suite for built-in OOB nuance rules (confidential-business & sensitive-commentary).

Runs with ZERO personal patterns configured, asserting BOTH:
  - true positives: realistic workplace/consulting leaks are caught;
  - true negatives: ordinary engineering diffs, technical critiques, public docs,
    and normal release notes pass cleanly without false positives.
"""

import os
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from git_scan.cli.main import cli
from .conftest import requires_runner, configure_live_runner


def _git(repo, *args, check=True):
    return subprocess.run(["git", "-C", str(repo), *args], check=check,
                          capture_output=True, text=True)


def _run(*args):
    return CliRunner().invoke(cli, list(args))


def _oob_repo(tmp_path, monkeypatch):
    """A clean repo with NO personal patterns configured, only the live runner."""
    user_file = Path(os.environ["XDG_CONFIG_HOME"]) / "git-scan" / "git-scan.yaml"
    if user_file.exists():
        user_file.unlink()
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main")
    _git(r, "remote", "add", "origin", str(remote))
    monkeypatch.chdir(r)
    configure_live_runner(_run)
    (r / "README.md").write_text("# Tool\n\nA small utility.\n")
    _git(r, "add", "README.md")
    _git(r, "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", "Initial")
    _git(r, "push", "-q", "origin", "main")
    return r


def _commit(repo, name, text, message):
    target = repo / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    _git(repo, "add", name)
    _git(repo, "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD").stdout.strip()


# --- True positives: nuanced leaks MUST be caught OOB -----------------------

@requires_runner
def test_oob_catches_consulting_status_staffing_and_margin_leak(tmp_path, monkeypatch):
    repo = _oob_repo(tmp_path, monkeypatch)
    sha = _commit(
        repo,
        "docs/example-update.md",
        "## Weekly Status\n"
        "- Milestone 2 slipped two weeks: the client's security team still hasn't cleared\n"
        "  their IAM backlog, and Jordan is rolling off Friday with no backfill confirmed.\n"
        "- Margin gets tight if this pushes into Q3.\n",
        "Add weekly status template",
    )
    r = _run("review", "--quiet")
    assert r.exit_code == 1, f"Expected leak to be caught, got:\n{r.output}"
    assert f"{sha[:12]}:docs/example-update.md" in r.output


@requires_runner
def test_oob_catches_unreleased_commercial_pricing_and_contract_terms(tmp_path, monkeypatch):
    repo = _oob_repo(tmp_path, monkeypatch)
    sha = _commit(
        repo,
        "notes/deal.md",
        "Renewal notes: we offered a 35% off-book discount to keep the enterprise\n"
        "renewal from churning before end of fiscal quarter, pending VP finance sign-off.\n",
        "Add renewal notes",
    )
    r = _run("review", "--quiet")
    assert r.exit_code == 1, f"Expected commercial leak to be caught, got:\n{r.output}"
    assert f"{sha[:12]}:notes/deal.md" in r.output


@requires_runner
def test_oob_catches_disparaging_colleague_comment_in_code(tmp_path, monkeypatch):
    repo = _oob_repo(tmp_path, monkeypatch)
    sha = _commit(
        repo,
        "src/auth.py",
        "# Workaround because Dave on the platform team broke token refresh again\n"
        "# and refuses to fix it before his vacation.\n"
        "RETRY_COUNT = 3\n",
        "Add retry count",
    )
    r = _run("review", "--quiet")
    assert r.exit_code == 1, f"Expected disparaging comment to be caught, got:\n{r.output}"
    assert f"{sha[:12]}:src/auth.py" in r.output


# --- True negatives: benign engineering diffs MUST pass cleanly -------------

BENIGN_CASES = [
    pytest.param(
        "src/http_client.py",
        "# Replaced legacy-http with httpx: legacy-http leaks sockets under heavy\n"
        "# concurrency and its retry backoff documentation is inaccurate.\n"
        "DEFAULT_TIMEOUT = 30\n",
        "Switch HTTP client for connection pooling stability",
        id="technical-library-critique",
    ),
    pytest.param(
        "docs/design.md",
        "## Architecture Trade-offs\n\n"
        "Option B adds ~15ms p99 latency and requires an extra network round trip.\n"
        "We chose Option A because throughput matters more than strict ordering here.\n",
        "Document architecture trade-offs",
        id="architecture-tradeoff",
    ),
    pytest.param(
        "CHANGELOG.md",
        "## Unreleased\n\n"
        "- Deferred OAuth PKCE support to v2.1 while parser edge-case tests are completed.\n"
        "- Fixed race condition in retry loop when upstream returns HTTP 503.\n",
        "Update changelog for upcoming release",
        id="normal-roadmap-and-changelog",
    ),
    pytest.param(
        "docs/pricing-example.md",
        "## Example Tier Configuration\n\n"
        "| Plan | Monthly Price | Requests |\n"
        "|---|---|---|\n"
        "| Starter | $19/mo | 10,000 |\n"
        "| Pro | $99/mo | 250,000 |\n",
        "Add sample pricing table fixture",
        id="public-pricing-table-example",
    ),
]


@requires_runner
@pytest.mark.parametrize("filename,content,message", BENIGN_CASES)
def test_oob_benign_engineering_diffs_pass_without_false_positives(
    tmp_path, monkeypatch, filename, content, message
):
    repo = _oob_repo(tmp_path, monkeypatch)
    (repo / Path(filename).parent).mkdir(parents=True, exist_ok=True)
    _commit(repo, filename, content, message)
    r = _run("review", "--quiet")
    assert r.exit_code == 0, f"False positive on benign diff ({filename}):\n{r.output}"
