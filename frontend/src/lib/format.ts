const dateFormat = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric' })

/** "Oct 20, 2026" */
export function formatDate(date: Date) {
  return dateFormat.format(date)
}

const shortDateFormat = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric' })

/** "Oct 20" this year, "Oct 20, 2025" otherwise. */
export function formatShortDate(date: Date, today = new Date()) {
  return date.getFullYear() === today.getFullYear() ? shortDateFormat.format(date) : dateFormat.format(date)
}

const dateTimeFormat = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeStyle: 'short' })

/** "Nov 15, 2026, 10:42 AM" from an ISO timestamp. */
export function formatDateTime(value: string) {
  return dateTimeFormat.format(new Date(value))
}

/**
 * The locale money is written in follows the business currency, so its own currency is the plain
 * symbol: en-CA writes CAD as "$" and USD as "US$", en-US the other way round. Any other business
 * currency uses international English (en-001), where no dollar is plain ("US$", "CA$", "A$").
 * Without a business currency, and for number-only output, it's en-CA.
 */
const MONEY_LOCALE: Record<string, string> = { CAD: 'en-CA', USD: 'en-US', GBP: 'en-GB', EUR: 'en-IE' }
const OTHER_BUSINESS_LOCALE = 'en-001'

/**
 * Formats an API decimal string for display only (never for arithmetic). With a currency
 * it's "$1,234.50"; without one, just "1,234.50". `unsigned` drops the sign.
 * With `businessCurrency`, the business's own currency is plain ("$1,234.50") and others say which
 * they are: "US$45.00", "CA$12.00", "€12.00".
 */
export function formatMoney(
  value: string,
  currency: string | null,
  { unsigned = false, businessCurrency }: { unsigned?: boolean; businessCurrency?: string } = {},
) {
  const amount = Number(unsigned ? value.replace(/^[-+]/, '') : value)
  if (currency) {
    const currencyDisplay = businessCurrency && currency !== businessCurrency ? 'symbol' : 'narrowSymbol'
    const locale = businessCurrency ? (MONEY_LOCALE[businessCurrency] ?? OTHER_BUSINESS_LOCALE) : 'en-CA'
    try {
      return new Intl.NumberFormat(locale, { style: 'currency', currency, currencyDisplay }).format(amount)
    } catch {
      // Not a code Intl knows: fall through and show the code beside the number.
      return `${new Intl.NumberFormat('en-CA', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(amount)} ${currency}`
    }
  }
  return new Intl.NumberFormat('en-CA', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(amount)
}

/**
 * "$60K", "€8K": a short axis label in the business currency, no decimals. For chart ticks only
 * (the numbers are the chart's own, never an API amount).
 */
export function formatCompactMoney(value: number, businessCurrency: string) {
  const locale = MONEY_LOCALE[businessCurrency] ?? OTHER_BUSINESS_LOCALE
  try {
    return new Intl.NumberFormat(locale, {
      style: 'currency',
      currency: businessCurrency,
      currencyDisplay: 'narrowSymbol',
      notation: 'compact',
      maximumFractionDigits: 0,
    }).format(value)
  } catch {
    return new Intl.NumberFormat(locale, { notation: 'compact', maximumFractionDigits: 0 }).format(value)
  }
}

/**
 * The symbol `formatMoney` writes for `currency` ("$", "US$", "€"), for an amount field's prefix.
 * Display only; falls back to the code.
 */
export function currencySymbol(currency: string, businessCurrency: string) {
  const currencyDisplay = currency !== businessCurrency ? 'symbol' : 'narrowSymbol'
  const locale = MONEY_LOCALE[businessCurrency] ?? OTHER_BUSINESS_LOCALE
  try {
    const parts = new Intl.NumberFormat(locale, { style: 'currency', currency, currencyDisplay }).formatToParts(0)
    return parts.find((part) => part.type === 'currency')?.value ?? currency
  } catch {
    return currency
  }
}

/** An invoice amount in its own currency: "$860.38" in the business currency, "US$45.00" otherwise. */
export function formatInvoiceMoney(value: string, currency: string, businessCurrency: string) {
  return formatMoney(value, currency, { businessCurrency })
}

/** "Chequing ••4821", or just the name when there is no mask. */
export function formatAccount(name: string, mask: string | null) {
  return mask ? `${name} ••${mask}` : name
}

/** "•••• 1234", or "" when there is no mask. */
export function formatMask(mask: string | null) {
  return mask ? `•••• ${mask}` : ''
}

/**
 * Parses "2026-10-20" or "2026-10-20T10:42" as a LOCAL date. `new Date("2026-10-20")`
 * would be read as UTC midnight and show the previous day in North American time zones.
 */
export function parseLocalDate(value: string) {
  const [datePart, timePart = '00:00'] = value.split('T')
  const [year, month, day] = datePart.split('-').map(Number)
  const [hours, minutes] = timePart.split(':').map(Number)
  return new Date(year, month - 1, day, hours, minutes)
}

/** "18 KB", "7.2 MB" (1 KB = 1024 bytes, as the 5 MB limit is counted). */
export function formatFileSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1).replace(/\.0$/, '')} MB`
}
