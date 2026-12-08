---
name: localcheck
description: "Audit i18n locale bundles (JSON/YAML), CLDR plural forms (i18next suffixes and ICU), interpolation placeholders, ~40% pseudolocalization stretch and overflow clipping, RTL CSS logical properties, bidi isolation, and hardcoded TSX/JSX/HTML strings. Use when checking localization readiness, debugging broken Arabic/Polish/German translations, inspecting RTL layout bugs, or running /localcheck."
---

# Lost in Translation (`/localcheck`)

*Your app speaks five languages. Badly.*

Lost in Translation (`localcheck`) acts as an exasperated polyglot border inspector stamping locale passports. It audits i18next JSON/YAML locale bundles (respecting `fallbackLng` chains), verifies CLDR cardinal plural completeness, catches mismatched `{{var}}` / `{count}` / `%s` placeholders, stretches copy by ~40% with deterministic pseudolocalization, flags physical CSS directional traps that break RTL layouts, scans TSX/JSX/HTML files for untranslated English strings, and renders an offline HTML **Locale Passport Matrix** with side-by-side `en` / `pseudo-XL` / `ar-RTL` visual cards.

## Short Command and Host Syntax

- **Terminal CLI**: `localcheck --help` (or `python <skill-dir>/scripts/localcheck.py --help`)
- **Antigravity**: `/localcheck`
- **Claude**: `/lost-in-translation:localcheck`
- **ChatGPT / Codex**: Mention `Lost in Translation` or `$localcheck` with the target `--locales` and `--source` directories

## Five-Pillar Border Inspection Workflow

### 1. Audit Keys, Fallbacks, and Placeholders (`keys`, `plural`)
Inspect JSON/YAML locale bundles against your base language while honoring configured `fallbackLng` chains:

```shell
python <skill-dir>/scripts/localcheck.py keys --locales ./locales --base-lng en --fallback-lng en-GB=en --verbose
python <skill-dir>/scripts/localcheck.py plural --locales ./locales --base-lng en
```

Regional variants such as `en-GB` inheriting from `en` pass cleanly when covered by `fallbackLng`, while missing translations in distinct languages (`de`, `ar`) or broken placeholders (`{{userName}}` vs `{{name}}`) fail at the gate. Consult `references/cldr-plural-and-rtl-rules.md` for CLDR plural categories (`en`, `de`, `ar`, `pl`, `ja`) and RTL/bidi rules.

### 2. Stretch with Pseudolocalization and Overflow Checks (`stretch`)
Stress-test buttons and narrow cards with deterministic ~40% pseudolocalization (`[!!! Ɓüý Ńöŵ !!!]`) that keeps `{{...}}`, `{...}`, `%s`, and HTML/JSX tags untouched:

```shell
python <skill-dir>/scripts/localcheck.py stretch --locales ./locales --source ./src --write-pseudo pseudo-XL.json --dry-run
```

Fixed-width `overflow: hidden` or `white-space: nowrap` containers whose width collapses under German or `pseudo-XL` expansion trigger `OVF-01` / `OVF-02`.

### 3. Inspect RTL Mirroring and Hardcoded Strings (`rtl`, `hardcoded`)
Catch physical CSS traps (`margin-left`, `padding-right`, `text-align: left`), missing `dir="rtl"` handling, unisolated bidi tokens, and untranslated UI text in TSX/JSX/HTML:

```shell
python <skill-dir>/scripts/localcheck.py rtl --locales ./locales --source ./src
python <skill-dir>/scripts/localcheck.py hardcoded --source ./src
```

### 4. Generate Safe Repairs and Locale Passport Matrix (`fix`, `report`, `demo`)
Generate unified CSS logical-property diffs alongside key/plural stubs marked `HUMAN_REVIEW_REQUIRED` (never inventing fake human translations), or export an offline dark-mode HTML **Locale Passport Matrix**:

```shell
python <skill-dir>/scripts/localcheck.py fix --locales ./locales --source ./src
python <skill-dir>/scripts/localcheck.py report --locales ./locales --source ./src --format html --output passport-matrix.html --fail-on-error
python <skill-dir>/scripts/localcheck.py demo --verbose
```

Consult `references/worked-example.md` for a full before-and-after inspection of `examples/polyglot-checkout/` and `assets/localcheck.config.example.json` for reusable CLI defaults.
