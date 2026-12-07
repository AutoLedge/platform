// The invoice form's values, rules and messages (SPEC-N23 §5). Shared by the sheet (to show and
// focus errors) and the route actions (to check a submit before it reaches the API).
import type { Schemas } from "@/lib/api";
import { isISODate } from "@/lib/date-ranges";

export type InvoiceFormValues = {
  direction: Schemas["InvoiceDirection"];
  counterparty_name: string;
  invoice_number: string;
  issue_date: string;
  due_date: string;
  currency: string;
  total: string;
  notes: string;
};

export type InvoiceField = keyof InvoiceFormValues;

/** Fields in the order they appear, so the first error is the first one on screen. */
export const FIELD_ORDER: readonly InvoiceField[] = [
  "direction",
  "counterparty_name",
  "invoice_number",
  "issue_date",
  "due_date",
  "currency",
  "total",
  "notes",
];

export type InvoiceFormErrors = Partial<Record<InvoiceField, string>>;

/**
 * What a submit returns from the action. A refusal carries field messages or one message for the
 * form; `saved` means the invoice is saved (or there was nothing to save) and the sheet can close.
 */
export type InvoiceActionData = { errors: InvoiceFormErrors; formError?: string; saved?: true };

export const CURRENCIES = ["CAD", "USD", "EUR", "GBP"] as const;

export const LIMITS = { counterparty_name: 200, invoice_number: 100, notes: 2000 } as const;

export const TOTAL_MESSAGE = "Use at most 2 decimal places. The total must also be more than 0.";
export const DUE_BEFORE_ISSUE_MESSAGE = "Due date can't be before the issue date.";
export const DUPLICATE_MESSAGE = "An invoice with this number already exists for this counterparty and direction.";

export const emptyInvoiceValues: InvoiceFormValues = {
  direction: "payable",
  counterparty_name: "",
  invoice_number: "",
  issue_date: "",
  due_date: "",
  currency: "CAD",
  total: "",
  notes: "",
};

export function valuesFromInvoice(invoice: Schemas["InvoiceDetail"]): InvoiceFormValues {
  return {
    direction: invoice.direction,
    counterparty_name: invoice.counterparty_name,
    invoice_number: invoice.invoice_number,
    issue_date: invoice.issue_date,
    due_date: invoice.due_date ?? "",
    currency: invoice.currency,
    total: invoice.total,
    notes: invoice.notes ?? "",
  };
}

export function readInvoiceForm(form: FormData): InvoiceFormValues {
  const text = (name: InvoiceField) => String(form.get(name) ?? "").trim();
  return {
    direction: text("direction") === "receivable" ? "receivable" : "payable",
    counterparty_name: text("counterparty_name"),
    invoice_number: text("invoice_number"),
    issue_date: text("issue_date"),
    due_date: text("due_date"),
    currency: text("currency").toUpperCase(),
    total: text("total").replace(/,/g, ""),
    notes: text("notes"),
  };
}

export function sameValues(a: InvoiceFormValues, b: InvoiceFormValues) {
  return FIELD_ORDER.every((name) => a[name] === b[name]);
}

/** The same checks the API makes, with the sheet's wording. Values are already trimmed. */
export function validateInvoiceForm(values: InvoiceFormValues): InvoiceFormErrors {
  const errors: InvoiceFormErrors = {};
  const party = values.direction === "receivable" ? "customer" : "vendor";

  if (!values.counterparty_name) errors.counterparty_name = `Enter a ${party} name.`;
  else if (!/[\p{L}\p{N}]/u.test(values.counterparty_name))
    errors.counterparty_name = `The ${party} name needs a letter or a digit.`;
  else if (values.counterparty_name.length > LIMITS.counterparty_name)
    errors.counterparty_name = `Use ${LIMITS.counterparty_name} characters or fewer.`;

  if (!values.invoice_number) errors.invoice_number = "Enter an invoice number.";
  else if (values.invoice_number.length > LIMITS.invoice_number)
    errors.invoice_number = `Use ${LIMITS.invoice_number} characters or fewer.`;

  if (!isISODate(values.issue_date)) errors.issue_date = "Enter the issue date as YYYY-MM-DD.";
  if (values.due_date && !isISODate(values.due_date)) errors.due_date = "Enter the due date as YYYY-MM-DD.";
  else if (values.due_date && isISODate(values.issue_date) && values.due_date < values.issue_date)
    errors.due_date = DUE_BEFORE_ISSUE_MESSAGE;

  if (!/^[A-Z]{3}$/.test(values.currency)) errors.currency = "Choose a currency.";

  // A decimal string, checked as text: never parsed into a float.
  if (!/^\d{1,13}(\.\d{1,2})?$/.test(values.total) || /^0*(\.0*)?$/.test(values.total))
    errors.total = TOTAL_MESSAGE;

  if (values.notes.length > LIMITS.notes) errors.notes = `Use ${LIMITS.notes} characters or fewer.`;
  return errors;
}

/**
 * A date-based number for an invoice the business issues: "INV-20261207-1432" (local time).
 * Only a suggestion the person can edit; a clash comes back as the duplicate-number error.
 * A real per-business sequence needs the API.
 */
export function suggestInvoiceNumber(now = new Date()) {
  const pad = (n: number) => String(n).padStart(2, "0");
  const date = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}`;
  return `INV-${date}-${pad(now.getHours())}${pad(now.getMinutes())}`;
}

/** "0860.380" and "860.38" are the same amount. Compared as text, without floats. */
export function sameDecimal(a: string, b: string) {
  const normalise = (value: string) => {
    const [whole, fraction = ""] = value.split(".");
    return `${whole.replace(/^0+(?=\d)/, "") || "0"}.${fraction.replace(/0+$/, "")}`;
  };
  return normalise(a) === normalise(b);
}

export const INVOICE_FORM_ID = "invoice-form";

/**
 * The sheet's first focus (SPEC-N23 §8): the first field you can change. Direction, or the
 * counterparty when Direction is locked; never the payment summary's link above them.
 */
export function firstInvoiceField(): HTMLElement | null {
  return (
    document
      .getElementById(INVOICE_FORM_ID)
      ?.querySelector<HTMLElement>(
        'button[aria-pressed="true"]:not(:disabled), input:not([type="hidden"]):not(:disabled), select:not(:disabled), textarea:not(:disabled)',
      ) ?? null
  );
}
