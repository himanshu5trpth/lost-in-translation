#!/usr/bin/env python3
"""Lost in Translation (`localcheck`) — CLI for i18n, CLDR plural, pseudolocale, RTL, and overflow auditing."""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from engine.hardcoded_and_overflow import (
    detect_browser_adapters,
    estimate_text_overflow,
    probe_html_overflow,
    scan_hardcoded_strings,
)
from engine.locale_auditor import audit_locales, detect_i18next_cli, discover_locales
from engine.models import ALIAS, FAIL, PROJECT_NAME, VERSION, LocalcheckReport
from engine.pseudolocale_and_rtl import inspect_rtl, pseudolocalize_bundle
from engine.repair_and_report import (
    finalize_report,
    generate_repairs,
    render_html_passport_matrix,
    render_json,
    render_markdown,
    render_terminal,
)

HOST_TARGETS = {
    "claude": Path(".claude") / "skills" / "localcheck",
    "antigravity": Path(".agents") / "skills" / "localcheck",
    "codex": Path(".codex") / "skills" / "localcheck",
    "cursor": Path(".cursor") / "skills" / "localcheck",
}


def _find_demo_root() -> Path | None:
    candidates = [
        SCRIPT_DIR.parent.parent / "examples" / "polyglot-checkout",
        SCRIPT_DIR.parent / "examples" / "polyglot-checkout",
        SCRIPT_DIR.parent.parent.parent / "examples" / "polyglot-checkout",
    ]
    for cand in candidates:
        if (cand / "locales").is_dir():
            return cand
    return None


def _find_skill_source() -> Path:
    candidates = [
        Path.cwd() / "skills" / "localcheck",
        SCRIPT_DIR.parent,
        SCRIPT_DIR.parent.parent / "skills" / "localcheck",
    ]
    for parent in SCRIPT_DIR.parents:
        candidates.append(parent / "skills" / "localcheck")
        candidates.append(parent / "skill")
    for cand in candidates:
        if (cand / "SKILL.md").is_file():
            return cand
    raise FileNotFoundError("Could not locate bundled SKILL.md directory.")


def _load_config(path_str: str | None) -> dict[str, Any]:
    if not path_str:
        return {}
    p = Path(path_str)
    if not p.is_file():
        raise FileNotFoundError(f"Config file not found: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def _write_or_print(text: str, output_path: str | None, *, dry_run: bool = False) -> None:
    if output_path:
        if dry_run:
            print(f"[dry-run] Would write {len(text.encode('utf-8'))} bytes to {output_path}")
            return
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"Wrote output to {out}")
    else:
        sys.stdout.write(text)


