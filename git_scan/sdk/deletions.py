"""Approved deletions: letting a commit remove what the remote already has.

A removed line is scanned and reviewed like an added one, because deleting
a value leaves it in history. In a private repository that rule can stand
in the way of the cleanup itself: the value is already on the default
branch, and a commit that takes it out is refused for containing it.

``approve`` lets one change through, on the user's say-so. ``examine``
works out what an approval would cover and refuses it unless all of this
holds:

- the clone is eligible for a relaxed review and its host, asked again
  now, still reports it private (``relaxed.check_use``);
- every removed line the scan flags is, as a whole line, in the default
  branch of ``origin`` at the point this work forked from it, so a secret
  added and deleted in unpushed commits doesn't qualify;
- no value the scan flags on a removed line is still in what the change
  adds (its added lines, and its message for a commit already made): a
  moved or reworded line shows as a removal and an addition, and is not a
  deletion.

The approval covers the removed lines of that change that are on the
default branch, and nothing else: added lines, messages, names and
identities are checked as always. The scan leaves the covered lines out
(``drop_approved``), and the review sends the reviewer the patch with their
text withheld (``withhold``), so neither depends on what kind of rule
matched. Both apply an approval only while ``relaxed.commit_mode`` holds.

Like an acknowledgement, an approval of the staged change is bound to the
staged tree, and to the commit it was made on; the post-commit hook carries
it into the new commit's review note. A rewritten commit has none. The
record holds each line's place and a digest of its text, not the text.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set, Tuple

from . import marks, relaxed
from .config import load_config
from .sources import Line, ScanInput, commit_lines, iter_diff, staged_lines
from .steps import run_all_steps

WITHHELD = "[git-scan: approved deletion, text withheld]"
LS_REMOTE_TIMEOUT = 30

Key = Tuple[str, int, str]          # path, line number before the change, digest


class DeletionError(ValueError):
    """The deletions can't be approved; the message says why."""


@dataclass
class Deletions:
    """What an approval of one change covers."""

    basis: str                                             # why the repository qualifies
    base: str                                              # the default branch, as REMOTE/NAME
    commit: Optional[str] = None                           # None: the staged change
    findings: List[str] = field(default_factory=list)      # what the scan flags on removed lines
    lines: List[Line] = field(default_factory=list)        # every line covered
    uncovered: List[Line] = field(default_factory=list)    # removed, not on the default branch
    recorded: bool = False


def _git(repo_path: str, *args: str, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo_path, capture_output=True, text=True,
                          errors="replace", **kwargs)


def key(line: Line) -> Key:
    digest = hashlib.sha256(line.text.encode("utf-8", "surrogateescape")).hexdigest()
    return line.file, line.line or 0, digest


# --- what may be approved ---------------------------------------------------------

