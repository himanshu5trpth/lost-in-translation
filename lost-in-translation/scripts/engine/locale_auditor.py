"""Zero-dependency i18next JSON/YAML locale auditor with fallbackLng, placeholders, and CLDR plurals."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from .models import FAIL, NOT_RUN, PASS, WARNING, LocaleFinding, LocaleScorecard

RTL_LANGUAGES = frozenset({"ar", "arc", "dv", "fa", "ha", "he", "iw", "khw", "ks", "ku", "ps", "sd", "ur", "yi"})

# CLDR cardinal plural categories by primary language subtag.
CLDR_CARDINAL_CATEGORIES: dict[str, tuple[str, ...]] = {
    "ar": ("zero", "one", "two", "few", "many", "other"),
    "bg": ("one", "other"),
    "bn": ("one", "other"),
    "ca": ("one", "many", "other"),
    "cs": ("one", "few", "many", "other"),
    "da": ("one", "other"),
    "de": ("one", "other"),
    "el": ("one", "other"),
    "en": ("one", "other"),
    "es": ("one", "many", "other"),
    "et": ("one", "other"),
    "fa": ("one", "other"),
    "fi": ("one", "other"),
    "fr": ("one", "many", "other"),
    "he": ("one", "two", "many", "other"),
    "hi": ("one", "other"),
    "hu": ("one", "other"),
    "id": ("other",),
    "it": ("one", "many", "other"),
    "ja": ("other",),
    "ko": ("other",),
    "ms": ("other",),
    "nb": ("one", "other"),
    "nl": ("one", "other"),
    "no": ("one", "other"),
    "pl": ("one", "few", "many", "other"),
    "pt": ("one", "many", "other"),
    "ro": ("one", "few", "other"),
    "ru": ("one", "few", "many", "other"),
    "sk": ("one", "few", "many", "other"),
    "sv": ("one", "other"),
    "th": ("other",),
    "tr": ("one", "other"),
    "uk": ("one", "few", "many", "other"),
    "ur": ("one", "other"),
    "vi": ("other",),
    "zh": ("other",),
}

# CLDR ordinal categories (CLDR 49, common/supplemental/ordinals.xml).
# Unknown languages still require the mandatory other fallback.
CLDR_ORDINAL_CATEGORIES: dict[str, tuple[str, ...]] = {
    "bg": ("one", "two", "few", "other"),
    "bn": ("one", "two", "few", "many", "other"),
    "ca": ("one", "two", "few", "other"),
    "en": ("one", "two", "few", "other"),
    "es": ("one", "other"),
    "fr": ("one", "other"),
    "hi": ("one", "two", "few", "many", "other"),
    "hu": ("one", "other"),
    "it": ("many", "other"),
    "ms": ("one", "other"),
    "ro": ("one", "other"),
    "sv": ("one", "other"),
    "uk": ("few", "other"),
    "vi": ("one", "other"),
}

PLURAL_SUFFIXES = ("zero", "one", "two", "few", "many", "other")
PLURAL_SUFFIX_RE = re.compile(r"^(?P<stem>.+)_(?P<cat>zero|one|two|few|many|other)$")
I18NEXT_VAR_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)(?:\s*,[^}]+)?\s*\}\}")
ICU_OPEN_RE = re.compile(r"\{([a-zA-Z0-9_.-]+)\s*,\s*(plural|select|selectordinal)\s*,")
SINGLE_BRACE_VAR_RE = re.compile(r"(?<!\{)\{([a-zA-Z0-9_.-]+)(?:\s*,\s*(?:number|date|time)[^}]*)?\}(?!\})")
PRINTF_VAR_RE = re.compile(r"%(?:\(([a-zA-Z0-9_]+)\))?[-+#0 ]*\d*(?:\.\d+)?[sdifuxXo]")
DOLLAR_T_RE = re.compile(r"\$t\(([^)]+)\)")


def primary_lang(locale: str) -> str:
    return re.split(r"[-_]", locale.strip())[0].lower()


def is_rtl_locale(locale: str) -> bool:
    return primary_lang(locale) in RTL_LANGUAGES


def cldr_categories_for(locale: str) -> tuple[str, ...]:
    return CLDR_CARDINAL_CATEGORIES.get(primary_lang(locale), ("one", "other"))


def _strip_yaml_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx]
    return line


def _parse_yaml_scalar(raw: str) -> str:
    val = raw.strip()
    if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
        inner = val[1:-1]
        return (
            inner.replace('\\"', '"')
            .replace("\\n", "\n")
            .replace("\\t", "\t")
            .replace("\\\\", "\\")
        )
    if len(val) >= 2 and val[0] == "'" and val[-1] == "'":
        return val[1:-1].replace("''", "'")
    return val


def parse_simple_yaml(text: str) -> dict[str, Any]:
    """Parse indentation-based YAML mappings into nested Python dicts using stdlib only."""
    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, root)]

    for raw_line in text.splitlines():
        cleaned = _strip_yaml_comment(raw_line)
        if not cleaned.strip():
            continue
        if cleaned.strip() in ("---", "..."):
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        stripped = cleaned.lstrip(" ")
        if ":" not in stripped:
            continue

        # Split on first colon followed by space or end-of-line
        key_part = ""
        val_part = ""
        in_s = False
        in_d = False
        found = False
        for i, ch in enumerate(stripped):
            if ch == "'" and not in_d:
                in_s = not in_s
            elif ch == '"' and not in_s:
                in_d = not in_d
            elif ch == ":" and not in_s and not in_d:
                if i + 1 == len(stripped) or stripped[i + 1].isspace():
                    key_part = stripped[:i].strip()
                    val_part = stripped[i + 1 :].strip()
                    found = True
                    break
        if not found:
            continue

        key = _parse_yaml_scalar(key_part)
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        current = stack[-1][1]

        if not val_part:
            child: dict[str, Any] = {}
            current[key] = child
            stack.append((indent, child))
        else:
            current[key] = _parse_yaml_scalar(val_part)

    return root


def flatten_locale_dict(data: dict[str, Any], prefix: str = "") -> dict[str, str]:
    """Flatten nested JSON/YAML locale objects into dot-separated string keys."""
    flat: dict[str, str] = {}
    for k, v in data.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            flat.update(flatten_locale_dict(v, key))
        elif isinstance(v, list):
            flat[key] = " ".join(str(x) for x in v)
        elif v is None:
            flat[key] = ""
        else:
            flat[key] = str(v)
    return flat


def load_locale_file(path: Path) -> dict[str, str]:
    """Load a single JSON or YAML locale file into flattened key -> string."""
    raw = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    if suffix == ".json":
        data = json.loads(raw)
    elif suffix in (".yaml", ".yml"):
        data = parse_simple_yaml(raw)
    else:
        raise ValueError(f"Unsupported locale file extension: {path}")
    if not isinstance(data, dict):
        raise ValueError(f"Locale file root must be an object/mapping: {path}")
    return flatten_locale_dict(data)


def discover_locales(locales_dir: Path) -> dict[str, tuple[Path, dict[str, str]]]:
    """Discover flat (`en.json`, `de.yaml`) or namespace (`en/common.json`) locale bundles."""
    if not locales_dir.exists():
        raise FileNotFoundError(f"Locales directory not found: {locales_dir}")

    bundles: dict[str, tuple[Path, dict[str, str]]] = {}
    for entry in sorted(locales_dir.iterdir()):
        if entry.is_file() and entry.suffix.lower() in (".json", ".yaml", ".yml"):
            locale = entry.stem
            bundles[locale] = (entry, load_locale_file(entry))
        elif entry.is_dir():
            merged: dict[str, str] = {}
            rep_file: Path | None = None
            for ns_file in sorted(entry.iterdir()):
                if ns_file.is_file() and ns_file.suffix.lower() in (".json", ".yaml", ".yml"):
                    if rep_file is None:
                        rep_file = ns_file
                    ns_flat = load_locale_file(ns_file)
                    if ns_file.stem in ("translation", "common", "messages"):
                        merged.update(ns_flat)
                    else:
                        for k, val in ns_flat.items():
                            merged[f"{ns_file.stem}:{k}"] = val
            if rep_file is not None:
                bundles[entry.name] = (rep_file, merged)
    return bundles


def parse_fallback_lng(
    spec: str | list[str] | dict[str, Any] | None,
    available_locales: list[str],
    base_lng: str,
) -> dict[str, list[str]]:
    """Normalize `--fallback-lng` string/list/dict into `{locale: [fallback_chain...]}`.

    Special value `"none"` disables automatic regional fallback.
    When `spec` is omitted, regional variants (`xx-YY`) automatically fall back to `xx` if present.
    """
    chain_map: dict[str, list[str]] = {}
    avail_set = set(available_locales)

    def _add_regional_defaults() -> None:
        for loc in available_locales:
            parent = primary_lang(loc)
            if loc != parent and parent in avail_set:
                chain_map.setdefault(loc, [])
                if parent not in chain_map[loc]:
                    chain_map[loc].append(parent)
            elif loc != base_lng and primary_lang(loc) == primary_lang(base_lng) and base_lng in avail_set:
                chain_map.setdefault(loc, [])
                if base_lng not in chain_map[loc]:
                    chain_map[loc].append(base_lng)

    if spec is None:
        _add_regional_defaults()
        return chain_map

    if isinstance(spec, str):
        cleaned = spec.strip()
        if not cleaned or cleaned.lower() == "none":
            return {}
        if cleaned.startswith("{"):
            spec = json.loads(cleaned)
        elif "=" in cleaned:
            for item in cleaned.split(","):
                item = item.strip()
                if "=" in item:
                    k, v = item.split("=", 1)
                    chain_map[k.strip()] = [x.strip() for x in v.split(">") if x.strip()]
                elif item:
                    chain_map.setdefault("default", []).append(item)
            return chain_map
        else:
            chain_map["default"] = [x.strip() for x in cleaned.split(",") if x.strip()]
            _add_regional_defaults()
            return chain_map

    if isinstance(spec, list):
        chain_map["default"] = [str(x).strip() for x in spec if str(x).strip()]
        _add_regional_defaults()
        return chain_map

    if isinstance(spec, dict):
        for k, v in spec.items():
            if isinstance(v, list):
                chain_map[str(k)] = [str(x).strip() for x in v if str(x).strip()]
            elif isinstance(v, str):
                chain_map[str(k)] = [v.strip()] if v.strip() else []
        return chain_map

    return chain_map


def _effective_fallback_targets(locale: str, fallback_map: dict[str, list[str]]) -> list[str]:
    targets: list[str] = []
    if locale in fallback_map:
        for t in fallback_map[locale]:
            if t not in targets and t != locale:
                targets.append(t)
    # Only apply `"default"` fallback automatically when it shares the same primary language
    # (e.g. `en-GB` -> `en`). Cross-language fallback (`de` -> `en`) masks missing translations
    # unless explicitly mapped for `de`.
    for t in fallback_map.get("default", []):
        if t != locale and primary_lang(t) == primary_lang(locale) and t not in targets:
            targets.append(t)
    return targets


def extract_placeholders(text: str) -> list[str]:
    """Extract normalized interpolation placeholders from an i18next/ICU/printf string."""
    found: list[str] = []
    seen: set[str] = set()

    def _add(tok: str) -> None:
        if tok not in seen:
            seen.add(tok)
            found.append(tok)

    for m in I18NEXT_VAR_RE.finditer(text):
        _add(f"{{{{{m.group(1)}}}}}")

    # Remove {{...}} before scanning single-brace ICU tokens
    stripped = I18NEXT_VAR_RE.sub("", text)
    for m in ICU_OPEN_RE.finditer(stripped):
        _add(f"{{{m.group(1)}}}")
    # Remove nested ICU plural/select bodies to avoid false positives on branch text
    cleaned_icu = _strip_icu_bodies(stripped)
    for m in SINGLE_BRACE_VAR_RE.finditer(cleaned_icu):
        _add(f"{{{m.group(1)}}}")

    for idx, m in enumerate(PRINTF_VAR_RE.finditer(stripped), start=1):
        named = m.group(1)
        _add(f"%({named})" if named else f"%arg{idx}")

    for m in DOLLAR_T_RE.finditer(text):
        _add(f"$t({m.group(1).strip()})")

    return found


def _strip_icu_bodies(text: str) -> str:
    """Replace `{var, plural|select|selectordinal, ...}` with `{var}` so inner branch `{...}` isn't misread."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        m = ICU_OPEN_RE.match(text, i)
        if m:
            var_name = m.group(1)
            depth = 0
            j = i
            while j < n:
                if text[j] == "{":
                    depth += 1
                elif text[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            out.append(f"{{{var_name}}}")
            i = j + 1
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def extract_icu_branches(text: str) -> list[tuple[str, str, set[str]]]:
    """Return each ICU variable, block kind and its direct branch selectors."""
    results: list[tuple[str, str, set[str]]] = []
    for m in ICU_OPEN_RE.finditer(text):
        var_name, kind = m.groups()
        depth = 1
        j = m.end()
        cats: set[str] = set()
        selector = (
            r"\s*([^\s{},]+)\s*\{" if kind == "select"
            else r"\s*(=\d+|zero|one|two|few|many|other)\s*\{"
        )
        while j < len(text) and depth > 0:
            if depth == 1:
                cat_m = re.match(selector, text[j:])
                if cat_m:
                    cats.add(cat_m.group(1))
                    j += cat_m.end() - 1
                    continue
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
            j += 1
        results.append((var_name, kind, cats))
    return results


def extract_icu_plural_categories(text: str) -> list[tuple[str, set[str]]]:
    """Keep the existing cardinal-only extractor API."""
    return [(var, cats) for var, kind, cats in extract_icu_branches(text) if kind == "plural"]


def _missing_icu_branches(text: str, locale: str) -> list[tuple[str, str, list[str]]]:
    missing = []
    for var, kind, cats in extract_icu_branches(text):
        if kind == "select":
            required = {"other"}
        elif kind == "selectordinal":
            required = set(CLDR_ORDINAL_CATEGORIES.get(primary_lang(locale), ("other",)))
        else:
            required = set(cldr_categories_for(locale))
        absent = sorted(required - cats)
        if absent:
            missing.append((var, kind, absent))
    return missing


def _split_plural_keys(flat: dict[str, str]) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    """Separate normal keys from i18next `_zero/_one/_two/_few/_many/_other` plural stem groups."""
    normals: dict[str, str] = {}
    plurals: dict[str, dict[str, str]] = {}
    for k, v in flat.items():
        m = PLURAL_SUFFIX_RE.match(k)
        if m:
            plurals.setdefault(m.group("stem"), {})[m.group("cat")] = v
        else:
            normals[k] = v
    return normals, plurals


def detect_i18next_cli() -> dict[str, Any]:
    """Detect optional local `i18next-cli` installation without network access."""
    exe = shutil.which("i18next-cli") or shutil.which("i18next")
    return {
        "installed": bool(exe),
        "executable": exe or None,
        "status": PASS if exe else NOT_RUN,
        "note": "Optional i18next-cli detected" if exe else "Not installed (zero-dependency Python parser active)",
    }


def _stamp_for_scorecard(sc: LocaleScorecard) -> tuple[str, str]:
    if sc.missing_keys == 0 and sc.placeholder_mismatches == 0 and sc.plural_issues == 0 and sc.rtl_issues == 0 and sc.overflow_risks == 0:
        if sc.orphan_keys == 0:
            return "PASSPORT STAMPED", "Papers in order. Next traveler, please."
        return "STAMPED WITH NOTE", f"Clear border, though {sc.orphan_keys} orphan key(s) wandered in."
    if sc.missing_keys > 0 or sc.placeholder_mismatches > 0 or sc.plural_issues > 0:
        return "DETAINED AT BORDER", "Forged placeholders or missing CLDR papers. Step out of the queue."
    return "SECONDARY INSPECTION", "Language passes, but layout or RTL inspectors pulled the suitcase."


def audit_locales(
    locales_dir: Path,
    *,
    base_lng: str = "en",
    fallback_spec: str | list[str] | dict[str, Any] | None = None,
    check_keys: bool = True,
    check_plurals: bool = True,
) -> tuple[dict[str, tuple[Path, dict[str, str]]], dict[str, list[str]], list[LocaleScorecard], list[LocaleFinding]]:
    """Audit all locale files under `locales_dir` for keys, fallbacks, placeholders, and CLDR plurals."""
    bundles = discover_locales(locales_dir)
    if base_lng not in bundles:
        raise ValueError(f"Base locale '{base_lng}' not found in {locales_dir}. Available: {sorted(bundles)}")

    available = sorted(bundles.keys())
    fallback_map = parse_fallback_lng(fallback_spec, available, base_lng)

    _, base_flat = bundles[base_lng]
    base_normals, base_plurals = _split_plural_keys(base_flat)
    total_base_units = len(base_normals) + len(base_plurals)

    scorecards: list[LocaleScorecard] = []
    findings: list[LocaleFinding] = []

    for loc in available:
        loc_path, loc_flat = bundles[loc]
        loc_normals, loc_plurals = _split_plural_keys(loc_flat)
        fb_targets = _effective_fallback_targets(loc, fallback_map)

        sc = LocaleScorecard(
            locale=loc,
            file_path=str(loc_path),
            total_base_keys=total_base_units,
            is_rtl=is_rtl_locale(loc),
        )

        if loc == base_lng:
            sc.translated_keys = total_base_units
            # Still validate ICU plurals inside base locale if check_plurals is enabled
            if check_plurals:
                for k, val in loc_flat.items():
                    for var_name, kind, missing_icu in _missing_icu_branches(val, loc):
                        if missing_icu:
                            sc.plural_issues += 1
                            findings.append(
                                LocaleFinding(
                                    rule_id="PLR-02",
                                    category="plural",
                                    status=FAIL,
                                    locale=loc,
                                    file_path=str(loc_path),
                                    key=k,
                                    message=f"ICU {kind} '{var_name}' in '{k}' is missing CLDR forms for '{loc}': {', '.join(missing_icu)}",
                                    evidence=val,
                                    fix_hint=f"Add ICU {kind} branches for: {', '.join(missing_icu)}",
                                )
                            )
            sc.stamp, sc.quip = _stamp_for_scorecard(sc)
            scorecards.append(sc)
            continue

        # 1. Normal keys: missing, fallback-resolved, placeholder sync
        if check_keys:
            for k, base_val in base_normals.items():
                if k in loc_normals:
                    sc.translated_keys += 1
                    base_ph = extract_placeholders(base_val)
                    loc_ph = extract_placeholders(loc_normals[k])
                    if sorted(base_ph) != sorted(loc_ph):
                        sc.placeholder_mismatches += 1
                        findings.append(
                            LocaleFinding(
                                rule_id="LOC-03",
                                category="placeholder",
                                status=FAIL,
                                locale=loc,
                                file_path=str(loc_path),
                                key=k,
                                message=(
                                    f"Placeholder mismatch in '{loc}' for key '{k}': "
                                    f"expected {base_ph or 'none'}, got {loc_ph or 'none'}."
                                ),
                                evidence=f"{base_lng}: {base_val!r} | {loc}: {loc_normals[k]!r}",
                                fix_hint=f"Restore exact interpolation variables {base_ph} in '{loc}'.",
                                human_review_required=True,
                            )
                        )
                else:
                    # Check fallback chain
                    resolved_from = None
                    for fb in fb_targets:
                        if fb in bundles and k in bundles[fb][1]:
                            resolved_from = fb
                            break
                    if resolved_from:
                        sc.fallback_resolved_keys += 1
                    else:
                        sc.missing_keys += 1
                        hint_fb = ""
                        if "default" in fallback_map and fallback_map["default"]:
                            hint_fb = f" (cross-language fallbackLng={fallback_map['default']} would leak untranslated text)"
                        findings.append(
                            LocaleFinding(
                                rule_id="LOC-01",
                                category="keys",
                                status=FAIL,
                                locale=loc,
                                file_path=str(loc_path),
                                key=k,
                                message=f"Missing translation key '{k}' in '{loc}'{hint_fb}.",
                                evidence=f"Base ({base_lng}) value: {base_val!r}",
                                fix_hint=f"Add '{k}' to {loc_path.name} translated from {base_lng}.",
                                human_review_required=True,
                            )
                        )

            # Orphan keys
            for k in loc_normals:
                if k not in base_normals:
                    sc.orphan_keys += 1
                    findings.append(
                        LocaleFinding(
                            rule_id="LOC-02",
                            category="keys",
                            status=WARNING,
                            locale=loc,
                            file_path=str(loc_path),
                            key=k,
                            message=f"Orphan key '{k}' in '{loc}' has no matching entry in '{base_lng}'.",
                            evidence=f"{loc} value: {loc_normals[k]!r}",
                            fix_hint=f"Remove unused key '{k}' or promote it to '{base_lng}'.",
                        )
                    )
            for stem in loc_plurals:
                if stem not in base_plurals:
                    sc.orphan_keys += 1
                    findings.append(
                        LocaleFinding(
                            rule_id="LOC-02",
                            category="keys",
                            status=WARNING,
                            locale=loc,
                            file_path=str(loc_path),
                            key=stem,
                            message=f"Orphan plural stem '{stem}_*' in '{loc}' has no matching stem in '{base_lng}'.",
                            evidence=f"Categories present: {sorted(loc_plurals[stem].keys())}",
                            fix_hint=f"Remove unused plural keys '{stem}_*' or add them to '{base_lng}'.",
                        )
                    )

        # 2. CLDR Plural stems & ICU plurals
        req_cats = cldr_categories_for(loc)
        for stem, base_forms in base_plurals.items():
            target_forms = loc_plurals.get(stem, {})
            if not target_forms:
                # Check if fallback chain satisfies the plural stem (only valid when fallback exists)
                fb_resolved = False
                for fb in fb_targets:
                    _, fb_flat = bundles[fb]
                    _, fb_plurals = _split_plural_keys(fb_flat)
                    if stem in fb_plurals:
                        fb_resolved = True
                        break
                if fb_resolved:
                    sc.fallback_resolved_keys += 1
                    continue
                if check_keys or check_plurals:
                    sc.missing_keys += 1
                    findings.append(
                        LocaleFinding(
                            rule_id="LOC-01",
                            category="plural" if check_plurals else "keys",
                            status=FAIL,
                            locale=loc,
                            file_path=str(loc_path),
                            key=stem,
                            message=f"Missing entire plural stem '{stem}_*' in '{loc}' (requires CLDR forms: {', '.join(req_cats)}).",
                            evidence=f"Base forms: {sorted(base_forms.keys())}",
                            fix_hint=f"Add {', '.join(f'{stem}_{c}' for c in req_cats)} to {loc_path.name}.",
                            human_review_required=True,
                        )
                    )
                continue

            sc.translated_keys += 1
            if check_plurals:
                missing_cats = [c for c in req_cats if c not in target_forms]
                if missing_cats:
                    sc.plural_issues += 1
                    findings.append(
                        LocaleFinding(
                            rule_id="PLR-01",
                            category="plural",
                            status=FAIL,
                            locale=loc,
                            file_path=str(loc_path),
                            key=stem,
                            message=(
                                f"Incomplete CLDR plural forms for '{stem}' in '{loc}': "
                                f"missing {', '.join(f'_{c}' for c in missing_cats)} "
                                f"(required for '{primary_lang(loc)}': {', '.join(req_cats)})."
                            ),
                            evidence=f"Present: {sorted(target_forms.keys())}",
                            fix_hint=f"Add {', '.join(f'{stem}_{c}' for c in missing_cats)} in {loc_path.name}.",
                            human_review_required=True,
                        )
                    )

                extra_cats = [c for c in target_forms if c not in req_cats]
                if extra_cats:
                    findings.append(
                        LocaleFinding(
                            rule_id="PLR-03",
                            category="plural",
                            status=WARNING,
                            locale=loc,
                            file_path=str(loc_path),
                            key=stem,
                            message=(
                                f"Unused CLDR plural suffix(es) for '{stem}' in '{loc}': "
                                f"{', '.join(f'_{c}' for c in extra_cats)} (CLDR '{primary_lang(loc)}' only uses {', '.join(req_cats)})."
                            ),
                            evidence=f"Present: {sorted(target_forms.keys())}",
                            fix_hint=f"Keep only {', '.join(f'{stem}_{c}' for c in req_cats)}.",
                        )
                    )

            # Check placeholders inside plural forms against base `_other` (or first base form)
            if check_keys:
                ref_base_str = base_forms.get("other") or next(iter(base_forms.values()))
                base_ph = extract_placeholders(ref_base_str)
                for cat, form_val in target_forms.items():
                    form_ph = extract_placeholders(form_val)
                    # Allow `_zero` or `_one` to omit `{{count}}` if it uses literal "No items"/"One item",
                    # UNLESS it introduces an unknown/typo variable not in base_ph.
                    unknown_vars = set(form_ph) - set(base_ph)
                    missing_in_other = (set(base_ph) - set(form_ph)) if cat in ("other", "few", "many") else set()
                    if unknown_vars or missing_in_other:
                        sc.placeholder_mismatches += 1
                        findings.append(
                            LocaleFinding(
                                rule_id="LOC-03",
                                category="placeholder",
                                status=FAIL,
                                locale=loc,
                                file_path=str(loc_path),
                                key=f"{stem}_{cat}",
                                message=(
                                    f"Placeholder mismatch in '{loc}' for plural key '{stem}_{cat}': "
                                    f"expected {base_ph or 'none'}, got {form_ph or 'none'}."
                                ),
                                evidence=f"{base_lng}: {ref_base_str!r} | {loc}: {form_val!r}",
                                fix_hint=f"Sync interpolation tokens with {base_ph}.",
                                human_review_required=True,
                            )
                        )

        # ICU plural blocks in normal strings
        if check_plurals:
            for k, val in loc_normals.items():
                for var_name, kind, missing_icu in _missing_icu_branches(val, loc):
                    if missing_icu:
                        sc.plural_issues += 1
                        findings.append(
                            LocaleFinding(
                                rule_id="PLR-02",
                                category="plural",
                                status=FAIL,
                                locale=loc,
                                file_path=str(loc_path),
                                key=k,
                                message=(
                                    f"ICU {kind} '{var_name}' in '{k}' ({loc}) missing CLDR categories: "
                                    f"{', '.join(missing_icu)}."
                                ),
                                evidence=val,
                                fix_hint=f"Add ICU branches for: {', '.join(missing_icu)}.",
                                human_review_required=True,
                            )
                        )

        # Score calculation
        penalty = (
            sc.missing_keys * 15
            + sc.placeholder_mismatches * 20
            + sc.plural_issues * 18
            + sc.orphan_keys * 3
        )
        sc.score = max(0, 100 - penalty)
        if sc.missing_keys > 0 or sc.placeholder_mismatches > 0 or sc.plural_issues > 0:
            sc.status = FAIL
        elif sc.orphan_keys > 0:
            sc.status = WARNING
        else:
            sc.status = PASS
        sc.stamp, sc.quip = _stamp_for_scorecard(sc)
        scorecards.append(sc)

    return bundles, fallback_map, scorecards, findings
