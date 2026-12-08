"""Hardcoded TSX/JSX/HTML string scanner and container-width overflow estimator."""

from __future__ import annotations

import importlib.util
import re
import shutil
from pathlib import Path
from typing import Any

from .models import FAIL, NOT_RUN, PASS, WARNING, LocaleFinding
from .pseudolocale_and_rtl import pseudolocalize

SKIP_ATTRS = frozenset(
    {
        "classname",
        "class",
        "data-testid",
        "data-test",
        "data-cy",
        "id",
        "name",
        "type",
        "href",
        "src",
        "key",
        "role",
        "dir",
        "lang",
        "htmlfor",
        "for",
        "method",
        "action",
        "rel",
        "target",
        "viewbox",
        "d",
        "fill",
        "stroke",
        "xmlns",
        "charset",
        "content",
        "http-equiv",
    }
)

USER_VISIBLE_ATTR_RE = re.compile(
    r"""\b(placeholder|title|aria-label|alt|label)\s*=\s*(["'])([^"']+)\2"""
)
URL_RE = re.compile(r"^(https?://|mailto:|tel:|/|#)", re.IGNORECASE)
IDENTIFIER_RE = re.compile(r"^[a-zA-Z_$][a-zA-Z0-9_$-]*$")
CAMEL_OR_SNAKE_RE = re.compile(r"^([a-z]+[A-Z][a-zA-Z0-9]*|[a-z0-9]+_[a-z0-9_]+|[A-Z0-9_]+)$")
HUMAN_WORD_RE = re.compile(r"[A-Za-z]{2,}")
T_CALL_RE = re.compile(r"""\bt\(\s*["']([a-zA-Z0-9_.:-]+)["']""")
CSS_BLOCK_RE = re.compile(r"([^{}]+)\{([^{}]+)\}", re.DOTALL)


def detect_browser_adapters() -> dict[str, Any]:
    """Check whether Playwright or Microsoft Edge is locally available for optional DOM overflow probes."""
    has_playwright = importlib.util.find_spec("playwright") is not None
    edge_path = None
    for cand in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ):
        if Path(cand).is_file():
            edge_path = cand
            break
    if edge_path is None:
        edge_path = shutil.which("msedge") or shutil.which("chromium") or shutil.which("google-chrome")
    return {
        "playwright_installed": has_playwright,
        "edge_or_chromium": edge_path,
        "status": PASS if (has_playwright or edge_path) else NOT_RUN,
        "note": (
            f"Browser probe available ({'Playwright' if has_playwright else 'headless Edge'})"
            if (has_playwright or edge_path)
            else "No Playwright/Edge detected (heuristic width estimator active)"
        ),
    }


def _looks_like_human_text(text: str) -> bool:
    s = " ".join(text.split())
    if not s or len(s) < 2:
        return False
    if URL_RE.match(s):
        return False
    if s.startswith("{") and s.endswith("}"):
        return False
    if "{{" in s or "t(" in s or "i18n." in s:
        return False
    # Skip single camelCase/snake_case/UPPER_CASE identifier or CSS utility list
    if " " not in s and (CAMEL_OR_SNAKE_RE.match(s) or "." in s or "/" in s):
        return False
    if not HUMAN_WORD_RE.search(s):
        return False
    # If single token and lowercase identifier-like, skip unless clearly capitalized English word/label
    if " " not in s and IDENTIFIER_RE.match(s) and s.islower():
        return False
    return True


def _suggest_key(text: str, stem: str = "ui") -> str:
    words = re.findall(r"[a-zA-Z0-9]+", text.lower())[:5]
    slug = "_".join(words) if words else "label"
    return f"{stem}.{slug}"


