"""Safe repair patch generator and Terminal/JSON/Markdown/HTML Locale Passport reporters."""

from __future__ import annotations

import difflib
import html
import json
import re
from pathlib import Path
from typing import Any

from .locale_auditor import is_rtl_locale
from .models import (
    FAIL,
    NOT_RUN,
    PASS,
    PROJECT_NAME,
    VERSION,
    WARNING,
    LocalcheckReport,
    LocaleFinding,
    LocaleScorecard,
)
from .pseudolocale_and_rtl import PHYSICAL_CSS_RULES, pseudolocalize


def generate_repairs(
    findings: list[LocaleFinding],
    locale_bundles: dict[str, tuple[Path, dict[str, str]]],
    source_dir: Path | None,
    base_lng: str = "en",
) -> list[dict[str, Any]]:
    """Build safe key-wiring, placeholder-sync, and CSS logical-property repair patches."""
    patches: list[dict[str, Any]] = []
    base_flat = locale_bundles.get(base_lng, (Path(), {}))[1]

    # 1. Locale JSON key-wiring & plural stubs (marked HUMAN_REVIEW_REQUIRED)
    by_locale: dict[str, dict[str, str]] = {}
    for f in findings:
        if f.rule_id in ("LOC-01", "PLR-01") and f.key:
            loc = f.locale
            if f.rule_id == "LOC-01":
                base_val = base_flat.get(f.key, "")
                by_locale.setdefault(loc, {})[f.key] = f"[HUMAN_REVIEW_REQUIRED: translate from {base_lng}] {base_val}"
            elif f.rule_id == "PLR-01":
                ref_val = base_flat.get(f"{f.key}_other") or base_flat.get(f"{f.key}_one") or "{{count}}"
                m = re.search(r"missing ([^()]+)", f.message)
                if m:
                    for suf in [s.strip() for s in m.group(1).split(",")]:
                        clean_suf = suf.lstrip("_")
                        by_locale.setdefault(loc, {})[f"{f.key}_{clean_suf}"] = (
                            f"[HUMAN_REVIEW_REQUIRED: CLDR {loc} '{clean_suf}' form] {ref_val}"
                        )

    for loc, stub_keys in sorted(by_locale.items()):
        loc_path = str(locale_bundles[loc][0]) if loc in locale_bundles else f"{loc}.json"
        patches.append(
            {
                "kind": "locale_stub",
                "locale": loc,
                "file_path": loc_path,
                "human_review_required": True,
                "summary": f"Add {len(stub_keys)} missing key/plural stub(s) to {Path(loc_path).name} (HUMAN_REVIEW_REQUIRED)",
                "content": json.dumps(stub_keys, ensure_ascii=False, indent=2),
            }
        )

    # 2. Placeholder sync guidance
    for f in findings:
        if f.rule_id == "LOC-03":
            patches.append(
                {
                    "kind": "placeholder_sync",
                    "locale": f.locale,
                    "file_path": f.file_path,
                    "human_review_required": True,
                    "summary": f"Sync placeholder tokens for '{f.key}' in {f.locale} (HUMAN_REVIEW_REQUIRED)",
                    "content": f"{f.evidence}\nFix: {f.fix_hint}",
                }
            )

    # 3. Safe deterministic CSS logical-property unified diffs
    if source_dir and source_dir.exists():
        from .pseudolocale_and_rtl import _iter_source_files

        has_rtl_gap = any(f.rule_id == "RTL-01" for f in findings)
        has_overflow = any(f.rule_id in ("OVF-01", "OVF-02") for f in findings)
        for fp in [p for p in _iter_source_files(source_dir) if p.suffix.lower() in (".css", ".scss")]:
            original = fp.read_text(encoding="utf-8", errors="replace")
            updated_lines: list[str] = []
            changed = False
            has_clip_overflow = bool(re.search(r"\boverflow(?:-x)?\s*:\s*hidden\b", original, re.IGNORECASE))
            for line in original.splitlines():
                new_line = line
                for pat, _, logical in PHYSICAL_CSS_RULES:
                    if pat.search(new_line):
                        new_line = pat.sub(logical, new_line)
                        changed = True
                # Soften fixed width + overflow hidden if flagged in OVF-01
                if has_overflow and has_clip_overflow and re.search(r"(?<![a-z-])width\s*:\s*\d+px\s*;", new_line, re.IGNORECASE):
                    new_line = re.sub(
                        r"(?<![a-z-])width\s*:\s*(\d+px)\s*;",
                        r"min-width: \1; width: fit-content;",
                        new_line,
                        flags=re.IGNORECASE,
                    )
                    changed = True
                if has_overflow and re.search(r"\bwhite-space\s*:\s*nowrap\s*;", new_line, re.IGNORECASE):
                    new_line = re.sub(
                        r"\bwhite-space\s*:\s*nowrap\s*;",
                        "white-space: normal; overflow-wrap: anywhere;",
                        new_line,
                        flags=re.IGNORECASE,
                    )
                    changed = True
                updated_lines.append(new_line)

            if has_rtl_gap and "[dir=" not in original:
                updated_lines.extend(
                    [
                        "",
                        '[dir="rtl"] {',
                        "  direction: rtl;",
                        "  text-align: start;",
                        "}",
                    ]
                )
                changed = True

            if changed:
                updated = "\n".join(updated_lines) + ("\n" if original.endswith("\n") else "")
                diff = "".join(
                    difflib.unified_diff(
                        original.splitlines(keepends=True),
                        updated.splitlines(keepends=True),
                        fromfile=f"a/{fp.name}",
                        tofile=f"b/{fp.name}",
                    )
                )
                patches.append(
                    {
                        "kind": "css_logical_diff",
                        "locale": "global",
                        "file_path": str(fp),
                        "human_review_required": False,
                        "summary": f"Convert physical CSS properties to logical properties in {fp.name}",
                        "content": diff,
                        "patched_text": updated,
                    }
                )

    # 4. Hardcoded TSX/HTML key-wiring patches
    hardcoded_items = [f for f in findings if f.rule_id == "SRC-01"]
    if hardcoded_items:
        new_base_keys = {f.key: f.evidence for f in hardcoded_items if f.key}
        patches.append(
            {
                "kind": "hardcoded_extract",
                "locale": base_lng,
                "file_path": hardcoded_items[0].file_path,
                "human_review_required": True,
                "summary": f"Extract {len(hardcoded_items)} hardcoded string(s) into {base_lng} keys and t(...) calls (HUMAN_REVIEW_REQUIRED)",
                "content": "\n".join(
                    f"{Path(f.file_path).name}:{f.line} -> {f.suggested_patch}  ({f.message})"
                    for f in hardcoded_items
                ),
                "proposed_keys": new_base_keys,
            }
        )

    return patches


