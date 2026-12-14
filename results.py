"""Evidence, judgement and coverage stay separate, even if a source fails."""
from dataclasses import dataclass, field
from datetime import datetime
import os
import re

VERSION = "5.0.0"
SEVERITY = {"OK": 0, "Warning": 1, "Problem": 2}
CONFIDENCE = {"Low": 1, "Medium": 2, "High": 3}


def local_time(value: datetime) -> str:
    return value.astimezone().isoformat(sep=" ", timespec="seconds")


def redact(value: object) -> str:
    """Defence in depth. Collectors must first omit private fields and raw messages."""
    text = re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", " ", str(value))
    text = re.sub(r"(?i)(?:[a-z]:[\\/]|\\\\|//|/users/|/home/)\S[^\r\n]*", "[path]", text)
    text = re.sub(r"(?i)\b(?:password|token|secret|serial(?: number)?|user(?:name)?|computer(?:name)?)\s*[:=].*", "[private]", text)
    text = re.sub(r"(?i)\b(?:[a-z0-9]{5}-){4}[a-z0-9]{5}\b|\b[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}\b", "[private]", text)
    text = re.sub(r"[\w.+-]+@[\w.-]+|\b\w+\\[\w.-]+", "[account]", text)
    text = re.sub(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)", "[IP]", text)
    text = re.sub(r"(?i)(?<![\w:])(?:[\da-f]{0,4}:){3,7}[\da-f]{0,4}(?:%\w+)?(?!\w)|::[\da-f]+", "[IP]", text)
    for key in ("USERNAME", "COMPUTERNAME"):
        name = os.getenv(key)
        if name:
            text = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", "[private]", text, flags=re.I)
    return text


@dataclass
class Finding:
    title: str
    component: str
    severity: str
    observed: str
    interpretation: str
    alternatives: str
    confidence: str
    reason: str
    steps: list[str]
    verify: str
    recurrence: int = 1
    latest: datetime | None = None


@dataclass
class Table:
    title: str
    headers: list[str]
    rows: list[list[str]]


@dataclass
class Check:
    name: str
    summary: str
    coverage: str
    findings: list[Finding] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    # Some evidence can be displayed without giving it a health judgement.
    context_label: str = ""
    # Only explicitly selected numeric readings can enter an opt-in snapshot.
    metrics: dict[str, int] = field(default_factory=dict)

    @property
    def severity(self) -> str | None:
        if self.coverage in ("Could not check", "Not applicable"):
            return None
        if self.context_label and not self.findings:
            return None
        return max((item.severity for item in self.findings), key=SEVERITY.get, default="OK")

    @property
    def label(self) -> str:
        if self.coverage in ("Could not check", "Not applicable"):
            return ""
        return self.severity or self.context_label


def ranked(checks: list[Check]) -> list[Finding]:
    def priority(item: Finding):
        return (SEVERITY[item.severity], CONFIDENCE[item.confidence], item.recurrence,
                item.latest.timestamp() if item.latest else float("-inf"))

    return sorted([item for check in checks for item in check.findings],
                  key=priority, reverse=True)
