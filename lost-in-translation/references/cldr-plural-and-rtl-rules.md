# CLDR Plural, Placeholder, RTL, and Taxonomy Reference

## 1. Five-State Taxonomy

Every check in `localcheck` emits one of five explicit states:

| State | Meaning | Exit impact with `--fail-on-error` |
| --- | --- | --- |
| `PASS` | Rule satisfied or valid `fallbackLng` resolution | Exit `0` |
| `FAIL` | Missing required key, broken placeholder, missing CLDR plural, missing RTL root dir, physical CSS trap, hardcoded UI text, or real-locale clipping | Exit `1` |
| `WARNING` | Orphan key, unused CLDR plural suffix, unisolated bidi token, or `pseudo-XL` stretch overflow | Exit `0` |
| `NOT_RUN` | Optional adapter (`i18next-cli` or Playwright DOM probe) skipped because dependency is absent | Exit `0` |
| `UNKNOWN` | Unclassified input or malformed configuration | Exit `2` on CLI config error |

## 2. Built-in CLDR Cardinal Plural Rules

`localcheck` normalizes regional tags (e.g. `ar-SA` -> `ar`, `en-GB` -> `en`) and checks both i18next v4 suffixes (`_zero`, `_one`, `_two`, `_few`, `_many`, `_other`) and ICU `{count, plural, ...}` blocks:

| Language | Primary Tag | Required CLDR Categories |
| --- | --- | --- |
| English, German, Dutch, Spanish (non-compact) | `en`, `de`, `nl` | `one`, `other` |
| Arabic | `ar` | `zero`, `one`, `two`, `few`, `many`, `other` |
| Polish, Russian, Ukrainian, Czech, Slovak | `pl`, `ru`, `uk`, `cs`, `sk` | `one`, `few`, `many`, `other` |
| French, Portuguese, Italian, Catalan | `fr`, `pt`, `it`, `ca` | `one`, `many`, `other` |
| Hebrew | `he` | `one`, `two`, `many`, `other` |
| Japanese, Chinese, Korean, Vietnamese, Thai, Indonesian | `ja`, `zh`, `ko`, `vi`, `th`, `id` | `other` |

Notice why this prevents false positives: Japanese (`ja`) only needs `_other`, so omitting `_one` in `ja.json` passes cleanly. Arabic (`ar`) requires all six categories, so omitting `_few` or `_many` fails `PLR-01`.

## 3. `fallbackLng` Resolution Policy

- Regional variants sharing the primary subtag of a fallback entry (for example `en-GB` -> `en`) resolve missing keys through `fallbackLng` as `PASS` (`fallback_resolved_keys`).
- Distinct languages (`de`, `ar`) do not silently pass by falling back to `en` unless explicitly mapped (`--fallback-lng de=en`), because serving English strings in Berlin or Cairo is a broken user experience.
- Pass `--fallback-lng none` to disable all fallback resolution for strict bundle audits.

## 4. RTL and CSS Logical Properties (`RTL-01`, `RTL-02`, `RTL-03`)

| Physical CSS Trap (Fails) | CSS Logical Replacement (Passes) | Tailwind Equivalent |
| --- | --- | --- |
| `margin-left` / `margin-right` | `margin-inline-start` / `margin-inline-end` | `ms-*` / `me-*` |
| `padding-left` / `padding-right` | `padding-inline-start` / `padding-inline-end` | `ps-*` / `pe-*` |
| `border-left` / `border-right` | `border-inline-start` / `border-inline-end` | `border-s-*` / `border-e-*` |
| `text-align: left` / `text-align: right` | `text-align: start` / `text-align: end` | `text-start` / `text-end` |
| `left:` / `right:` | `inset-inline-start:` / `inset-inline-end:` | `start-*` / `end-*` |
| `float: left` / `float: right` | `float: inline-start` / `float: inline-end` | `float-start` / `float-end` |

Never use country flags as language icons in UI or terminal output. Language tags represent scripts and locales, not nation-states.
