"""Data models and 5-state taxonomy for Lost in Translation (`localcheck`)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

PROJECT_NAME = "Lost in Translation"
ALIAS = "localcheck"
VERSION = "0.1.0"

TAXONOMY_STATES = ("PASS", "FAIL", "WARNING", "NOT_RUN", "UNKNOWN")

PASS = "PASS"
FAIL = "FAIL"
WARNING = "WARNING"
NOT_RUN = "NOT_RUN"
UNKNOWN = "UNKNOWN"


@dataclass
class LocaleFinding:
    """Single deterministic finding from a locale, plural, RTL, hardcoded, or overflow check."""

    rule_id: str
    category: str
    status: str
    locale: str
    message: str
    file_path: str = ""
    line: int | None = None
    key: str = ""
    evidence: str = ""
    fix_hint: str = ""
    suggested_patch: str = ""
    human_review_required: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LocaleScorecard:
    """Passport inspection scorecard for one target locale."""

    locale: str
    file_path: str
    total_base_keys: int = 0
    translated_keys: int = 0
    fallback_resolved_keys: int = 0
    missing_keys: int = 0
    orphan_keys: int = 0
    placeholder_mismatches: int = 0
    plural_issues: int = 0
    rtl_issues: int = 0
    overflow_risks: int = 0
    is_rtl: bool = False
    status: str = PASS
    score: int = 100
    stamp: str = "PASSPORT STAMPED"
    quip: str = "Papers in order. Move along."

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LocalcheckReport:
    """Full multi-pillar report across locale files, source files, CSS, and repairs."""

    command: str
    locales_dir: str
    source_dir: str
    base_lng: str
    fallback_lng: dict[str, list[str]]
    locales_audited: list[str] = field(default_factory=list)
    scorecards: list[LocaleScorecard] = field(default_factory=list)
    findings: list[LocaleFinding] = field(default_factory=list)
    pseudo_samples: list[dict[str, str]] = field(default_factory=list)
    patches: list[dict[str, Any]] = field(default_factory=list)
    optional_adapters: dict[str, Any] = field(default_factory=dict)
    summary_status: str = PASS
    overall_score: int = 100
    verdict_stamp: str = "PASSPORT STAMPED"
    verdict_quip: str = "All borders cleared."
    timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": PROJECT_NAME,
            "alias": ALIAS,
            "version": VERSION,
            "command": self.command,
            "locales_dir": self.locales_dir,
            "source_dir": self.source_dir,
            "base_lng": self.base_lng,
            "fallback_lng": self.fallback_lng,
            "locales_audited": self.locales_audited,
            "scorecards": [s.to_dict() for s in self.scorecards],
            "findings": [f.to_dict() for f in self.findings],
            "pseudo_samples": self.pseudo_samples,
            "patches": self.patches,
            "optional_adapters": self.optional_adapters,
            "summary_status": self.summary_status,
            "overall_score": self.overall_score,
            "verdict_stamp": self.verdict_stamp,
            "verdict_quip": self.verdict_quip,
            "timestamp": self.timestamp,
        }
