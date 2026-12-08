"""Deterministic pseudolocalization (~40% expansion) and RTL/bidi layout auditor."""

from __future__ import annotations

import re
from pathlib import Path

from .locale_auditor import is_rtl_locale
from .models import FAIL, PASS, WARNING, LocaleFinding

# Accentuation map matching "[!!! Ɓüý Ńöŵ !!!]" style while remaining readable.
ACCENT_MAP: dict[str, str] = {
    "a": "ä",
    "b": "ƀ",
    "c": "ç",
    "d": "đ",
    "e": "ë",
    "f": "ƒ",
    "g": "ğ",
    "h": "ĥ",
    "i": "ï",
    "j": "ĵ",
    "k": "ķ",
    "l": "ĺ",
    "m": "ɱ",
    "n": "ń",
    "o": "ö",
    "p": "þ",
    "q": "ɋ",
    "r": "ŕ",
    "s": "ş",
    "t": "ţ",
    "u": "ü",
    "v": "ṽ",
    "w": "ŵ",
    "x": "ẋ",
    "y": "ý",
    "z": "ž",
    "A": "Ä",
    "B": "Ɓ",
    "C": "Ç",
    "D": "Đ",
    "E": "Ë",
    "F": "Ƒ",
    "G": "Ğ",
    "H": "Ĥ",
    "I": "Ï",
    "J": "Ĵ",
    "K": "Ķ",
    "L": "Ĺ",
    "M": "Ṁ",
    "N": "Ń",
    "O": "Ö",
    "P": "Þ",
    "Q": "Ɋ",
    "R": "Ŕ",
    "S": "Ş",
    "T": "Ţ",
    "U": "Ü",
    "V": "Ṽ",
    "W": "Ŵ",
    "X": "Ẋ",
    "Y": "Ý",
    "Z": "Ž",
}

PROTECTED_TOKEN_RE = re.compile(
    r"(\{\{[^}]+\}\}|\$t\([^)]+\)|<[^>]+>|%(?:\([a-zA-Z0-9_]+\))?[-+#0 ]*\d*(?:\.\d+)?[sdifuxXo]|\{[a-zA-Z0-9_.-]+(?:\s*,[^}]+)?\})"
)

PHYSICAL_CSS_RULES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\bmargin-left\s*:", re.IGNORECASE), "margin-left:", "margin-inline-start:"),
    (re.compile(r"\bmargin-right\s*:", re.IGNORECASE), "margin-right:", "margin-inline-end:"),
    (re.compile(r"\bpadding-left\s*:", re.IGNORECASE), "padding-left:", "padding-inline-start:"),
    (re.compile(r"\bpadding-right\s*:", re.IGNORECASE), "padding-right:", "padding-inline-end:"),
    (re.compile(r"\bborder-left(-width|-style|-color)?\s*:", re.IGNORECASE), "border-left:", "border-inline-start:"),
    (re.compile(r"\bborder-right(-width|-style|-color)?\s*:", re.IGNORECASE), "border-right:", "border-inline-end:"),
    (re.compile(r"\btext-align\s*:\s*left\b", re.IGNORECASE), "text-align: left", "text-align: start"),
    (re.compile(r"\btext-align\s*:\s*right\b", re.IGNORECASE), "text-align: right", "text-align: end"),
    (re.compile(r"\bfloat\s*:\s*left\b", re.IGNORECASE), "float: left", "float: inline-start"),
    (re.compile(r"\bfloat\s*:\s*right\b", re.IGNORECASE), "float: right", "float: inline-end"),
    (re.compile(r"(?<![a-z-])\bleft\s*:", re.IGNORECASE), "left:", "inset-inline-start:"),
    (re.compile(r"(?<![a-z-])\bright\s*:", re.IGNORECASE), "right:", "inset-inline-end:"),
    (re.compile(r"\bborder-top-left-radius\s*:", re.IGNORECASE), "border-top-left-radius:", "border-start-start-radius:"),
    (re.compile(r"\bborder-top-right-radius\s*:", re.IGNORECASE), "border-top-right-radius:", "border-start-end-radius:"),
    (re.compile(r"\bborder-bottom-left-radius\s*:", re.IGNORECASE), "border-bottom-left-radius:", "border-end-start-radius:"),
    (re.compile(r"\bborder-bottom-right-radius\s*:", re.IGNORECASE), "border-bottom-right-radius:", "border-end-end-radius:"),
]