def _add_common_flags(p: argparse.ArgumentParser, *, is_subparser: bool = False) -> None:
    sup = argparse.SUPPRESS
    p.add_argument("--locales", metavar="DIR", default=sup if is_subparser else None, help="Path to locale JSON/YAML directory (e.g. ./locales).")
    p.add_argument("--source", metavar="DIR", default=sup if is_subparser else None, help="Path to TSX/JSX/HTML/CSS source directory.")
    p.add_argument("--base-lng", metavar="LNG", default=sup if is_subparser else None, help="Source base language code (default: en).")
    p.add_argument(
        "--fallback-lng",
        metavar="SPEC",
        default=sup if is_subparser else None,
        help="i18next fallbackLng spec (e.g. en, en-GB=en, none, or JSON mapping).",
    )
    p.add_argument("--fail-on-error", action="store_true", default=sup if is_subparser else False, help="Exit with code 1 if any FAIL finding is detected.")
    p.add_argument("--config", metavar="FILE", default=sup if is_subparser else None, help="Load JSON configuration defaults.")
    p.add_argument("--output", "-o", metavar="FILE", default=sup if is_subparser else None, help="Write report or patch output to FILE.")
    p.add_argument(
        "--format",
        "-f",
        choices=["terminal", "json", "markdown", "html"],
        default=sup if is_subparser else None,
        help="Output format (default: terminal).",
    )
    p.add_argument("--verbose", "-v", action="store_true", default=sup if is_subparser else False, help="Show evidence, fix hints, and pseudo-XL previews.")
    p.add_argument("--quiet", "-q", action="store_true", default=sup if is_subparser else False, help="Print one-line border verdict summary only.")
    p.add_argument("--dry-run", action="store_true", default=sup if is_subparser else False, help="Preview planned outputs or patches without writing files.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=ALIAS,
        description=(
            f"{PROJECT_NAME} v{VERSION} — Exasperated polyglot border inspector stamping locale passports "
            "for i18next keys, CLDR plurals, ~40%% pseudolocalization stretch, RTL traps, and hardcoded UI text."
        ),
    )
    parser.add_argument("--version", action="version", version=f"{PROJECT_NAME} ({ALIAS}) {VERSION}")
    _add_common_flags(parser, is_subparser=False)

    sub_common = argparse.ArgumentParser(add_help=False)
    _add_common_flags(sub_common, is_subparser=True)

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("keys", parents=[sub_common], help="Audit missing keys, orphan keys, fallbackLng chains, and placeholder sync.")
    sub.add_parser("plural", parents=[sub_common], help="Audit CLDR/i18next plural suffixes and ICU plural categories.")

    p_stretch = sub.add_parser("stretch", parents=[sub_common], help="Run ~40%% pseudolocalization and container width overflow checks.")
    p_stretch.add_argument("--write-pseudo", metavar="FILE", default=None, help="Optionally write generated pseudo-XL locale JSON to FILE.")

    sub.add_parser("rtl", parents=[sub_common], help="Audit RTL direction support, physical CSS traps, and bidi isolation.")
    sub.add_parser("hardcoded", parents=[sub_common], help="Scan TSX/JSX/HTML files for untranslated user-visible English strings.")

    p_fix = sub.add_parser("fix", parents=[sub_common], help="Generate safe key-wiring, placeholder-sync, and CSS logical-property patches.")
    p_fix.add_argument("--apply", action="store_true", help="Apply deterministic CSS logical-property fixes in place (honors --dry-run).")

    p_report = sub.add_parser("report", parents=[sub_common], help="Run full 5-pillar Locale Passport audit across locales and source.")
    p_report.add_argument("--probe-browser", action="store_true", help="Also run optional headless Playwright DOM overflow probe on HTML previews.")

    sub.add_parser("demo", parents=[sub_common], help="Run full offline audit on bundled examples/polyglot-checkout/ fixture.")

    p_host = sub.add_parser("install-host", parents=[sub_common], help="Install portable /localcheck skill into a workspace host.")
    p_host.add_argument("host", choices=sorted(HOST_TARGETS), help="Target AI host (claude, antigravity, codex, cursor).")
    p_host.add_argument("--workspace", default=".", help="Workspace directory path (default: .).")

    sub.add_parser("doctor", parents=[sub_common], help="Verify Python runtime, optional i18next-cli / Playwright adapters, and fixtures.")

    return parser


def _resolve_paths(
    locales_arg: str | None,
    source_arg: str | None,
    *,
    is_demo: bool = False,
) -> tuple[Path | None, Path | None]:
    if is_demo:
        demo_root = _find_demo_root()
        if demo_root is None:
            raise FileNotFoundError("Demo fixture examples/polyglot-checkout not found.")
        return demo_root / "locales", demo_root

    locales_dir = Path(locales_arg) if locales_arg else None
    source_dir = Path(source_arg) if source_arg else None

    if locales_dir is None and (Path.cwd() / "locales").is_dir():
        locales_dir = Path.cwd() / "locales"
    if source_dir is None and locales_dir is not None and locales_dir.parent.exists():
        # Default source_dir to sibling `src` or parent if locales/ is inside component folder
        if (locales_dir.parent / "src").is_dir():
            source_dir = locales_dir.parent / "src"
        else:
            source_dir = locales_dir.parent
    return locales_dir, source_dir


