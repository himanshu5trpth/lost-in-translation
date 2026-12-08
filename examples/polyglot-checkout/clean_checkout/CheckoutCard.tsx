import React from "react";

type Props = {
  t: (key: string, vars?: Record<string, string | number>) => string;
  dir: "ltr" | "rtl";
  name: string;
  total: string;
  count: number;
};

export function CheckoutCard({ t, dir, name, total, count }: Props) {
  return (
    <section className="checkout-card" dir={dir} data-testid="checkout-card">
      <h2 className="checkout-title">{t("checkout.title")}</h2>
      <p className="checkout-greeting">
        {t("checkout.greeting", { name, total })}
      </p>
      <div className="checkout-banner">{t("checkout.shipping_notice")}</div>
      <label className="checkout-label" htmlFor="postal">
        {t("checkout.postal_label")}
      </label>
      <input id="postal" placeholder={t("checkout.promo_placeholder")} />
      <p className="checkout-count">{t("checkout.items", { count })}</p>
      <button type="submit" className="checkout-cta">
        {t("checkout.cta")}
      </button>
    </section>
  );
}