def build_pseudo_samples(
    locale_bundles: dict[str, tuple[Path, dict[str, str]]],
    base_lng: str = "en",
    limit: int = 8,
) -> list[dict[str, str]]:
    """Build side-by-side `en`, `pseudo-XL`, `de`, and `ar` comparison rows."""
    base_flat = locale_bundles.get(base_lng, (Path(), {}))[1]
    de_flat = locale_bundles.get("de", (Path(), {}))[1]
    ar_flat = locale_bundles.get("ar", (Path(), {}))[1]

    samples: list[dict[str, str]] = []
    for k, base_val in list(base_flat.items())[:limit]:
        pseudo_val = pseudolocalize(base_val)
        expansion_pct = round(((len(pseudo_val) - len(base_val)) / max(1, len(base_val))) * 100)
        samples.append(
            {
                "key": k,
                "en": base_val,
                "pseudo_xl": pseudo_val,
                "expansion_pct": f"+{expansion_pct}%",
                "de": de_flat.get(k, "—"),
                "ar": ar_flat.get(k, "—"),
            }
        )
    return samples


def finalize_report(
    *,
    command: str,
    locales_dir: str,
    source_dir: str,
    base_lng: str,
    fallback_map: dict[str, list[str]],
    scorecards: list[LocaleScorecard],
    findings: list[LocaleFinding],
    locale_bundles: dict[str, tuple[Path, dict[str, str]]],
    patches: list[dict[str, Any]],
    optional_adapters: dict[str, Any],
    timestamp: str,
) -> LocalcheckReport:
    """Fold RTL, overflow, and hardcoded findings into scorecards and overall verdict."""
    # Update per-locale RTL & overflow counts
    global_rtl_issues = sum(1 for f in findings if f.category == "rtl" and f.locale == "global" and f.status == FAIL)
    for sc in scorecards:
        loc_rtl = sum(
            1
            for f in findings
            if f.category == "rtl" and f.status in (FAIL, WARNING) and (f.locale == sc.locale or (sc.is_rtl and f.locale == "global"))
        )
        loc_ovf = sum(
            1
            for f in findings
            if f.category == "overflow" and f.status in (FAIL, WARNING) and f.locale == sc.locale
        )
        sc.rtl_issues = loc_rtl
        sc.overflow_risks = loc_ovf
        if loc_rtl or loc_ovf:
            penalty = loc_rtl * 12 + loc_ovf * 15
            sc.score = max(0, sc.score - penalty)
            if any(
                f.status == FAIL and ((f.category == "rtl" and (f.locale == sc.locale or (sc.is_rtl and f.locale == "global"))) or (f.category == "overflow" and f.locale == sc.locale))
                for f in findings
            ):
                sc.status = FAIL
            elif sc.status == PASS:
                sc.status = WARNING

        if sc.status == PASS:
            sc.stamp = "PASSPORT STAMPED"
            sc.quip = "Papers in order. Next traveler, please."
        elif sc.status == WARNING:
            sc.stamp = "STAMPED WITH NOTE"
            sc.quip = "Minor scuff marks on the visa, but border stays open."
        else:
            sc.stamp = "DETAINED AT BORDER"
            sc.quip = (
                "Broken placeholders or missing CLDR papers."
                if (sc.missing_keys or sc.placeholder_mismatches or sc.plural_issues)
                else "CSS physical traps or text clipping tripped the layout alarm."
            )

    # Overall status & score
    fail_count = sum(1 for f in findings if f.status == FAIL)
    warn_count = sum(1 for f in findings if f.status == WARNING)
    if fail_count > 0:
        summary_status = FAIL
        verdict_stamp = "BORDER LOCKDOWN"
        verdict_quip = (
            f"{fail_count} border violation(s) and {warn_count} warning(s). "
            "Do not ship this app to Berlin, Cairo, or Warsaw until the stamps turn green."
        )
    elif warn_count > 0:
        summary_status = WARNING
        verdict_stamp = "PROVISIONAL ENTRY"
        verdict_quip = f"No hard failures, but {warn_count} warning(s) need attention before release."
    else:
        summary_status = PASS
        verdict_stamp = "ALL PASSPORTS STAMPED"
        verdict_quip = "Every locale cleared customs cleanly. Zero broken tokens, zero RTL traps."

    if scorecards:
        avg_score = round(sum(s.score for s in scorecards) / len(scorecards))
    else:
        avg_score = 100
    # Source-level hardcoded strings or global RTL traps also weigh on overall score
    source_fails = sum(1 for f in findings if f.category in ("hardcoded", "rtl") and f.locale in ("source", "global") and f.status == FAIL)
    overall_score = max(0, min(100, avg_score - min(30, source_fails * 6 + global_rtl_issues * 0)))

    return LocalcheckReport(
        command=command,
        locales_dir=locales_dir,
        source_dir=source_dir,
        base_lng=base_lng,
        fallback_lng=fallback_map,
        locales_audited=[s.locale for s in scorecards],
        scorecards=scorecards,
        findings=findings,
        pseudo_samples=build_pseudo_samples(locale_bundles, base_lng=base_lng),
        patches=patches,
        optional_adapters=optional_adapters,
        summary_status=summary_status,
        overall_score=overall_score,
        verdict_stamp=verdict_stamp,
        verdict_quip=verdict_quip,
        timestamp=timestamp,
    )


