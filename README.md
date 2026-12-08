<div align="center">

<img src="assets/logo.png" alt="Lost in Translation logo" width="220" />

# Lost in Translation

*Your app speaks five languages. Badly.*

[![MIT license](https://img.shields.io/badge/license-MIT-287c65)](LICENSE) [![Version 0.1.0](https://img.shields.io/badge/version-0.1.0-4268b2)](#status) [![Platforms](https://img.shields.io/badge/platforms-ChatGPT%20%7C%20Codex%20%7C%20Claude%20%7C%20Antigravity-6957a0)](#platform-packages) [![CI workflow](https://img.shields.io/badge/CI-unittest-3b82f6)](.github/workflows/ci.yml)

</div>

Lost in Translation (`localcheck` / `/localcheck`) audits i18n JSON and YAML locale bundles, `fallbackLng` inheritance chains, interpolation placeholders, CLDR cardinal plural forms, ~40% pseudolocalization stretch, RTL CSS traps, bidi isolation, and hardcoded TSX/JSX/HTML text before release. It stamps each locale passport with a 0 to 100 score, emits safe CSS logical-property diffs alongside `HUMAN_REVIEW_REQUIRED` translation stubs, and renders an offline dark-mode HTML **Locale Passport Matrix** with side-by-side `en`, `pseudo-XL`, and `ar-RTL` cards.

## Why it matters and who benefits

Apps that pass English QA break quietly in Berlin, Cairo, and Warsaw. One renamed `{{userName}}` variable crashes checkout greetings, omitting `_few` and `_many` in Arabic drops real counts, physical `margin-left` and `text-align: left` rules invert RTL layouts, and narrow `110px` buttons slice German labels in half.

- **Frontend and product engineers** catch broken interpolation variables, physical CSS traps, fixed-width button clipping, and hardcoded UI strings in TSX/JSX/HTML before merging pull requests.
- **Localization leads and students** validate regional `fallbackLng` setups such as `en-GB` to `en` without false positives while checking CLDR plural completeness across `en`, `de`, `ar`, `pl`, and `ja`.
- **Release maintainers and CI pipelines** gate multi-language builds with `--fail-on-error`, JSON output, and a single-file offline HTML Locale Passport Matrix.

## How it works

![Lost in Translation quick overview](assets/overview.png)

## See it run

![Lost in Translation terminal and Locale Passport Matrix walkthrough](assets/demo.gif)

[Read the full recorded command transcript](assets/demo-transcript.txt)

## Platform packages

| Platform | Skill location | Invocation |
| --- | --- | --- |
| Claude | `skills/localcheck/SKILL.md` with `.claude-plugin/plugin.json` | `/lost-in-translation:localcheck` where plugin skills are supported |
| Antigravity | `skills/localcheck/SKILL.md` with `plugin.json` | `/localcheck` where skill slash commands are supported |
| ChatGPT / Codex | `skills/lost-in-translation/SKILL.md` with `plugin.json` | Mention `Lost in Translation` or `$localcheck` with target paths |
| GitHub / CLI | `lost-in-translation/SKILL.md` with runtime, launchers, and tests | Run `localcheck --help` locally or load the skill in a compatible host |

The core runtime requires Python 3.10 or newer and zero third-party packages. When `i18next-cli` or `playwright` are installed locally, `localcheck` detects them automatically without downloading dependencies.

## Install from GitHub or direct download

One repository works for **Claude**, **Antigravity**, **ChatGPT / Codex**, and local CLI use.

```shell
# Claude (run inside Claude)
/plugin marketplace add himanshu5trpth/lost-in-translation
/plugin install lost-in-translation@lost-in-translation-marketplace

# Antigravity (Windows PowerShell)
git clone https://github.com/himanshu5trpth/lost-in-translation.git "$HOME\.gemini\config\plugins\lost-in-translation"

# Antigravity (macOS / Linux)
git clone https://github.com/himanshu5trpth/lost-in-translation.git ~/.gemini/config/plugins/lost-in-translation

# ChatGPT / Codex (Windows PowerShell)
git clone https://github.com/himanshu5trpth/lost-in-translation.git "$HOME\.codex\skills\lost-in-translation"

# Local CLI install via pip (zero-dependency core)
git clone https://github.com/himanshu5trpth/lost-in-translation.git
cd lost-in-translation
python -m pip install .
localcheck --help

# Direct ZIP download
curl -L -o lost-in-translation.zip https://github.com/himanshu5trpth/lost-in-translation/archive/refs/heads/main.zip
```

After extracting the ZIP archive, run `python lost-in-translation/scripts/localcheck.py --help` or add the folder to `PATH` to call `localcheck.cmd` on Windows and `sh ./localcheck` on macOS or Linux. You can also copy the portable skill into any workspace with `localcheck install-host antigravity --workspace /path/to/project` (or `claude`, `codex`, `cursor`).

## Quick start

Run the offline demo against `examples/polyglot-checkout/` and compare it with the passing `clean_checkout/` fixture:

```shell
localcheck --help
localcheck --version
localcheck demo --verbose
localcheck demo --format html --output passport-matrix.html
localcheck report --locales examples/polyglot-checkout/clean_checkout/locales --source examples/polyglot-checkout/clean_checkout --fail-on-error
localcheck stretch --locales examples/polyglot-checkout/locales --source examples/polyglot-checkout --write-pseudo pseudo-XL.json --dry-run
localcheck fix --locales examples/polyglot-checkout/locales --source examples/polyglot-checkout
localcheck doctor
```

## Detailed workflow

![Lost in Translation full component architecture](assets/architecture.png)

1. **Audit keys, fallbacks, and CLDR plurals (`locale_auditor.py`)**: Parses nested and flat i18next JSON and YAML locale files using the Python standard library. Resolves configured `fallbackLng` chains so valid regional overrides such as `en-GB` inheriting from `en` pass cleanly, flags missing keys (`LOC-01`), orphan keys (`LOC-02`), placeholder mismatches across `{{name}}`, `{count}`, and `%s` (`LOC-03`), and incomplete i18next or ICU plural forms (`PLR-01`, `PLR-02`) for `en`, `de`, `ar`, `pl`, `ja`, and sibling locales.
2. **Stretch UI copy and inspect RTL (`pseudolocale_and_rtl.py`)**: Generates deterministic ~40% pseudolocalization (`[!!! Ɓüý Ńöŵ !!!]`) while keeping `{{...}}`, `{...}`, `%s`, and HTML/JSX tags untouched. Scans CSS, TSX, JSX, and HTML for missing `dir="rtl"` handling (`RTL-01`), physical CSS traps such as `margin-left` or `text-align: left` (`RTL-02`), and unisolated bidirectional tokens (`RTL-03`).
3. **Scan hardcoded UI text and container clipping (`hardcoded_and_overflow.py`)**: Walks TSX, JSX, and HTML files to catch untranslated user-visible text and attributes (`SRC-01`) while skipping `data-testid`, CSS classes, camelCase identifiers, URLs, and existing `t(...)` calls. Estimates rendered label width against fixed-width `overflow: hidden` or `white-space: nowrap` rules (`OVF-01`, `OVF-02`), with optional headless Playwright DOM probing (`OVF-DOM`).
4. **Emit safe repairs and Locale Passport Matrix (`repair_and_report.py`)**: Separates deterministic CSS logical-property unified diffs (`SAFE_AUTO_DIFF`) from missing translations marked `HUMAN_REVIEW_REQUIRED`, never inventing human copy. Outputs terminal summaries, JSON, Markdown, or the offline dark-mode HTML **Locale Passport Matrix** featuring side-by-side `en`, `pseudo-XL`, and `ar-RTL` UI cards.

## Rules and 5-state taxonomy

Every check emits `PASS`, `FAIL`, `WARNING`, `NOT_RUN`, or `UNKNOWN`:

| Rule | Category | What triggers a failure or warning |
| --- | --- | --- |
| `LOC-01` | Keys | Required key missing in target locale and unresolved by `fallbackLng` (`FAIL`) |
| `LOC-02` | Keys | Orphan key present in target locale but absent from `--base-lng` (`WARNING`) |
| `LOC-03` | Placeholders | Interpolation token mismatch across `{{var}}`, `{var}`, `%s`, or `$t(...)` (`FAIL`) |
| `PLR-01` / `PLR-02` | Plurals | Missing required CLDR cardinal suffix or ICU plural branch (`FAIL`) |
| `PLR-03` | Plurals | Unused CLDR suffix present for that language (`WARNING`) |
| `RTL-01` | RTL | No `dir="rtl"` or `[dir="rtl"]` handling found in UI sources (`FAIL` when RTL locale exists) |
| `RTL-02` | RTL | Physical CSS property (`margin-left`, `padding-right`, `text-align: left`) (`FAIL`) |
| `RTL-03` | Bidi | Unisolated LTR token, URL, or ID inside RTL text or JSX (`WARNING`) |
| `SRC-01` | Hardcoded | Untranslated visible text or user attribute in TSX/JSX/HTML (`FAIL`) |
| `OVF-01` / `OVF-02` | Overflow | Real locale (`FAIL`) or `pseudo-XL` (`WARNING`) exceeds fixed-width container |
| `OVF-DOM` | Overflow | Optional Playwright `scrollWidth > clientWidth` check (`NOT_RUN` when absent) |

## Commands and options

| Command | Purpose |
| --- | --- |
| `localcheck keys` | Audit missing keys, orphan keys, `fallbackLng` chains, and placeholders |
| `localcheck plural` | Audit CLDR/i18next plural suffixes and ICU plural categories |
| `localcheck stretch` | Run ~40% pseudolocalization and container width overflow checks |
| `localcheck rtl` | Audit `dir="rtl"` handling, physical CSS traps, and bidi isolation |
| `localcheck hardcoded` | Scan TSX/JSX/HTML files for untranslated user-visible English text |
| `localcheck fix` | Generate unified CSS logical diffs and `HUMAN_REVIEW_REQUIRED` stubs |
| `localcheck report` | Run all five audit pillars across locales and UI source files |
| `localcheck demo` | Run an offline audit against `examples/polyglot-checkout/` |
| `localcheck install-host HOST --workspace DIR` | Copy `/localcheck` into `claude`, `antigravity`, `codex`, or `cursor` |
| `localcheck doctor` | Inspect Python runtime, optional `i18next-cli` / Playwright adapters, and fixtures |

Supported options: `--locales`, `--source`, `--base-lng`, `--fallback-lng`, `--fail-on-error`, `--config`, `--output`, `--format {terminal,json,markdown,html}`, `--verbose`, `--quiet`, `--dry-run`, `--help`, `--version`.

## Testing

Run the standard-library unit test suite from the repository root:

```shell
python -m unittest discover -s tests -v
```

## Status

Version 0.1.0 is verified with `unittest` on Python 3.11 in the `smk` Conda environment, covering JSON and YAML locale parsing, `fallbackLng` resolution, Arabic/Polish/Japanese/English CLDR plurals, pseudolocalization, RTL CSS logical properties, hardcoded TSX detection, overflow estimation, and CLI flags. A GitHub Actions CI matrix for Python 3.10, 3.11, and 3.12 lives in `.github/workflows/ci.yml`.

## License

MIT. Copyright (c) 2026 Himanshu Tripathi.
