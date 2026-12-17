"""Unit and CLI smoke tests for Lost in Translation (`localcheck`)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent

# Support running from both inner raw folder (`src/`) and public `gh/` (`lost-in-translation/scripts/`)
for cand in (ROOT / "src", ROOT / "lost-in-translation" / "scripts", ROOT / "skills" / "localcheck" / "scripts"):
    if (cand / "localcheck.py").is_file():
        SCRIPTS_DIR = cand
        break
else:
    raise RuntimeError("Could not locate localcheck.py scripts directory")

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from engine.hardcoded_and_overflow import estimate_text_overflow, scan_hardcoded_strings
from engine.locale_auditor import audit_locales, discover_locales, extract_placeholders, parse_simple_yaml
from engine.models import FAIL, PASS, WARNING
from engine.pseudolocale_and_rtl import inspect_rtl, pseudolocalize
from engine.repair_and_report import generate_repairs

LOCALCHECK_PY = SCRIPTS_DIR / "localcheck.py"
DEMO_DIR = ROOT / "examples" / "polyglot-checkout"
CLEAN_DIR = DEMO_DIR / "clean_checkout"


class LocalcheckTests(unittest.TestCase):
    def test_missing_keys_vs_valid_fallback_lng(self) -> None:
        _, fb_map, scorecards, findings = audit_locales(DEMO_DIR / "locales", base_lng="en")
        by_loc = {s.locale: s for s in scorecards}
        self.assertIn("en", fb_map.get("en-GB", []))
        self.assertEqual(by_loc["en-GB"].status, PASS)
        self.assertEqual(by_loc["en-GB"].missing_keys, 0)
        self.assertGreater(by_loc["en-GB"].fallback_resolved_keys, 0)

        self.assertEqual(by_loc["de"].status, FAIL)
        self.assertEqual(by_loc["de"].missing_keys, 1)
        self.assertTrue(any(f.rule_id == "LOC-01" and f.locale == "de" and f.key == "checkout.guarantee" for f in findings))

        # Disabling fallback explicitly makes en-GB fail missing keys
        _, _, strict_cards, _ = audit_locales(DEMO_DIR / "locales", base_lng="en", fallback_spec="none")
        strict_by_loc = {s.locale: s for s in strict_cards}
        self.assertEqual(strict_by_loc["en-GB"].status, FAIL)
        self.assertGreater(strict_by_loc["en-GB"].missing_keys, 0)

    def test_yaml_locale_parsing_and_placeholders(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            loc_dir = Path(td)
            (loc_dir / "en.yaml").write_text(
                "auth:\n  welcome: \"Hello {{name}}, %s\"\n  count: \"{n} items\"\n",
                encoding="utf-8",
            )
            (loc_dir / "fr.yaml").write_text(
                "auth:\n  welcome: \"Bonjour {{user}}, %s\"\n  count: \"{n} articles\"\n",
                encoding="utf-8",
            )
            parsed = parse_simple_yaml((loc_dir / "en.yaml").read_text(encoding="utf-8"))
            self.assertEqual(parsed["auth"]["welcome"], "Hello {{name}}, %s")
            _, _, cards, findings = audit_locales(loc_dir, base_lng="en")
            self.assertEqual({c.locale: c for c in cards}["fr"].placeholder_mismatches, 1)
            self.assertTrue(any(f.rule_id == "LOC-03" and f.key == "auth.welcome" for f in findings))
            self.assertEqual(extract_placeholders("Hi {{a}} {b} %s"), ["{{a}}", "{b}", "%arg1"])

    def test_arabic_and_japanese_cldr_plurals(self) -> None:
        _, _, scorecards, findings = audit_locales(DEMO_DIR / "locales", base_lng="en")
        by_loc = {s.locale: s for s in scorecards}
        self.assertEqual(by_loc["ar"].plural_issues, 1)
        ar_plr = [f for f in findings if f.rule_id == "PLR-01" and f.locale == "ar"]
        self.assertEqual(len(ar_plr), 1)
        self.assertIn("_few", ar_plr[0].message)
        self.assertIn("_many", ar_plr[0].message)

        # Japanese only requires `_other`, Polish requires `one, few, many, other`
        with tempfile.TemporaryDirectory() as td:
            loc_dir = Path(td)
            (loc_dir / "en.json").write_text(json.dumps({"items_one": "{{count}} item", "items_other": "{{count}} items"}), encoding="utf-8")
            (loc_dir / "ja.json").write_text(json.dumps({"items_other": "{{count}}件"}), encoding="utf-8")
            (loc_dir / "pl.json").write_text(json.dumps({"items_one": "{{count}} element", "items_other": "{{count}} elementów"}), encoding="utf-8")
            _, _, cards, pl_findings = audit_locales(loc_dir, base_lng="en")
            c_map = {c.locale: c for c in cards}
            self.assertEqual(c_map["ja"].status, PASS)
            self.assertEqual(c_map["ja"].plural_issues, 0)
            self.assertEqual(c_map["pl"].status, FAIL)
            self.assertTrue(any(f.rule_id == "PLR-01" and f.locale == "pl" and "_few" in f.message for f in pl_findings))

    def test_icu_select_and_ordinal_requirements(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            loc_dir = Path(td)
            messages = {
                "select_ok": "{gender, select, female {She} male {He} other {They}}",
                "select_bad": "{gender, select, female {She} male {He}}",
                "ordinal_ok": "{pos, selectordinal, one {#st} two {#nd} few {#rd} other {#th}}",
                "ordinal_bad": "{pos, selectordinal, one {#st} other {#th}}",
                "nested_bad": "{gender, select, other {{pos, selectordinal, other {#th}}}}",
                "cardinal_ok": "{n, plural, one {One} other {Many}}",
                "cardinal_bad": "{n, plural, =1 {One} other {Many}}",
            }
            (loc_dir / "en.json").write_text(json.dumps(messages), encoding="utf-8")
            (loc_dir / "en-GB.json").write_text(json.dumps(messages), encoding="utf-8")
            _, _, cards, findings = audit_locales(loc_dir, base_lng="en")
            expected = {"select_bad", "ordinal_bad", "nested_bad", "cardinal_bad"}
            for locale in ("en", "en-GB"):
                issues = [f for f in findings if f.locale == locale and f.rule_id == "PLR-02"]
                self.assertEqual({f.key for f in issues}, expected)
                self.assertEqual(len(issues), len(expected))
                self.assertEqual(next(c for c in cards if c.locale == locale).plural_issues, 4)
                ordinal = next(f for f in issues if f.key == "ordinal_bad")
                self.assertIn("few, two", ordinal.message)
            _, _, cards, findings = audit_locales(loc_dir, base_lng="en", check_plurals=False)
            self.assertFalse(any(f.rule_id == "PLR-02" for f in findings))
            self.assertTrue(all(c.plural_issues == 0 for c in cards))

    def test_icu_ordinal_categories_are_language_specific(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            loc_dir = Path(td)
            en = {"position": "{pos, selectordinal, one {#st} two {#nd} few {#rd} other {#th}}"}
            ja = {"position": "{pos, selectordinal, other {#}}"}
            (loc_dir / "en.json").write_text(json.dumps(en), encoding="utf-8")
            (loc_dir / "ja.json").write_text(json.dumps(ja), encoding="utf-8")
            _, _, cards, findings = audit_locales(loc_dir, base_lng="en")
            self.assertEqual(next(c for c in cards if c.locale == "ja").plural_issues, 0)
            self.assertFalse(any(f.rule_id == "PLR-02" for f in findings))

    def test_pseudolocalization_preserves_placeholders_and_expands(self) -> None:
        cta = pseudolocalize("Buy Now")
        self.assertEqual(cta, "[!!! Ɓüý Ńöŵ !!!]")

        src = "Welcome back, {{name}}! You have {count} items in <strong>Cart</strong> (%s)."
        stretched = pseudolocalize(src)
        self.assertTrue(stretched.startswith("[!!! ") and stretched.endswith(" !!!]"))
        for token in ("{{name}}", "{count}", "<strong>", "</strong>", "%s"):
            self.assertIn(token, stretched)
        self.assertGreaterEqual(len(stretched), int(len(src) * 1.35))

    def test_rtl_physical_css_and_bidi_isolation(self) -> None:
        rtl_findings = inspect_rtl(DEMO_DIR, ["en", "de", "ar", "en-GB"], discover_locales(DEMO_DIR / "locales"))
        rule_ids = {f.rule_id for f in rtl_findings}
        self.assertIn("RTL-01", rule_ids)
        self.assertIn("RTL-02", rule_ids)
        evidences = "\n".join(f.evidence for f in rtl_findings if f.rule_id == "RTL-02")
        self.assertIn("margin-left", evidences)
        self.assertIn("text-align: left", evidences)

        clean_rtl = inspect_rtl(CLEAN_DIR, ["en", "de", "ar", "en-GB"], discover_locales(CLEAN_DIR / "locales"))
        self.assertEqual(clean_rtl, [])

    def test_hardcoded_tsx_scanner_skips_non_ui_tokens(self) -> None:
        findings = scan_hardcoded_strings(DEMO_DIR)
        msgs = "\n".join(f.message for f in findings)
        self.assertIn("Express Shipping Notice", msgs)
        self.assertIn("Enter promo code", msgs)
        self.assertNotIn("checkout-card", msgs)
        self.assertNotIn("checkout.title", msgs)

        self.assertEqual(scan_hardcoded_strings(CLEAN_DIR), [])

    def test_overflow_detection_and_repairs_mark_human_review(self) -> None:
        bundles = discover_locales(DEMO_DIR / "locales")
        ovf = estimate_text_overflow(DEMO_DIR, bundles, base_lng="en")
        self.assertTrue(any(f.rule_id == "OVF-01" and f.locale == "de" for f in ovf))
        self.assertTrue(any(f.rule_id == "OVF-02" and f.locale == "pseudo-XL" for f in ovf))

        _, _, _, loc_findings = audit_locales(DEMO_DIR / "locales", base_lng="en")
        all_findings = loc_findings + inspect_rtl(DEMO_DIR, ["en", "de", "ar"], bundles) + scan_hardcoded_strings(DEMO_DIR) + ovf
        patches = generate_repairs(all_findings, bundles, DEMO_DIR, base_lng="en")
        stub_patches = [p for p in patches if p["kind"] == "locale_stub"]
        self.assertTrue(stub_patches)
        self.assertTrue(all("HUMAN_REVIEW_REQUIRED" in p["content"] for p in stub_patches))
        css_patches = [p for p in patches if p["kind"] == "css_logical_diff"]
        self.assertTrue(css_patches)
        self.assertIn("margin-inline-start:", css_patches[0]["content"])

    def test_cli_flags_dry_run_and_clean_pass(self) -> None:
        # --version
        ver = subprocess.run([sys.executable, str(LOCALCHECK_PY), "--version"], capture_output=True, text=True, check=False)
        self.assertEqual(ver.returncode, 0)
        self.assertIn("localcheck", ver.stdout)

        # --fail-on-error exits 1 on failing demo
        fail_proc = subprocess.run(
            [sys.executable, str(LOCALCHECK_PY), "demo", "--fail-on-error", "--quiet"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(fail_proc.returncode, 1)
        self.assertIn("[FAIL]", fail_proc.stdout)

        # clean_checkout passes with exit 0 and 100/100
        clean_proc = subprocess.run(
            [
                sys.executable,
                str(LOCALCHECK_PY),
                "report",
                "--locales",
                str(CLEAN_DIR / "locales"),
                "--source",
                str(CLEAN_DIR),
                "--fail-on-error",
                "--format",
                "json",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(clean_proc.returncode, 0, msg=clean_proc.stderr)
        payload = json.loads(clean_proc.stdout)
        self.assertEqual(payload["summary_status"], PASS)
        self.assertEqual(payload["overall_score"], 100)
        self.assertEqual(payload["findings"], [])

        # --dry-run prevents writing files on --output, stretch --write-pseudo, and install-host
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            html_out = td_path / "passport.html"
            pseudo_out = td_path / "pseudo.json"
            cfg_path = td_path / "cfg.json"
            cfg_path.write_text(json.dumps({"base_lng": "en", "format": "html"}), encoding="utf-8")

            dry_demo = subprocess.run(
                [sys.executable, str(LOCALCHECK_PY), "demo", "--config", str(cfg_path), "--output", str(html_out), "--dry-run"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(dry_demo.returncode, 0)
            self.assertFalse(html_out.exists())
            self.assertIn("[dry-run]", dry_demo.stdout)

            dry_stretch = subprocess.run(
                [
                    sys.executable,
                    str(LOCALCHECK_PY),
                    "stretch",
                    "--locales",
                    str(DEMO_DIR / "locales"),
                    "--source",
                    str(DEMO_DIR),
                    "--write-pseudo",
                    str(pseudo_out),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(dry_stretch.returncode, 0)
            self.assertFalse(pseudo_out.exists())

            host_ws = td_path / "ws"
            dry_host = subprocess.run(
                [sys.executable, str(LOCALCHECK_PY), "install-host", "antigravity", "--workspace", str(host_ws), "--dry-run"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(dry_host.returncode, 0)
            self.assertFalse((host_ws / ".agents" / "skills" / "localcheck").exists())


if __name__ == "__main__":
    unittest.main()