def _default_branch(repo_path: str) -> str:
    """The name of ``origin``'s default branch: as the clone recorded it,
    else as the remote answers now."""
    res = _git(repo_path, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")
    if res.returncode == 0:
        return res.stdout.strip()[len("refs/remotes/origin/"):]
    try:
        res = _git(repo_path, "ls-remote", "--symref", "origin", "HEAD",
                   timeout=LS_REMOTE_TIMEOUT, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except subprocess.TimeoutExpired:
        raise DeletionError("origin did not answer when asked for its default branch")
    m = re.search(r"^ref: refs/heads/(\S+)\tHEAD$", res.stdout, re.M)
    if res.returncode != 0 or not m:
        raise DeletionError("can't tell which branch is the default on origin")
    return m.group(1)


def _fork_point(repo_path: str, rev: str) -> Tuple[str, str]:
    """``(commit, name)``: the newest commit of the default branch that
    ``rev`` is built on. Its content is on the remote."""
    branch = _default_branch(repo_path)
    ref = f"refs/remotes/origin/{branch}"
    if _git(repo_path, "rev-parse", "--verify", "--quiet", ref).returncode != 0:
        raise DeletionError(f"origin/{branch} is not in this clone; run: git fetch origin {branch}")
    base = _git(repo_path, "merge-base", rev, ref).stdout.strip()
    if not base:
        raise DeletionError(f"this change shares no history with origin/{branch}")
    return base, f"origin/{branch}"


def _lines_at(repo_path: str, commit: str, texts: Iterable[str]) -> Set[str]:
    """Which of ``texts`` are whole lines of some file in ``commit``."""
    wanted = {t for t in texts if t.strip()}
    if not wanted:
        return set()
    res = _git(repo_path, "-c", "submodule.recurse=false", "grep", "-h", "-a", "-F",
               "--no-color", "--no-line-number", "--no-column", "-f", "-", commit, "--", ":/",
               input="\n".join(sorted(wanted)) + "\n")
    if res.returncode > 1:
        raise DeletionError(res.stderr.strip() or "git grep failed")
    return wanted & set(res.stdout.splitlines())


def _still_there(value: str, added: Iterable[Line]) -> Optional[Line]:
    """The first added line holding ``value`` as a word of its own, in any case."""
    regex = re.compile(rf"(?<!\w){re.escape(value)}(?!\w)", re.IGNORECASE)
    return next((ln for ln in added if regex.search(ln.text)), None)


def _places(lines: List[Line], limit: int = 10) -> str:
    shown = [f"  {ln.file}:{ln.line}" for ln in lines[:limit]]
    if len(lines) > limit:
        shown.append(f"  ... and {len(lines) - limit} more")
    return "\n".join(shown)


def examine(repo_path: str = ".", commit: Optional[str] = None) -> Deletions:
    """What approving the deletions of the staged change (or of ``commit``)
    would cover. Writes nothing; DeletionError when they don't qualify."""
    config = load_config(repo_path)
    try:
        basis = relaxed.check_use(repo_path, config)
    except relaxed.RelaxedError as e:
        raise DeletionError(f"deletions can't be approved here: {e}")
    config.relaxed = True             # as the commit scan reads them in this clone

    sha = None
    if commit:
        sha = _git(repo_path, "rev-parse", "--verify", "--quiet",
                   f"{commit}^{{commit}}").stdout.strip()
        if not sha:
            raise DeletionError(f"'{commit}' is not a commit in this repository")
        content = [ln for ln in commit_lines(repo_path, sha) if ln.kind != "identity"]
    else:
        content = staged_lines(repo_path)
    removed = [ln for ln in content if ln.kind == "removed" and ln.text.strip()]
    added = [ln for ln in content if ln.kind == "added"]
    if not removed:
        raise DeletionError("nothing to approve: "
                            + (f"{sha[:12]}" if sha else "the staged change") + " removes no lines")

    base, base_name = _fork_point(repo_path, f"{sha}^1" if sha else "HEAD")
    known = _lines_at(repo_path, base, (ln.text for ln in removed))

    # The commits scope, whichever change this is: judgment matches are
    # listed even when the staged change was already acknowledged.
    checks = [c for c in run_all_steps(repo_path, config=config, scan_input=ScanInput(
        content=removed, names=[], scope="commits")) if not c.passed and not c.skipped]
    broken = [c.name for c in checks if not c.data]
    if broken:
        raise DeletionError("a check didn't say what it found: " + ", ".join(broken))
    flagged = [m for c in checks for m in c.data]

    at = {(ln.file, ln.line): ln for ln in removed}
    lines = [at[place] for place in dict.fromkeys((m["path"], m["line"]) for m in flagged)]
    unknown = [ln for ln in lines if ln.text not in known]
    if unknown:
        raise DeletionError(f"these flagged lines are not on {base_name}, so deleting them is not "
                            "removing something the remote already has:\n" + _places(unknown)
                            + "\nTake the value out of the unpushed commits that hold it instead.")
    kept = {}
    for m in flagged:
        ln = _still_there(m["text"], added) if m["text"].strip() else None
        if ln is not None:
            kept.setdefault((ln.file, ln.line), ln)
    if kept:
        raise DeletionError("a value on a removed line is still in what this change adds, so it is "
                            "not only a deletion:\n" + _places(list(kept.values())))

    findings = [f"{at[(m['path'], m['line'])].where()} [{m['entry'] or c.name}] {m['text']}"
                for c in checks for m in c.data]
    return Deletions(basis=basis, base=base_name, commit=sha,
                     findings=list(dict.fromkeys(findings)),
                     lines=[ln for ln in removed if ln.text in known],
                     uncovered=[ln for ln in removed if ln.text not in known])


def approve(repo_path: str = ".", commit: Optional[str] = None) -> Deletions:
    """``examine``, then record the approval: for the staged change until it
    is committed, or in the review note of ``commit``."""
    found = examine(repo_path, commit)
    if not found.lines:
        raise DeletionError(f"nothing to approve: no removed line is on {found.base}")
    keys = [list(key(ln)) for ln in found.lines]
    if found.commit:
        marks.update_review_note(found.commit, {marks.DELETIONS: keys}, repo_path)
    else:
        marks.record_deletions(repo_path, keys)
    found.recorded = True
    return found


# --- applying an approval -----------------------------------------------------------

def _keys(raw) -> Set[Key]:
    return {tuple(k) for k in raw or [] if isinstance(k, list) and len(k) == 3}


def approved_for(repo_path: str, commits: Iterable[str]) -> Dict[str, Set[Key]]:
    """The approved lines of each commit (full ids) that has any."""
    commits = set(commits) & marks.noted_commits(repo_path)
    found = {sha: _keys(marks.review_note(sha, repo_path).get(marks.DELETIONS)) for sha in commits}
    return {sha: keys for sha, keys in found.items() if keys}


def drop_approved(repo_path: str, scan_input: ScanInput) -> int:
    """Leave approved removed lines out of a scan's content. Returns how many.

    Only for a scan in relaxed mode: the caller checks ``commit_mode``."""
    if scan_input.scope == "staged":
        approved = {None: _keys(marks.approved_deletions(repo_path))}
    elif scan_input.scope == "commits":
        approved = approved_for(repo_path, scan_input.commits)
    else:
        return 0
    if not any(approved.values()):
        return 0

    def covered(ln: Line) -> bool:
        return (ln.kind == "removed" and ln.source in ("staged", "commit")
                and key(ln) in approved.get(ln.commit, ()))

    before = len(scan_input.content)
    scan_input.content = [ln for ln in scan_input.content if not covered(ln)]
    return before - len(scan_input.content)


def withhold(patch: str, approved: Set[Key]) -> str:
    """``patch`` with the text of each approved removed line replaced, and
    without the context git prints after a hunk's line numbers, which can
    quote one of those lines."""
    raw = patch.splitlines()
    for i, ln in iter_diff(patch, "commit"):
        if ln.kind == "removed" and key(ln) in approved:
            raw[i] = "-" + WITHHELD
    return "\n".join(re.sub(r"^(@@ -\S+ \+\S+ @@).*", r"\1", text) for text in raw)
