const currencyFormat = new Intl.NumberFormat('en-CA', { style: 'currency', currency: 'CAD', currencyDisplay: 'narrowSymbol' })
const dateFormat = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric' })

/** "$4,500.00" — always unsigned. */
export function formatCurrency(amount: number) {
  return currencyFormat.format(Math.abs(amount))
}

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
 * The business's own currency. The API has no business currency yet; Transactions assumes CAD too.
 */
export const BUSINESS_CURRENCY = 'CAD'

/**
 * Formats an API decimal string for display only (never for arithmetic). With a currency
 * it's "$1,234.50"; without one, just "1,234.50". `unsigned` drops the sign.
 * With `businessCurrency`, other currencies say which dollar they are: "US$45.00", "€12.00".
 */
export function formatMoney(
  value: string,
  currency: string | null,
  { unsigned = false, businessCurrency }: { unsigned?: boolean; businessCurrency?: string } = {},
) {
  const amount = Number(unsigned ? value.replace(/^[-+]/, '') : value)
  if (currency) {
    const currencyDisplay = businessCurrency && currency !== businessCurrency ? 'symbol' : 'narrowSymbol'
    try {
      return new Intl.NumberFormat('en-CA', { style: 'currency', currency, currencyDisplay }).format(amount)
    } catch {
      // Not a code Intl knows: fall through and show the code beside the number.
      return `${new Intl.NumberFormat('en-CA', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(amount)} ${currency}`
    }
  }
  return new Intl.NumberFormat('en-CA', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(amount)
}

/** An invoice amount in its own currency: "$860.38" in the business currency, "US$45.00" otherwise. */
export function formatInvoiceMoney(value: string, currency: string) {
  return formatMoney(value, currency, { businessCurrency: BUSINESS_CURRENCY })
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
