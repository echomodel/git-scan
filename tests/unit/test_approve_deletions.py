"""Approved deletions: in an eligible private clone the user can let one
change delete what is already on the remote's default branch, and the
commit hooks, the review and the push gate all go by that approval. Real
hooks, commits and pushes; a stand-in gh reports the visibility and a stub
stands in for the reviewer."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from git_scan.cli.main import cli
from git_scan.sdk import deletions, marks, relaxed
from git_scan.sdk.hooks import install_hook

GH_STUB = 'import os\nprint(os.environ.get("STUB_GH", "private"))\n'
# Reports every "Jane Doe" and "Rosa" it is shown, like a reviewer that
# recognises a name no pattern lists.
REVIEWER_STUB = '''import json, os, re, sys
prompt = sys.stdin.read()
open(os.environ["STUB_PROMPT_OUT"], "a").write(prompt)
body = prompt[prompt.index("# Commits ("):]
seen = re.findall(r"^## commit ([0-9a-f]{12})$", body, re.M)
found = [{"category": "names", "value": n, "location": seen[0] + ":notes.md:1", "note": "a person"}
         for n in ("Jane Doe", "Rosa") if n in body]
print(json.dumps({"status": "completed", "findings": found, "acknowledged": [],
                  "commits_reviewed": seen, "summary": "done"}))
'''
EMAIL = "jane@" + "vendorco.io"
TOKENISH = "".join(["k9Xw2", "Qz7Lm4", "Vt8Rb3", "Np6Yc1", "Hd5"])   # entropy only; no pattern names it
ORIGINAL = f"""# Notes
Jane Doe, {EMAIL}
she lives in Springfield
key {TOKENISH}
ask Rosa about the gate
the pump runs at noon
"""
CLEANED = "# Notes\nthe pump runs at noon\n"


def _run(*args, input=None):
    return CliRunner().invoke(cli, list(args), input=input)


def _git(repo, *args, check=True):
    return subprocess.run(["git", "-C", str(repo), *args], check=check, capture_output=True, text=True)


def _stage(repo, text, name="notes.md"):
    (repo / name).write_text(text)
    _git(repo, "add", name)


def _commit(repo, *args):
    res = _git(repo, "commit", "-q", "-m", "tidy the notes", *args, check=False)
    return res, _git(repo, "rev-parse", "HEAD").stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A clone of a private GitHub repository whose main already holds the
    values, eligible for relaxed reviews, with every hook installed. Pushes
    go to a local bare repository."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(f"#!{sys.executable}\n" + GH_STUB)
    gh.chmod(0o755)
    stub = tmp_path / "reviewer.py"
    stub.write_text(REVIEWER_STUB)
    monkeypatch.setenv("STUB_PROMPT_OUT", str(tmp_path / "prompts.txt"))
    monkeypatch.setenv("PATH", os.pathsep.join([str(bin_dir), str(Path(sys.executable).parent),
                                                os.environ["PATH"]]))
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main")
    _git(r, "remote", "add", "origin", "https://github.com/octo/notes.git")
    _git(r, "remote", "set-url", "--push", "origin", str(remote))
    _stage(r, ORIGINAL)
    _git(r, "commit", "-q", "-m", "start")
    _git(r, "push", "-q", "origin", "main")
    _git(r, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(r, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    _git(r, "switch", "-q", "-c", "tidy")
    monkeypatch.chdir(r)
    install_hook(tmp_path / "hooks", pre_push=True)
    for args in (["config", "review-runner", f"{sys.executable} {stub}"],
                 ["config", "require-review", "auto"],
                 ["patterns", "add", "me", "--pattern", "Jane Doe", "--category", "name"],
                 ["patterns", "add", "town", "--pattern", "Springfield", "--category", "city",
                  "--match", "judgment"],
                 ["relax"]):
        res = _run(*args)
        assert res.exit_code == 0, res.output
    return r


def test_an_approved_deletion_commits_is_reviewed_and_pushes_whatever_rule_it_matches(repo, tmp_path):
    _stage(repo, CLEANED)
    refused, _ = _commit(repo)
    said = refused.stdout + refused.stderr
    assert refused.returncode != 0
    for check in ("Patterns", "Email addresses", "Entropy scan", "Judgment"):
        assert f"[FAIL] {check}" in said
    assert "git-scan approve-deletions" in said

    r = _run("approve-deletions", "--yes")
    assert r.exit_code == 0, r.output
    done, sha = _commit(repo)
    assert done.returncode == 0, done.stdout + done.stderr
    assert marks.SCANNED in marks.marks_on(sha)

    pushed = _git(repo, "push", "origin", "tidy", check=False)
    assert pushed.returncode == 0, pushed.stderr
    assert marks.REVIEWED in marks.marks_on(sha)
    prompt = (tmp_path / "prompts.txt").read_text()
    body = prompt[prompt.index("# Commits ("):]
    assert deletions.WITHHELD in body
    for value in ("Jane Doe", EMAIL, "Springfield", TOKENISH, "Rosa"):
        assert value not in body


def test_listing_shows_what_would_be_covered_and_records_nothing(repo):
    _stage(repo, CLEANED)
    r = _run("approve-deletions")
    assert r.exit_code == 0, r.output
    assert "to approve: 4 line(s)" in r.output and "origin/main" in r.output
    for value in ("Jane Doe", EMAIL, "Springfield", TOKENISH):
        assert value in r.output
    assert "Rosa" not in r.output                     # nothing flags it, so only -v lists it
    assert "Rosa" in _run("approve-deletions", "-v").output
    assert "Nothing recorded" in r.output
    assert _commit(repo)[0].returncode != 0


def test_the_push_gate_scans_an_approved_commit_the_hooks_did_not_see(repo):
    _stage(repo, CLEANED)
    _, sha = _commit(repo, "--no-verify")
    refused = _git(repo, "push", "origin", "tidy", check=False)
    assert refused.returncode != 0
    assert "git-scan approve-deletions --commit" in refused.stderr
    r = _run("approve-deletions", "--commit", sha[:12], "--yes")
    assert r.exit_code == 0, r.output
    pushed = _git(repo, "push", "origin", "tidy", check=False)
    assert pushed.returncode == 0, pushed.stderr


@pytest.mark.parametrize("text", [
    CLEANED + "Jane Doe moved down here\n",           # a move
    ORIGINAL.replace("Jane Doe,", "JANE DOE:"),       # a reworded line, another case
])
def test_a_value_still_in_the_added_lines_is_not_a_deletion(repo, text):
    _stage(repo, text)
    r = _run("approve-deletions", "--yes")
    assert r.exit_code != 0 and "still in what this change adds" in r.output
    assert _commit(repo)[0].returncode != 0


def test_a_value_in_the_commits_own_message_is_not_a_deletion(repo):
    _stage(repo, CLEANED)
    _git(repo, "commit", "-q", "--no-verify", "-m", "drop Jane Doe")
    r = _run("approve-deletions", "--commit", "HEAD", "--yes")
    assert r.exit_code != 0 and "commit message:1" in r.output


def test_the_message_of_an_approved_change_is_still_scanned(repo):
    _stage(repo, CLEANED)
    assert _run("approve-deletions", "--yes").exit_code == 0
    refused = _git(repo, "commit", "-m", "drop Jane Doe", check=False)
    assert refused.returncode != 0 and "commit message refused" in refused.stdout + refused.stderr


def test_a_value_added_and_deleted_in_unpushed_commits_does_not_qualify(repo):
    _stage(repo, "Jane Doe wrote this\n", "draft.md")
    _git(repo, "commit", "-q", "--no-verify", "-m", "draft")
    _stage(repo, "nobody\n", "draft.md")
    r = _run("approve-deletions", "--yes")
    assert r.exit_code != 0
    assert "not on origin/main" in r.output and "draft.md:1" in r.output


def test_an_unflagged_line_that_is_not_on_the_default_branch_is_not_covered(repo, tmp_path):
    _stage(repo, "ask Rosa again\n", "draft.md")
    _git(repo, "commit", "-q", "--no-verify", "-m", "draft")
    _git(repo, "rm", "-q", "draft.md")
    _stage(repo, CLEANED)
    r = _run("approve-deletions", "--yes")
    assert r.exit_code == 0 and "Not covered, and checked as always: 1" in r.output
    done, sha = _commit(repo)
    assert done.returncode == 0, done.stderr
    assert _run("review", "--range", "HEAD^..HEAD").exit_code != 0
    assert "ask Rosa again" in (tmp_path / "prompts.txt").read_text()


def test_the_approval_covers_exactly_the_staged_change(repo):
    _stage(repo, CLEANED)
    assert _run("approve-deletions", "--yes").exit_code == 0
    _stage(repo, "more\n", "other.md")
    assert _commit(repo)[0].returncode != 0


def test_an_amended_commit_needs_its_own_approval(repo):
    _stage(repo, CLEANED)
    assert _run("approve-deletions", "--yes").exit_code == 0
    done, first = _commit(repo)
    assert done.returncode == 0
    amended = _git(repo, "commit", "-q", "--amend", "-m", "tidy", check=False)
    assert amended.returncode == 0, amended.stderr
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    assert sha != first and not deletions.approved_for(str(repo), [sha])


def test_an_amend_with_an_approved_deletion_is_left_for_the_gate(repo):
    _stage(repo, "hello\n", "other.md")
    assert _commit(repo)[0].returncode == 0
    _stage(repo, CLEANED)
    assert _run("approve-deletions", "--yes").exit_code == 0
    amended = _git(repo, "commit", "-q", "--amend", "--no-edit", check=False)
    assert amended.returncode == 0, amended.stderr
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    assert marks.SCANNED not in marks.marks_on(sha) and not deletions.approved_for(str(repo), [sha])
    assert _git(repo, "push", "origin", "tidy", check=False).returncode != 0


def test_refused_in_a_clone_that_is_not_eligible(repo):
    assert _run("relax", "--remove").exit_code == 0
    _stage(repo, CLEANED)
    r = _run("approve-deletions", "--yes")
    assert r.exit_code != 0 and "not marked eligible" in r.output
    assert "approve-deletions" not in _run("run").output         # nor is it suggested


def test_refused_and_no_longer_applied_once_the_repository_is_public(repo, monkeypatch):
    _stage(repo, CLEANED)
    assert _run("approve-deletions", "--yes").exit_code == 0
    assert _run("run").exit_code == 0
    monkeypatch.setenv("STUB_GH", "public")
    _git(repo, "config", "--local", "--unset", relaxed.KEY_CHECKED)
    assert _run("run").exit_code != 0
    r = _run("approve-deletions", "--yes")
    assert r.exit_code != 0 and "not private" in r.output


def test_a_change_that_removes_nothing_has_nothing_to_approve(repo):
    _stage(repo, "hello\n", "other.md")
    r = _run("approve-deletions", "--yes")
    assert r.exit_code != 0 and "removes no lines" in r.output


def test_the_record_holds_no_deleted_text_and_no_settings_change(repo):
    config = Path(os.environ["XDG_CONFIG_HOME"]) / "git-scan" / "git-scan.yaml"
    before = config.read_text()
    _stage(repo, CLEANED)
    assert _run("approve-deletions", "--yes").exit_code == 0
    staged = (repo / ".git" / "git-scan-approved-deletions").read_text()
    _, sha = _commit(repo)
    note = json.dumps(marks.review_note(sha))
    assert marks.DELETIONS in note
    for value in ("Jane Doe", EMAIL, "Springfield", TOKENISH, "Rosa"):
        assert value not in staged and value not in note
    assert config.read_text() == before


def test_works_from_a_subdirectory_and_for_a_renamed_file(repo, monkeypatch):
    _git(repo, "mv", "notes.md", "log.md")
    (repo / "docs").mkdir()
    _stage(repo, ORIGINAL.replace(f"Jane Doe, {EMAIL}\n", ""), "log.md")
    monkeypatch.chdir(repo / "docs")
    r = _run("approve-deletions", "--yes")
    assert r.exit_code == 0, r.output
    done, _ = _commit(repo)
    assert done.returncode == 0, done.stderr


def test_withhold_drops_the_context_after_a_hunk_header():
    patch = ("diff --git a.py a.py\n--- a.py\n+++ a.py\n@@ -4 +3,0 @@ def jane_doe():\n-secret\n")
    [(_, line)] = deletions.iter_diff(patch, "commit")
    out = deletions.withhold(patch, {deletions.key(line)})
    assert "jane_doe" not in out and "secret" not in out
    assert "@@ -4 +3,0 @@\n-" + deletions.WITHHELD in out