def render_terminal(report: LocalcheckReport, *, verbose: bool = False, quiet: bool = False) -> str:
    """Render an exasperated polyglot border inspector terminal report (never uses country flags)."""
    if quiet:
        return (
            f"[{report.summary_status}] {PROJECT_NAME} ({report.overall_score}/100) — "
            f"{report.verdict_stamp} | locales={','.join(report.locales_audited)} | "
            f"findings={len(report.findings)}\n"
        )

    lines = [
        f"=== {PROJECT_NAME} (`localcheck` v{VERSION}) — Border Inspection Desk ===",
        f"Verdict     : [{report.summary_status}] {report.verdict_stamp} ({report.overall_score}/100)",
        f"Inspector   : {report.verdict_quip}",
        f"Base Locale : {report.base_lng} | Fallback Chain: {json.dumps(report.fallback_lng)}",
        "",
        "Locale Passport Matrix:",
        "  Locale   Status    Score  Trans  Fallback  Miss  Orph  Plac  Plur  RTL  Ovf  Stamp",
        "  -------  --------  -----  -----  --------  ----  ----  ----  ----  ---  ---  --------------------",
    ]
    for s in report.scorecards:
        lines.append(
            f"  {s.locale:<7}  {s.status:<8}  {s.score:>3}/100  {s.translated_keys:>4}  "
            f"{s.fallback_resolved_keys:>8}  {s.missing_keys:>4}  {s.orphan_keys:>4}  "
            f"{s.placeholder_mismatches:>4}  {s.plural_issues:>4}  {s.rtl_issues:>3}  "
            f"{s.overflow_risks:>3}  {s.stamp}"
        )

    if report.findings:
        lines.append("")
        lines.append(f"Inspection Findings ({len(report.findings)}):")
        shown = report.findings if verbose else report.findings[:12]
        for f in shown:
            loc_tag = f"[{f.locale}]"
            where = f" ({Path(f.file_path).name}:{f.line})" if f.file_path and f.line else (f" ({Path(f.file_path).name})" if f.file_path else "")
            lines.append(f"  [{f.status:<7}] {f.rule_id} {loc_tag}{where}: {f.message}")
            if verbose:
                if f.evidence:
                    lines.append(f"            Evidence : {f.evidence}")
                if f.fix_hint:
                    lines.append(f"            Fix Hint : {f.fix_hint}")
        if not verbose and len(report.findings) > len(shown):
            lines.append(f"  ... {len(report.findings) - len(shown)} more finding(s). Re-run with --verbose.")

    if verbose and report.pseudo_samples:
        lines.append("")
        lines.append("Pseudolocalization Stretch Preview (~40% expansion, placeholders preserved):")
        for row in report.pseudo_samples[:5]:
            lines.append(f"  {row['key']}:")
            lines.append(f"    en        : {row['en']}")
            lines.append(f"    pseudo-XL : {row['pseudo_xl']} ({row['expansion_pct']})")

    if verbose and report.patches:
        lines.append("")
        lines.append(f"Safe Repair Patches ({len(report.patches)}):")
        for p in report.patches:
            review_tag = " [HUMAN_REVIEW_REQUIRED]" if p.get("human_review_required") else " [SAFE_AUTO_DIFF]"
            lines.append(f"  * {p['summary']}{review_tag}")

    return "\n".join(lines) + "\n"


