// The currencies the screens offer (onboarding step 1, the invoice form). The API accepts any three
// uppercase letters, so a stored currency outside this list is still shown and kept.

export const SUPPORTED_CURRENCIES = ["CAD", "USD", "EUR", "GBP"] as const;

export type SupportedCurrency = (typeof SUPPORTED_CURRENCIES)[number];

/** Where onboarding step 1 starts a new business, like the API's default. */
export const DEFAULT_BUSINESS_CURRENCY: SupportedCurrency = "CAD";

export const CURRENCY_LABELS: Record<SupportedCurrency, string> = {
  CAD: "CAD, Canadian dollar",
  USD: "USD, US dollar",
  EUR: "EUR, Euro",
  GBP: "GBP, British pound",
};

export function isSupportedCurrency(code: string): code is SupportedCurrency {
  return (SUPPORTED_CURRENCIES as readonly string[]).includes(code);
}

/** The list to choose from: the supported four, plus `current` when it isn't one of them. */
export function currencyOptions(current: string): string[] {
  return isSupportedCurrency(current) || !current ? [...SUPPORTED_CURRENCIES] : [...SUPPORTED_CURRENCIES, current];
}

/** "CAD, Canadian dollar", or just the code for one outside the list. */
export function currencyLabel(code: string) {
  return isSupportedCurrency(code) ? CURRENCY_LABELS[code] : code;
}