TAILWIND_PHYSICAL_RE = re.compile(r"\b(ml|mr|pl|pr|left|right)-\d+|\btext-(left|right)\b")
ARABIC_HEBREW_CHAR_RE = re.compile(r"[\u0590-\u05FF\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
BIDI_ISOLATE_CHARS = ("\u2068", "\u2069", "\u200e", "\u200f", "<bdi", 'dir="auto"', "dir='auto'")
LATIN_OR_URL_IN_RTL_RE = re.compile(r"(https?://\S+|[\w.+-]+@[\w-]+\.[\w.-]+|\{\{[^}]+\}\}|\{[a-zA-Z0-9_.-]+\}|#[A-Z0-9-]+)")


def pseudolocalize(text: str, *, expansion_ratio: float = 0.40) -> str:
    """Transform `text` into deterministic pseudo-XL while leaving placeholders & tags untouched."""
    if not text:
        return text

    parts = PROTECTED_TOKEN_RE.split(text)
    transformed_parts: list[str] = []
    plain_len = 0

    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            # Protected placeholder or HTML/JSX tag — preserve verbatim
            transformed_parts.append(part)
        else:
            plain_len += len(part)
            transformed_parts.append("".join(ACCENT_MAP.get(ch, ch) for ch in part))

    body = "".join(transformed_parts)
    # Target ~40% expansion over plain text length.
    # "[!!! " + " !!!]" adds 10 chars; if plain_len is long, elongate vowels to keep ~40% stretch.
    target_total = max(len(body) + 10, int(round(len(text) * (1.0 + expansion_ratio))))
    needed_extra = target_total - (len(body) + 10)
    if needed_extra > 0:
        # Stretch vowels inside unprotected segments first
        stretched: list[str] = []
        added = 0
        for idx, part in enumerate(transformed_parts):
            if idx % 2 == 1:
                stretched.append(part)
                continue
            buf: list[str] = []
            for ch in part:
                buf.append(ch)
                if added < needed_extra and ch in "äëïöüÄËÏÖÜ":
                    buf.append(ch.lower())
                    added += 1
            stretched.append("".join(buf))
        body = "".join(stretched)
        remaining = target_total - (len(body) + 10)
        if remaining > 0:
            body = f"{body} {'~' * remaining}"

    return f"[!!! {body} !!!]"


def pseudolocalize_bundle(flat: dict[str, str], *, expansion_ratio: float = 0.40) -> dict[str, str]:
    return {k: pseudolocalize(v, expansion_ratio=expansion_ratio) for k, v in flat.items()}


def _iter_source_files(source_dir: Path) -> list[Path]:
    exts = {".css", ".scss", ".tsx", ".jsx", ".html", ".htm"}
    if not source_dir.exists():
        return []
    files: list[Path] = []
    for p in sorted(source_dir.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in exts:
            continue
        # Do not descend into separate nested fixture/sub-package roots that carry their own locales/
        rel_parts = p.relative_to(source_dir).parts
        if any((source_dir.joinpath(*rel_parts[:i], "locales")).is_dir() for i in range(1, len(rel_parts))):
            continue
        files.append(p)
    return files


def _strip_css_comments(text: str) -> str:
    return re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)


def inspect_rtl(
    source_dir: Path | None,
    locales_audited: list[str],
    locale_bundles: dict[str, tuple[Path, dict[str, str]]] | None = None,
) -> list[LocaleFinding]:
    """Audit CSS/TSX/HTML sources and RTL locale strings for RTL readiness & bidi isolation."""
    findings: list[LocaleFinding] = []
    has_rtl_locale = any(is_rtl_locale(loc) for loc in locales_audited)

    if source_dir and source_dir.exists():
        files = _iter_source_files(source_dir)
        # Check if any file explicitly declares dir="rtl", [dir="rtl"], :dir(rtl), or dir="auto"
        has_rtl_support = False
        for fp in files:
            content = fp.read_text(encoding="utf-8", errors="replace")
            if re.search(r'(\[dir\s*=\s*["\']?rtl["\']?\]|:dir\(rtl\)|dir\s*=\s*["\']rtl["\']|dir\s*=\s*\{)', content, re.IGNORECASE):
                has_rtl_support = True
                break

        if files and not has_rtl_support:
            findings.append(
                LocaleFinding(
                    rule_id="RTL-01",
                    category="rtl",
                    status=FAIL if has_rtl_locale else WARNING,
                    locale="ar" if has_rtl_locale else "global",
                    file_path=str(source_dir),
                    message=(
                        "No explicit RTL direction handling (`dir=\"rtl\"`, `[dir=\"rtl\"]`, or `:dir(rtl)`) "
                        "found in CSS/TSX/HTML source files."
                    ),
                    evidence=f"Scanned {len(files)} source file(s); RTL locales present: {has_rtl_locale}",
                    fix_hint="Add `dir={isRtl ? 'rtl' : 'ltr'}` on the root container and `[dir='rtl']` CSS rules.",
                )
            )

        for fp in files:
            content = fp.read_text(encoding="utf-8", errors="replace")
            suffix = fp.suffix.lower()
            if suffix in (".css", ".scss", ".html", ".htm"):
                lines = _strip_css_comments(content).splitlines()
                for lineno, line in enumerate(lines, start=1):
                    for pat, physical, logical in PHYSICAL_CSS_RULES:
                        if pat.search(line):
                            findings.append(
                                LocaleFinding(
                                    rule_id="RTL-02",
                                    category="rtl",
                                    status=FAIL,
                                    locale="ar" if has_rtl_locale else "global",
                                    file_path=str(fp),
                                    line=lineno,
                                    message=f"Physical CSS directional trap '{physical}' breaks RTL mirroring.",
                                    evidence=line.strip(),
                                    fix_hint=f"Replace '{physical}' with CSS logical property '{logical}'.",
                                    suggested_patch=pat.sub(logical, line.strip()),
                                )
                            )
            if suffix in (".tsx", ".jsx", ".html", ".htm"):
                for lineno, line in enumerate(content.splitlines(), start=1):
                    m = TAILWIND_PHYSICAL_RE.search(line)
                    if m:
                        tok = m.group(0)
                        logical_tw = (
                            tok.replace("ml-", "ms-")
                            .replace("mr-", "me-")
                            .replace("pl-", "ps-")
                            .replace("pr-", "pe-")
                            .replace("text-left", "text-start")
                            .replace("text-right", "text-end")
                            .replace("left-", "start-")
                            .replace("right-", "end-")
                        )
                        findings.append(
                            LocaleFinding(
                                rule_id="RTL-02",
                                category="rtl",
                                status=FAIL,
                                locale="ar" if has_rtl_locale else "global",
                                file_path=str(fp),
                                line=lineno,
                                message=f"Physical directional utility '{tok}' does not flip in RTL.",
                                evidence=line.strip(),
                                fix_hint=f"Use logical utility '{logical_tw}'.",
                                suggested_patch=logical_tw,
                            )
                        )

                    # Unisolated bidi interpolation in TSX/HTML (e.g. order IDs, emails, URLs without <bdi> or dir="auto")
                    if re.search(r"\{\s*(orderId|email|url|trackingCode|phone)\s*\}", line) and not any(
                        iso in line for iso in ("<bdi", 'dir="auto"', "dir='auto'", "dir=\"ltr\"")
                    ):
                        findings.append(
                            LocaleFinding(
                                rule_id="RTL-03",
                                category="rtl",
                                status=WARNING,
                                locale="ar" if has_rtl_locale else "global",
                                file_path=str(fp),
                                line=lineno,
                                message="Interpolated LTR token (ID/email/URL) lacks `<bdi>` or `dir=\"auto\"` bidi isolation.",
                                evidence=line.strip(),
                                fix_hint="Wrap token in `<bdi>{...}</bdi>` or add `dir=\"auto\"`.",
                            )
                        )

    # Check RTL locale JSON/YAML values for unisolated LTR tokens/URLs/placeholders
    if locale_bundles:
        for loc, (loc_path, flat) in locale_bundles.items():
            if not is_rtl_locale(loc):
                continue
            for k, val in flat.items():
                if not ARABIC_HEBREW_CHAR_RE.search(val):
                    continue
                m = LATIN_OR_URL_IN_RTL_RE.search(val)
                if m and not any(ch in val for ch in ("\u2068", "\u2069", "\u200e", "\u200f")):
                    # Only flag URLs, emails, or #IDs (not ordinary numeric {{count}})
                    tok = m.group(1)
                    if "://" in tok or "@" in tok or tok.startswith("#"):
                        findings.append(
                            LocaleFinding(
                                rule_id="RTL-03",
                                category="rtl",
                                status=WARNING,
                                locale=loc,
                                file_path=str(loc_path),
                                key=k,
                                message=f"Unisolated bidirectional token '{tok}' inside RTL string '{k}'.",
                                evidence=val,
                                fix_hint="Wrap embedded LTR tokens with Unicode FSI/PDI (\\u2068...\\u2069) or `<bdi>`.",
                            )
                        )

    return findings
