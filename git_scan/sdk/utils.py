"""Shared utilities for scanner modules."""

import subprocess
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass
class CheckResult:
    """Result of a single check."""
    name: str
    passed: bool
    findings: List[str] = field(default_factory=list)
    skipped: bool = False
    error: Optional[str] = None
    info: Optional[str] = None
    data: List[dict] = field(default_factory=list)   # every match on a content line of a failing check (match_data)


def match_data(line, text: str, entry: Optional[str] = None) -> dict:
    """One match for ``CheckResult.data``: the entry that names it, if any,
    the file, the side of the change, the line and the matched text."""
    return {"entry": entry, "path": line.file, "side": line.kind, "line": line.line, "text": text}


def run_cmd(cmd: str, cwd: str, timeout: int = 300) -> Tuple[int, str, str]:
    """Run a shell command and return (returncode, stdout, stderr)."""
    try:
        result = subprocess.run(
            cmd, shell=True, cwd=cwd,
            capture_output=True, text=True, timeout=timeout
        )
        return result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired:
        return -1, "", f"Command timed out after {timeout}s"
    except Exception as e:
        return -1, "", str(e)