def render_json(report: LocalcheckReport) -> str:
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n"


def render_markdown(report: LocalcheckReport) -> str:
    lines = [
        f"# {PROJECT_NAME} (`localcheck` v{VERSION})",
        "",
        f"**Verdict:** `{report.summary_status}` | **Stamp:** {report.verdict_stamp} | **Score:** {report.overall_score}/100",
        "",
        f"> {report.verdict_quip}",
        "",
        "## Locale Passport Matrix",
        "",
        "| Locale | Status | Score | Translated | Fallback | Missing | Orphan | Placeholders | Plurals | RTL | Overflow | Stamp |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for s in report.scorecards:
        lines.append(
            f"| `{s.locale}` | `{s.status}` | {s.score}/100 | {s.translated_keys} | {s.fallback_resolved_keys} | "
            f"{s.missing_keys} | {s.orphan_keys} | {s.placeholder_mismatches} | {s.plural_issues} | "
            f"{s.rtl_issues} | {s.overflow_risks} | {s.stamp} |"
        )

    lines.extend(["", f"## Findings ({len(report.findings)})", ""])
    if not report.findings:
        lines.append("Zero findings. All locale passports cleared customs.")
    else:
        for f in report.findings:
            hr = " *(HUMAN_REVIEW_REQUIRED)*" if f.human_review_required else ""
            lines.append(f"- **`[{f.status}]` `{f.rule_id}` (`{f.locale}`)**{hr}: {f.message}")
            if f.fix_hint:
                lines.append(f"  - Fix: {f.fix_hint}")

    if report.patches:
        lines.extend(["", "## Safe Repair Patches", ""])
        for p in report.patches:
            lines.append(f"### {p['summary']}")
            lines.append("```diff" if p["kind"] == "css_logical_diff" else "```json")
            lines.append(p["content"].rstrip())
            lines.append("```")

    return "\n".join(lines) + "\n"


def render_html_passport_matrix(report: LocalcheckReport) -> str:
    """Render a self-contained offline dark-mode HTML Locale Passport Matrix with en / pseudo-XL / ar-RTL cards."""
    esc = html.escape

    status_badge_cls = {
        PASS: "badge-pass",
        FAIL: "badge-fail",
        WARNING: "badge-warn",
        NOT_RUN: "badge-muted",
    }

    rows_html = []
    for s in report.scorecards:
        cls = status_badge_cls.get(s.status, "badge-muted")
        rtl_tag = '<span class="pill pill-rtl">RTL</span>' if s.is_rtl else '<span class="pill">LTR</span>'
        rows_html.append(
            f"""<tr>
              <td><strong>{esc(s.locale)}</strong> {rtl_tag}</td>
              <td><span class="badge {cls}">{esc(s.status)}</span></td>
              <td><strong>{s.score}</strong>/100</td>
              <td>{s.translated_keys}</td>
              <td>{s.fallback_resolved_keys}</td>
              <td class="{'num-bad' if s.missing_keys else ''}">{s.missing_keys}</td>
              <td>{s.orphan_keys}</td>
              <td class="{'num-bad' if s.placeholder_mismatches else ''}">{s.placeholder_mismatches}</td>
              <td class="{'num-bad' if s.plural_issues else ''}">{s.plural_issues}</td>
              <td class="{'num-bad' if s.rtl_issues else ''}">{s.rtl_issues}</td>
              <td class="{'num-bad' if s.overflow_risks else ''}">{s.overflow_risks}</td>
              <td><span class="stamp">{esc(s.stamp)}</span></td>
            </tr>"""
        )

    # Side-by-side en / pseudo-XL / ar-RTL visual UI cards
    sample_cta_en = "Buy Now"
    sample_greet_en = "Welcome back, {{name}}! Total: {{total}}"
    sample_cta_de = "Zahlungspflichtig bestellen"
    sample_cta_ar = "اشترِ الآن"
    sample_greet_ar = "مرحباً {{name}}! المجموع: {{total}}"
    for row in report.pseudo_samples:
        kl = row["key"].lower()
        if any(w in kl for w in ("cta", "buy", "submit", "pay")):
            sample_cta_en = row["en"]
            if row["de"] != "—":
                sample_cta_de = row["de"]
            if row["ar"] != "—":
                sample_cta_ar = row["ar"]
        elif any(w in kl for w in ("welcome", "greet", "summary", "hello")):
            sample_greet_en = row["en"]
            if row["ar"] != "—":
                sample_greet_ar = row["ar"]
    sample_cta_pseudo = pseudolocalize(sample_cta_en)
    sample_greet_pseudo = pseudolocalize(sample_greet_en)

    findings_html = []
    for f in report.findings:
        cls = status_badge_cls.get(f.status, "badge-muted")
        hr_badge = '<span class="pill pill-review">HUMAN_REVIEW_REQUIRED</span>' if f.human_review_required else ""
        findings_html.append(
            f"""<div class="finding-card" data-status="{esc(f.status)}">
              <div class="finding-head">
                <span class="badge {cls}">{esc(f.status)}</span>
                <code>{esc(f.rule_id)}</code>
                <span class="pill">{esc(f.locale)}</span>
                {hr_badge}
                <span class="finding-msg">{esc(f.message)}</span>
              </div>
              {f'<pre class="evidence">{esc(f.evidence)}</pre>' if f.evidence else ''}
              {f'<div class="hint">Fix: {esc(f.fix_hint)}</div>' if f.fix_hint else ''}
            </div>"""
        )

    patches_html = []
    for p in report.patches:
        hr_badge = '<span class="pill pill-review">HUMAN_REVIEW_REQUIRED</span>' if p.get("human_review_required") else '<span class="pill pill-safe">SAFE_AUTO_DIFF</span>'
        patches_html.append(
            f"""<div class="patch-card">
              <div class="patch-head"><strong>{esc(p['summary'])}</strong> {hr_badge}</div>
              <pre class="patch-code">{esc(p['content'])}</pre>
            </div>"""
        )

    overall_cls = status_badge_cls.get(report.summary_status, "badge-muted")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Lost in Translation — Locale Passport Matrix</title>
<style>
  :root {{
    --bg: #0b1020;
    --panel: #131b31;
    --panel-2: #192440;
    --border: #2a395e;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --cobalt: #5576cc;
    --peach: #f5a58c;
    --teal: #64c2b3;
    --pass: #22c55e;
    --fail: #ef4444;
    --warn: #f59e0b;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 28px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: radial-gradient(circle at top right, #162244, var(--bg) 55%);
    color: var(--text);
    line-height: 1.5;
  }}
  .wrap {{ max-width: 1220px; margin: 0 auto; }}
  .hero {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 20px;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 22px 26px;
    margin-bottom: 22px;
  }}
  .hero h1 {{ margin: 0 0 6px; font-size: 24px; color: #f8fafc; }}
  .hero p {{ margin: 0; color: var(--muted); font-size: 14px; }}
  .score-box {{ text-align: right; min-width: 220px; }}
  .score-num {{ font-size: 34px; font-weight: 800; color: var(--teal); }}
  .badge {{
    display: inline-block; padding: 3px 10px; border-radius: 999px;
    font-size: 11px; font-weight: 700; letter-spacing: 0.04em;
  }}
  .badge-pass {{ background: rgba(34,197,94,.16); color: #86efac; border: 1px solid rgba(34,197,94,.4); }}
  .badge-fail {{ background: rgba(239,68,68,.16); color: #fca5a5; border: 1px solid rgba(239,68,68,.45); }}
  .badge-warn {{ background: rgba(245,158,11,.16); color: #fde68a; border: 1px solid rgba(245,158,11,.45); }}
  .badge-muted {{ background: rgba(148,163,184,.16); color: #cbd5e1; border: 1px solid rgba(148,163,184,.35); }}
  .pill {{
    display: inline-block; padding: 2px 8px; border-radius: 6px; font-size: 11px;
    background: #1e293b; color: #cbd5e1; border: 1px solid #334155;
  }}
  .pill-rtl {{ background: rgba(100,194,179,.16); color: var(--teal); border-color: rgba(100,194,179,.4); }}
  .pill-review {{ background: rgba(245,165,140,.16); color: var(--peach); border-color: rgba(245,165,140,.45); }}
  .pill-safe {{ background: rgba(34,197,94,.14); color: #86efac; border-color: rgba(34,197,94,.4); }}
  .stamp {{
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 11px; padding: 3px 8px; border: 1px dashed var(--peach);
    border-radius: 6px; color: var(--peach);
  }}
  section {{
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 20px 24px;
    margin-bottom: 20px;
  }}
  h2 {{ margin: 0 0 14px; font-size: 18px; color: #f1f5f9; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ padding: 10px 10px; border-bottom: 1px solid var(--border); text-align: left; }}
  th {{ color: var(--muted); font-weight: 600; font-size: 12px; text-transform: uppercase; }}
  .num-bad {{ color: #fca5a5; font-weight: 700; }}
  .cards-grid {{
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 16px;
  }}
  .preview-card {{
    background: var(--panel-2);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px;
  }}
  .preview-card h3 {{ margin: 0 0 10px; font-size: 14px; color: var(--teal); }}
  .mock-ui {{
    background: #0f172a; border: 1px solid #334155; border-radius: 10px; padding: 14px;
  }}
  .mock-title {{ font-size: 13px; color: #cbd5e1; margin-bottom: 10px; }}
  .mock-btn {{
    display: inline-block; width: 110px; overflow: hidden; white-space: nowrap;
    background: var(--cobalt); color: #fff; padding: 7px 10px; border-radius: 7px;
    font-size: 13px; font-weight: 600; border: 1px solid #809ce0;
  }}
  .mock-btn-rtl {{ background: #1e3a5f; border-color: var(--teal); }}
  .clip-note {{ margin-top: 8px; font-size: 11px; color: var(--peach); }}
  .finding-card, .patch-card {{
    background: var(--panel-2); border: 1px solid var(--border);
    border-radius: 10px; padding: 12px 14px; margin-bottom: 10px;
  }}
  .finding-head, .patch-head {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }}
  .finding-msg {{ font-size: 13px; }}
  pre.evidence, pre.patch-code {{
    margin: 8px 0 0; padding: 10px; background: #090e1a; border-radius: 8px;
    font-size: 12px; overflow-x: auto; color: #cbd5e1;
  }}
  .hint {{ margin-top: 6px; font-size: 12px; color: var(--teal); }}
  .filter-bar {{ display: flex; gap: 8px; margin-bottom: 12px; }}
  .filter-btn {{
    cursor: pointer; border: 1px solid var(--border); background: var(--panel-2);
    color: var(--text); border-radius: 8px; padding: 5px 12px; font-size: 12px;
  }}
  .filter-btn.active {{ border-color: var(--teal); color: var(--teal); }}
</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <div>
      <h1>Lost in Translation — Locale Passport Matrix</h1>
      <p>{esc(report.verdict_quip)}</p>
      <p style="margin-top:6px;">Base: <code>{esc(report.base_lng)}</code> &middot; Fallback: <code>{esc(json.dumps(report.fallback_lng))}</code> &middot; Audited: {esc(', '.join(report.locales_audited))}</p>
    </div>
    <div class="score-box">
      <div class="score-num">{report.overall_score}/100</div>
      <div><span class="badge {overall_cls}">{esc(report.summary_status)}</span> <span class="stamp">{esc(report.verdict_stamp)}</span></div>
    </div>
  </div>

  <section>
    <h2>1. Passport Stamping Matrix</h2>
    <table>
      <thead>
        <tr>
          <th>Locale</th><th>Status</th><th>Score</th><th>Trans</th><th>Fallback</th>
          <th>Missing</th><th>Orphan</th><th>Placeholders</th><th>Plurals</th><th>RTL</th><th>Overflow</th><th>Stamp</th>
        </tr>
      </thead>
      <tbody>
        {''.join(rows_html)}
      </tbody>
    </table>
  </section>

  <section>
    <h2>2. Side-by-Side Visual Cards (<code>en</code> / <code>pseudo-XL</code> / <code>ar-RTL</code>)</h2>
    <div class="cards-grid">
      <div class="preview-card" dir="ltr">
        <h3>en (Base LTR)</h3>
        <div class="mock-ui">
          <div class="mock-title">{esc(sample_greet_en)}</div>
          <span class="mock-btn">{esc(sample_cta_en)}</span>
          <div class="clip-note">Baseline width fit: OK</div>
        </div>
      </div>
      <div class="preview-card" dir="ltr">
        <h3>pseudo-XL (~40% Stretch Stress Test)</h3>
        <div class="mock-ui">
          <div class="mock-title">{esc(sample_greet_pseudo)}</div>
          <span class="mock-btn" title="{esc(sample_cta_pseudo)}">{esc(sample_cta_pseudo)}</span>
          <div class="clip-note">Fixed 110px button clips stretched CTA text ({esc(sample_cta_de)})</div>
        </div>
      </div>
      <div class="preview-card" dir="rtl">
        <h3>ar-RTL (Right-to-Left Mirror Check)</h3>
        <div class="mock-ui">
          <div class="mock-title">{esc(sample_greet_ar)}</div>
          <span class="mock-btn mock-btn-rtl">{esc(sample_cta_ar)}</span>
          <div class="clip-note" style="color:var(--teal);">Logical CSS (margin-inline-start, text-align: start) required</div>
        </div>
      </div>
    </div>
  </section>

  <section>
    <h2>3. Border Inspection Findings ({len(report.findings)})</h2>
    <div class="filter-bar">
      <button class="filter-btn active" onclick="filterFindings('ALL', this)">All ({len(report.findings)})</button>
      <button class="filter-btn" onclick="filterFindings('FAIL', this)">Fail</button>
      <button class="filter-btn" onclick="filterFindings('WARNING', this)">Warning</button>
    </div>
    {''.join(findings_html) if findings_html else '<p>Zero border violations. Every passport stamped cleanly.</p>'}
  </section>

  <section>
    <h2>4. Safe Repair Patches ({len(report.patches)})</h2>
    {''.join(patches_html) if patches_html else '<p>No repair patches required.</p>'}
  </section>
</div>
<script>
function filterFindings(status, btn) {{
  document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('.finding-card').forEach(card => {{
    card.style.display = (status === 'ALL' || card.dataset.status === status) ? 'block' : 'none';
  }});
}}
</script>
</body>
</html>
"""