def _iter_source_files(source_dir: Path, exts: set[str]) -> list[Path]:
    files: list[Path] = []
    for p in sorted(source_dir.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in exts:
            continue
        rel_parts = p.relative_to(source_dir).parts
        if any((source_dir.joinpath(*rel_parts[:i], "locales")).is_dir() for i in range(1, len(rel_parts))):
            continue
        files.append(p)
    return files


def scan_hardcoded_strings(source_dir: Path | None) -> list[LocaleFinding]:
    """Scan `.tsx`, `.jsx`, `.html`, `.htm` files for untranslated user-visible English strings."""
    if not source_dir or not source_dir.exists():
        return []

    findings: list[LocaleFinding] = []
    exts = {".tsx", ".jsx", ".html", ".htm"}

    for fp in _iter_source_files(source_dir, exts):
        raw = fp.read_text(encoding="utf-8", errors="replace")
        stem = re.sub(r"[^a-z0-9]+", "_", fp.stem.lower()).strip("_") or "ui"
        in_block_comment = False
        in_script_or_style = False

        for lineno, line in enumerate(raw.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            if "/*" in stripped and "*/" not in stripped:
                in_block_comment = True
                continue
            if in_block_comment:
                if "*/" in stripped:
                    in_block_comment = False
                continue
            if stripped.startswith(("//", "import ", "export type ", "interface ", "type ", "<!DOCTYPE")):
                continue
            if re.search(r"<(script|style)\b", stripped, re.IGNORECASE):
                if not re.search(r"</(script|style)>", stripped, re.IGNORECASE):
                    in_script_or_style = True
                continue
            if in_script_or_style:
                if re.search(r"</(script|style)>", stripped, re.IGNORECASE):
                    in_script_or_style = False
                continue

            # 1. User-visible attributes (placeholder, title, aria-label, alt, label)
            for m in USER_VISIBLE_ATTR_RE.finditer(line):
                attr, _, val = m.group(1), m.group(2), m.group(3)
                if attr.lower() in SKIP_ATTRS:
                    continue
                if _looks_like_human_text(val):
                    key = _suggest_key(val, stem=stem)
                    findings.append(
                        LocaleFinding(
                            rule_id="SRC-01",
                            category="hardcoded",
                            status=FAIL,
                            locale="source",
                            file_path=str(fp),
                            line=lineno,
                            key=key,
                            message=f"Hardcoded {attr} string {val!r} in {fp.name}:{lineno}.",
                            evidence=stripped,
                            fix_hint=f"Replace {attr}=\"{val}\" with {attr}={{t('{key}')}}.",
                            suggested_patch=f"{attr}={{t('{key}')}}",
                            human_review_required=True,
                        )
                    )

            # 2. JSX/HTML text nodes (`>Text<` or `>Text` on tag line)
            # Remove JSX expressions `{...}` when inspecting text nodes so `{t('...')}` doesn't trigger
            clean_line = re.sub(r"\{[^{}]*\}", " ", line)
            for m in re.finditer(r">([^<>]+)<", clean_line):
                candidate = " ".join(m.group(1).split())
                if _looks_like_human_text(candidate):
                    key = _suggest_key(candidate, stem=stem)
                    findings.append(
                        LocaleFinding(
                            rule_id="SRC-01",
                            category="hardcoded",
                            status=FAIL,
                            locale="source",
                            file_path=str(fp),
                            line=lineno,
                            key=key,
                            message=f"Hardcoded visible text {candidate!r} in {fp.name}:{lineno}.",
                            evidence=stripped,
                            fix_hint=f"Wrap in translation call: {{t('{key}')}}.",
                            suggested_patch=f"{{t('{key}')}}",
                            human_review_required=True,
                        )
                    )

    return findings


def _parse_px(val: str) -> float | None:
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*px\s*$", val, re.IGNORECASE)
    if m:
        return float(m.group(1))
    return None


def _parse_css_constraints(source_dir: Path) -> list[dict[str, Any]]:
    """Extract fixed-width / clipping CSS rulesets from `.css`/`.scss`/inline `<style>` blocks."""
    constraints: list[dict[str, Any]] = []
    css_files = _iter_source_files(source_dir, {".css", ".scss"})
    for fp in css_files:
        text = re.sub(r"/\*.*?\*/", "", fp.read_text(encoding="utf-8", errors="replace"), flags=re.DOTALL)
        for m in CSS_BLOCK_RE.finditer(text):
            selector = " ".join(m.group(1).split())
            body = m.group(2)
            props: dict[str, str] = {}
            for decl in body.split(";"):
                if ":" in decl:
                    k, v = decl.split(":", 1)
                    props[k.strip().lower()] = v.strip()
            width_px = _parse_px(props.get("width", "")) or _parse_px(props.get("max-width", ""))
            overflow_hidden = "hidden" in props.get("overflow", "").lower() or "hidden" in props.get("overflow-x", "").lower()
            nowrap = "nowrap" in props.get("white-space", "").lower()
            ellipsis = "ellipsis" in props.get("text-overflow", "").lower()
            if width_px is not None and (overflow_hidden or nowrap or ellipsis):
                font_px = _parse_px(props.get("font-size", "")) or 14.0
                pad_l = _parse_px(props.get("padding-left", "")) or _parse_px(props.get("padding-inline-start", "")) or 8.0
                pad_r = _parse_px(props.get("padding-right", "")) or _parse_px(props.get("padding-inline-end", "")) or 8.0
                constraints.append(
                    {
                        "selector": selector,
                        "class_name": selector.lstrip(".").split()[0].split(":")[0],
                        "file_path": str(fp),
                        "width_px": width_px,
                        "font_px": font_px,
                        "h_padding": pad_l + pad_r,
                        "overflow_hidden": overflow_hidden,
                        "nowrap": nowrap,
                        "ellipsis": ellipsis,
                    }
                )
    return constraints


def _estimate_text_px(text: str, font_px: float) -> float:
    # Average proportional UI glyph width (~0.56 * font_size for Latin/Arabic mixed UI text)
    return len(text) * (font_px * 0.56)


def estimate_text_overflow(
    source_dir: Path | None,
    locale_bundles: dict[str, tuple[Path, dict[str, str]]],
    base_lng: str = "en",
) -> list[LocaleFinding]:
    """Estimate character-width vs fixed-container-width clipping for translations and pseudo-XL."""
    if not source_dir or not source_dir.exists():
        return []

    constraints = _parse_css_constraints(source_dir)
    if not constraints:
        return []

    # Map class names found in TSX/HTML to t('key') or literal text used inside that element
    class_to_keys: dict[str, list[str]] = {}
    class_to_literals: dict[str, list[str]] = {}
    for fp in _iter_source_files(source_dir, {".tsx", ".jsx", ".html", ".htm"}):
        content = fp.read_text(encoding="utf-8", errors="replace")
        for c in constraints:
            cls = c["class_name"]
            if not cls:
                continue
            # Find tags referencing className="...cls..." or class="...cls..."
            tag_pat = re.compile(
                rf"""<([a-zA-Z0-9]+)\b[^>]*class(?:Name)?\s*=\s*["'][^"']*\b{re.escape(cls)}\b[^"']*["'][^>]*>(.*?)</\1>""",
                re.DOTALL,
            )
            for tm in tag_pat.finditer(content):
                inner = tm.group(2)
                for km in T_CALL_RE.finditer(inner):
                    class_to_keys.setdefault(cls, []).append(km.group(1))
                plain = " ".join(re.sub(r"<[^>]+>|\{[^}]+\}", " ", inner).split())
                if plain:
                    class_to_literals.setdefault(cls, []).append(plain)

    findings: list[LocaleFinding] = []
    base_flat = locale_bundles.get(base_lng, (Path(), {}))[1]

    for c in constraints:
        cls = c["class_name"]
        avail_px = max(20.0, c["width_px"] - c["h_padding"])
        matched_keys = class_to_keys.get(cls, [])

        # If no explicit key bound to class, test short CTA-like base strings if selector mentions button/cta/label
        if not matched_keys and any(tok in cls.lower() for tok in ("cta", "btn", "button", "badge", "chip")):
            matched_keys = [k for k in base_flat if any(w in k.lower() for w in ("cta", "submit", "buy", "pay", "button"))]

        for key in matched_keys:
            # Check each real locale
            for loc, (loc_path, flat) in locale_bundles.items():
                val = flat.get(key)
                if not val:
                    continue
                est_px = _estimate_text_px(val, c["font_px"])
                if est_px > avail_px:
                    findings.append(
                        LocaleFinding(
                            rule_id="OVF-01",
                            category="overflow",
                            status=FAIL,
                            locale=loc,
                            file_path=c["file_path"],
                            key=key,
                            message=(
                                f"Container '{c['selector']}' ({c['width_px']:.0f}px, overflow/nowrap) clips "
                                f"'{loc}' key '{key}' (est. {est_px:.0f}px > {avail_px:.0f}px inner width)."
                            ),
                            evidence=f"Value: {val!r} ({len(val)} chars)",
                            fix_hint="Replace fixed `width` with `min-width` + `width: fit-content` or allow wrapping (`white-space: normal`).",
                            suggested_patch=f"min-width: {c['width_px']:.0f}px; width: auto; white-space: normal;",
                        )
                    )

            # Check pseudo-XL (~40% stretch)
            base_val = base_flat.get(key)
            if base_val:
                pseudo_val = pseudolocalize(base_val)
                pseudo_px = _estimate_text_px(pseudo_val, c["font_px"])
                if pseudo_px > avail_px:
                    findings.append(
                        LocaleFinding(
                            rule_id="OVF-02",
                            category="overflow",
                            status=WARNING,
                            locale="pseudo-XL",
                            file_path=c["file_path"],
                            key=key,
                            message=(
                                f"Pseudolocalized '{key}' overflows '{c['selector']}' "
                                f"(est. {pseudo_px:.0f}px > {avail_px:.0f}px inner width)."
                            ),
                            evidence=f"pseudo-XL: {pseudo_val!r}",
                            fix_hint="Use flexible inline sizing (`min-width`, `padding-inline`, `overflow-wrap: anywhere`).",
                        )
                    )

        for lit in class_to_literals.get(cls, []):
            pseudo_lit = pseudolocalize(lit)
            est_px = _estimate_text_px(pseudo_lit, c["font_px"])
            if est_px > avail_px:
                findings.append(
                    LocaleFinding(
                        rule_id="OVF-02",
                        category="overflow",
                        status=WARNING,
                        locale="pseudo-XL",
                        file_path=c["file_path"],
                        message=(
                            f"Container '{c['selector']}' ({c['width_px']:.0f}px) clips stretched text "
                            f"(est. {est_px:.0f}px > {avail_px:.0f}px)."
                        ),
                        evidence=f"pseudo-XL: {pseudo_lit!r}",
                        fix_hint="Avoid fixed `width` with `overflow: hidden` on text containers.",
                    )
                )

    return findings


def probe_html_overflow(html_path: Path | None) -> list[LocaleFinding]:
    """Run an optional headless Playwright `scrollWidth > clientWidth` probe if installed."""
    if not html_path or not html_path.is_file():
        return []
    if importlib.util.find_spec("playwright") is None:
        return [
            LocaleFinding(
                rule_id="OVF-DOM",
                category="overflow",
                status=NOT_RUN,
                locale="global",
                file_path=str(html_path),
                message="Headless Playwright DOM overflow probe skipped (Playwright not installed).",
                fix_hint="Install `playwright` optionally to run live `scrollWidth > clientWidth` checks.",
            )
        ]

    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except Exception:
        return []

    findings: list[LocaleFinding] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.goto(html_path.resolve().as_uri())
            clipped = page.evaluate(
                """() => Array.from(document.querySelectorAll('*'))
                    .filter(el => el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 1)
                    .map(el => ({
                        tag: el.tagName.toLowerCase(),
                        cls: el.className || '',
                        text: (el.innerText || '').trim().slice(0, 60),
                        scrollWidth: el.scrollWidth,
                        clientWidth: el.clientWidth
                    }))"""
            )
            for item in clipped:
                findings.append(
                    LocaleFinding(
                        rule_id="OVF-DOM",
                        category="overflow",
                        status=FAIL,
                        locale="global",
                        file_path=str(html_path),
                        message=(
                            f"DOM overflow detected on <{item['tag']} class='{item['cls']}'>: "
                            f"scrollWidth ({item['scrollWidth']}px) > clientWidth ({item['clientWidth']}px)."
                        ),
                        evidence=item["text"],
                        fix_hint="Allow container to grow or wrap text cleanly.",
                    )
                )
        finally:
            browser.close()
    return findings
