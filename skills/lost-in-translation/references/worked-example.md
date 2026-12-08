# Worked Example: Auditing `polyglot-checkout`

This walkthrough compares the failing `examples/polyglot-checkout/` bundle against the passing `examples/polyglot-checkout/clean_checkout/` bundle.

## 1. Input Inspection (`localcheck demo --verbose`)

```shell
localcheck demo --verbose
```

Key findings surfaced from `examples/polyglot-checkout/`:

- **`en-GB` (`PASS`, 100/100)**: Overrides `checkout.postal_label` (`"Postcode"`) and `checkout.cart_title` (`"Your Trolley"`). The remaining 5 keys resolve cleanly through `fallbackLng: {"en-GB": ["en"]}` with zero errors.
- **`de` (`FAIL`, `LOC-01`, `LOC-03`, `OVF-01`)**:
  - `LOC-01`: Missing `checkout.guarantee`.
  - `LOC-03`: `checkout.greeting` has `{{userName}}` instead of `{{name}}`.
  - `OVF-01`: `checkout.cta` (`"Zahlungspflichtig bestellen"`, 27 chars, est. 212 px) overflows `.checkout-cta` (`width: 110px; overflow: hidden; white-space: nowrap;`).
- **`ar` (`FAIL`, `PLR-01`, `RTL-01`, `RTL-02`)**:
  - `PLR-01`: `checkout.items` has `_zero`, `_one`, `_two`, `_other` but misses required Arabic CLDR forms `_few` and `_many`.
  - `RTL-01`: No `dir="rtl"` or `[dir="rtl"]` handling in `CheckoutCard.tsx` or `styles.css`.
  - `RTL-02`: `styles.css` uses `margin-left: 16px`, `border-left: 4px solid #5576cc`, `text-align: left`, `padding-left: 12px`, and `padding-right: 12px`.
- **`CheckoutCard.tsx` (`FAIL`, `SRC-01`)**:
  - Line 17: `<div className="checkout-banner">Express Shipping Notice</div>`
  - Line 21: `<input id="postal" placeholder="Enter promo code" />`
  - Skipped cleanly: `data-testid="checkout-card"`, `className="checkout-card"`, and `{t("checkout.title")}`.

## 2. Generated Safe Repairs (`localcheck fix`)

`localcheck fix` separates machine-safe CSS repairs (`SAFE_AUTO_DIFF`) from translation changes (`HUMAN_REVIEW_REQUIRED`):

- **Safe CSS diff**: Converts `margin-left` -> `margin-inline-start`, `text-align: left` -> `text-align: start`, relaxes `width: 110px` to `min-width: 110px; width: fit-content;`, and appends `[dir="rtl"]`.
- **Translation stubs**: Generates `checkout.guarantee` for `de.json` and `checkout.items_few` / `checkout.items_many` for `ar.json` prefixed with `[HUMAN_REVIEW_REQUIRED: ...]` so no invented translations enter production.

## 3. Clean Verification (`clean_checkout`)

```shell
localcheck report \
  --locales examples/polyglot-checkout/clean_checkout/locales \
  --source examples/polyglot-checkout/clean_checkout \
  --fail-on-error
```

Output verdict:

```text
Verdict     : [PASS] ALL PASSPORTS STAMPED (100/100)
```

Every locale (`ar`, `de`, `en`, `en-GB`) scores `100/100` (`PASSPORT STAMPED`), and exit code is `0`.
