"""Dollar amount checks for sensitive financial data in changed lines."""

import re
from typing import List

from ..utils import CheckResult, match_data

DOLLAR_PATTERN = re.compile(r"\$[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{2})?")

ACCEPTABLE_IRS_AMOUNTS = {
    "176,100", "168,600", "160,200",
    "23,200", "23,850", "94,300", "96,950", "201,050", "206,700",
    "383,900", "394,600", "487,450", "501,050", "731,200", "751,600",
    "29,200", "30,000",
    "250,000",
}


def parse_amount(s: str) -> float:
    try:
        return float(s.replace("$", "").replace(",", ""))
    except ValueError:
        return 0.0


def is_acceptable(s: str) -> bool:
    return s.replace("$", "").lstrip("0") in ACCEPTABLE_IRS_AMOUNTS


def is_round(amount: float) -> bool:
    if amount >= 10000:
        return amount % 1000 == 0
    return amount % 100 == 0


def run_checks(repo_path: str, config=None, scan_input=None, **kwargs) -> List[CheckResult]:
    thresholds = config.thresholds if config else {}
    mode = thresholds.get("match", "warn")
    if mode == "ignore":
        return [CheckResult("Dollar amounts", True, skipped=True, info="off")]
    large_threshold = thresholds.get("large_amount", 300000)
    nonround_threshold = thresholds.get("suspicious_nonround", 10000)
    cents_threshold = thresholds.get("cents_review", 500)

    large_findings, nonround_findings, cents_findings = [], [], []

    for ln in (scan_input.content if scan_input else []):
        for m in DOLLAR_PATTERN.finditer(ln.text):
            amount_str = m.group(0)
            amount = parse_amount(amount_str)
            if is_acceptable(amount_str):
                continue
            if amount >= large_threshold:
                large_findings.append((ln, amount_str))
            if amount >= nonround_threshold and not is_round(amount):
                nonround_findings.append((ln, amount_str))
            cents = round((amount % 1) * 100)
            if cents != 0 and amount >= cents_threshold:
                cents_findings.append((ln, amount_str))

    def _result(name: str, matches: list) -> CheckResult:
        findings = [f"{ln.where()} {amount}" for ln, amount in matches]
        if mode == "warn":
            info = f"{len(findings)} match(es), reported and passed" if findings else None
            return CheckResult(name, True, findings[:10], info=info)
        return CheckResult(name, not findings, findings[:10],
                           data=[match_data(ln, amount) for ln, amount in matches])

    return [
        _result(f"Large amounts (>= ${large_threshold:,})", large_findings),
        _result("Non-round suspicious amounts", nonround_findings),
        _result("Amounts with cents", cents_findings),
    ]