def _run_pipeline(
    cmd: str,
    *,
    locales_dir: Path | None,
    source_dir: Path | None,
    base_lng: str,
    fallback_spec: Any,
    probe_browser: bool = False,
) -> LocalcheckReport:
    adapters = {
        "i18next_cli": detect_i18next_cli(),
        "browser": detect_browser_adapters(),
    }

    bundles: dict[str, tuple[Path, dict[str, str]]] = {}
    fallback_map: dict[str, list[str]] = {}
    scorecards = []
    findings = []

    run_keys = cmd in ("keys", "report", "demo", "fix")
    run_plural = cmd in ("plural", "report", "demo", "fix")
    run_stretch = cmd in ("stretch", "report", "demo", "fix")
    run_rtl = cmd in ("rtl", "report", "demo", "fix")
    run_hardcoded = cmd in ("hardcoded", "report", "demo", "fix")

    if locales_dir is not None and locales_dir.exists():
        if run_keys or run_plural:
            bundles, fallback_map, scorecards, locale_findings = audit_locales(
                locales_dir,
                base_lng=base_lng,
                fallback_spec=fallback_spec,
                check_keys=run_keys,
                check_plurals=run_plural,
            )
            findings.extend(locale_findings)
        else:
            bundles = discover_locales(locales_dir)
    elif run_keys or run_plural:
        raise FileNotFoundError("No `--locales` directory provided or discovered in current directory.")

    locales_audited = [s.locale for s in scorecards] or sorted(bundles.keys())

    if run_rtl:
        findings.extend(inspect_rtl(source_dir, locales_audited, bundles))

    if run_hardcoded:
        findings.extend(scan_hardcoded_strings(source_dir))

    if run_stretch:
        findings.extend(estimate_text_overflow(source_dir, bundles, base_lng=base_lng))
        if probe_browser and source_dir and source_dir.exists():
            for html_file in sorted(source_dir.glob("*.html")):
                findings.extend(probe_html_overflow(html_file))

    patches = generate_repairs(findings, bundles, source_dir, base_lng=base_lng)

    return finalize_report(
        command=cmd,
        locales_dir=str(locales_dir) if locales_dir else "",
        source_dir=str(source_dir) if source_dir else "",
        base_lng=base_lng,
        fallback_map=fallback_map,
        scorecards=scorecards,
        findings=findings,
        locale_bundles=bundles,
        patches=patches,
        optional_adapters=adapters,
        timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def _format_report(report: LocalcheckReport, fmt: str, *, verbose: bool, quiet: bool) -> str:
    if fmt == "json":
        return render_json(report)
    if fmt == "markdown":
        return render_markdown(report)
    if fmt == "html":
        return render_html_passport_matrix(report)
    return render_terminal(report, verbose=verbose, quiet=quiet)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        cfg = _load_config(args.config)
    except (FileNotFoundError, json.JSONDecodeError) as err:
        sys.stderr.write(f"Configuration error: {err}\n")
        return 2

    locales_arg = args.locales or cfg.get("locales")
    source_arg = args.source or cfg.get("source")
    base_lng = args.base_lng or cfg.get("base_lng", "en")
    fallback_spec = args.fallback_lng if args.fallback_lng is not None else cfg.get("fallback_lng")
    fail_on_error = bool(args.fail_on_error or cfg.get("fail_on_error", False))
    fmt = (args.format or cfg.get("format") or "terminal").lower()
    output_path = args.output or cfg.get("output")
    verbose = bool(args.verbose or cfg.get("verbose", False))
    quiet = bool(args.quiet or cfg.get("quiet", False))
    dry_run = bool(args.dry_run)
    cmd = args.command

    if cmd == "doctor":
        demo_root = _find_demo_root()
        i18n_cli = detect_i18next_cli()
        browser = detect_browser_adapters()
        info = {
            "tool": PROJECT_NAME,
            "alias": ALIAS,
            "version": VERSION,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "zero_dependency_core": True,
            "optional_i18next_cli": i18n_cli,
            "optional_browser_probe": browser,
            "demo_fixture": str(demo_root) if demo_root else "missing",
        }
        if fmt == "json":
            _write_or_print(json.dumps(info, indent=2) + "\n", output_path, dry_run=dry_run)
        else:
            lines = [
                f"{PROJECT_NAME} ({ALIAS} v{VERSION}) Doctor",
                f"  Python               : {info['python']} ({platform.system()})",
                "  Zero-Dep Core        : OK (stdlib JSON/YAML, CLDR plurals, pseudolocalizer, RTL/TSX scanner)",
                f"  i18next-cli Adapter  : {i18n_cli['note']}",
                f"  Browser DOM Probe    : {browser['note']}",
                f"  Demo Fixture         : {info['demo_fixture']}",
            ]
            _write_or_print("\n".join(lines) + "\n", output_path, dry_run=dry_run)
        return 0

    if cmd == "install-host":
        src = _find_skill_source()
        dest = Path(args.workspace).resolve() / HOST_TARGETS[args.host]
        if dry_run:
            print(f"[dry-run] Would copy {src} -> {dest}")
            return 0
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        print(f"Installed /localcheck skill for {args.host} at {dest}")
        return 0

    try:
        locales_dir, source_dir = _resolve_paths(locales_arg, source_arg, is_demo=(cmd == "demo"))
        report = _run_pipeline(
            cmd,
            locales_dir=locales_dir,
            source_dir=source_dir,
            base_lng=base_lng,
            fallback_spec=fallback_spec,
            probe_browser=bool(getattr(args, "probe_browser", False)),
        )
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as err:
        sys.stderr.write(f"Error: {err}\n")
        return 2

    if cmd == "stretch" and getattr(args, "write_pseudo", None):
        if locales_dir and (locales_dir / f"{base_lng}.json").is_file():
            base_flat = discover_locales(locales_dir)[base_lng][1]
            pseudo_json = json.dumps(pseudolocalize_bundle(base_flat), ensure_ascii=False, indent=2) + "\n"
            _write_or_print(pseudo_json, args.write_pseudo, dry_run=dry_run)
        elif locales_dir:
            bundles = discover_locales(locales_dir)
            pseudo_json = json.dumps(pseudolocalize_bundle(bundles[base_lng][1]), ensure_ascii=False, indent=2) + "\n"
            _write_or_print(pseudo_json, args.write_pseudo, dry_run=dry_run)

    if cmd == "fix":
        if getattr(args, "apply", False):
            applied = 0
            for p in report.patches:
                if p["kind"] == "css_logical_diff" and not p.get("human_review_required"):
                    fp = Path(p["file_path"])
                    if dry_run:
                        print(f"[dry-run] Would apply safe CSS logical-property patch to {fp}")
                    else:
                        fp.write_text(p["patched_text"], encoding="utf-8")
                        print(f"Applied safe CSS logical-property patch to {fp}")
                    applied += 1
            if applied == 0:
                print("No safe auto-applicable CSS patches pending (translation patches require HUMAN_REVIEW_REQUIRED).")
        if fmt == "terminal" and not output_path:
            out_lines = [f"=== {PROJECT_NAME} (`localcheck fix`) — Repair Manifest ==="]
            if not report.patches:
                out_lines.append("Zero patches needed. Every passport is clean.")
            for p in report.patches:
                tag = "HUMAN_REVIEW_REQUIRED" if p.get("human_review_required") else "SAFE_AUTO_DIFF"
                out_lines.append(f"\n[{tag}] {p['summary']}")
                out_lines.append(p["content"].rstrip())
            _write_or_print("\n".join(out_lines) + "\n", None, dry_run=dry_run)
            if fail_on_error and report.summary_status == FAIL:
                return 1
            return 0

    rendered = _format_report(report, fmt, verbose=verbose, quiet=quiet)
    _write_or_print(rendered, output_path, dry_run=dry_run)

    if fail_on_error and report.summary_status == FAIL:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
