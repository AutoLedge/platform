import type { Schemas } from "@/lib/api";

export type NeedsAttentionReason = Schemas["NeedsAttentionItem"]["reasons"][number];

const REASON_TEXT: Record<NeedsAttentionReason, string> = {
  transaction_removed: "The bank removed this transaction",
  amount_changed: "The bank changed this transaction",
  currency_changed: "The bank changed this transaction's currency",
  direction_changed: "The bank changed this transaction's direction",
  now_pending: "This transaction is pending again",
};

const REASON_DETAIL: Record<NeedsAttentionReason, string> = {
  transaction_removed: "It no longer appears in the bank feed, so the invoice isn't really paid.",
  amount_changed: "It no longer covers the amount you matched.",
  currency_changed: "A payment can only pay an invoice in the same currency.",
  direction_changed: "Money in pays a receivable and money out pays a payable, so this pair no longer fits.",
  now_pending: "A pending transaction can't pay an invoice until it posts.",
};

/** Why a confirmed match needs attention, in plain words (a heading). */
export function needsAttentionReasonText(reason: NeedsAttentionReason): string {
  return REASON_TEXT[reason] ?? "The bank changed this transaction";
}

/** One sentence on what the reason means for the invoice. */
export function needsAttentionReasonDetail(reason: NeedsAttentionReason): string {
  return REASON_DETAIL[reason] ?? "Check the match, and unmatch it if it's no longer right.";
}

/** "1 match needs attention" / "3 matches need attention". */
export function needsAttentionCountText(count: number): string {
  return count === 1 ? "1 match needs attention" : `${count} matches need attention`;
}

/** Plaid's sign: positive is money out of the account, negative is money in. */
export function isOutflow(amount: string): boolean {
  return !amount.trim().startsWith("-");
}

/** True for "0", "0.0000", "-0.00": a decimal string with no non-zero digit (no float parsing). */
export function isZeroAmount(value: string): boolean {
  return /^[-+]?0*(\.0*)?$/.test(value.trim());
}

/** "1650.0000" → "1650.00", "12.3450" → "12.345", "-5" → "5": for pre-filling an amount field. */
export function trimAmount(value: string): string {
  const unsigned = value.trim().replace(/^[-+]/, "");
  const [whole, fraction = ""] = unsigned.split(".");
  const kept = fraction.replace(/0+$/, "").padEnd(2, "0");
  return `${whole || "0"}.${kept}`;
}

/** The Reconciliation page's sections, on the `view` URL parameter. The first is the default. */
export const RECONCILIATION_VIEWS = ["suggestions", "discrepancies", "resolved"] as const;
export type ReconciliationView = (typeof RECONCILIATION_VIEWS)[number];

/**
 * The `view` parameter; the old `attention` (now part of discrepancies) maps to `discrepancies`, and
 * anything else unknown (including the old `invoices`/`transactions`) is `suggestions`.
 */
export function parseReconciliationView(params: URLSearchParams): ReconciliationView {
  const view = params.get("view") === "attention" ? "discrepancies" : params.get("view");
  return (RECONCILIATION_VIEWS as readonly string[]).includes(view ?? "") ? (view as ReconciliationView) : "suggestions";
}

/** Link to the Reconciliation page on one view (no parameter for the default). */
export function reconciliationPath(businessId: string, view: ReconciliationView = "suggestions"): string {
  return `/b/${businessId}/reconciliation${view === "suggestions" ? "" : `?view=${view}`}`;
}

/** The Invoices page on its Unmatched tab: the list of invoices still waiting for a payment. */
export function unmatchedInvoicesPath(businessId: string): string {
  return `/b/${businessId}/invoices?status=unmatched`;
}

/** The Transactions page on its Unmatched tab: bank transactions with no invoice yet. */
export function unmatchedTransactionsPath(businessId: string): string {
  return `/b/${businessId}/transactions?reconciliation=unmatched`;
}

type DiscrepancyKind = Schemas["DiscrepancyResponse"]["kind"];

const KIND_TEXT: Record<DiscrepancyKind, string> = {
  short_paid: "Paid short",
  overpaid: "Paid more than invoiced",
  overdue_unpaid: "Overdue with no payment",
  duplicate_invoice: "Possible duplicate invoice",
  duplicate_payment: "Possible duplicate payment",
  unusual_transaction: "Unusual amount",
};

export function discrepancyKindText(kind: DiscrepancyKind): string {
  return KIND_TEXT[kind] ?? "Discrepancy";
}

/** What the gap amount means for each kind, as a label next to it. */
const GAP_TEXT: Record<DiscrepancyKind, string> = {
  short_paid: "short",
  overpaid: "left over",
  overdue_unpaid: "unpaid",
  duplicate_invoice: "each",
  duplicate_payment: "each",
  unusual_transaction: "from usual",
};

export function discrepancyGapText(kind: DiscrepancyKind): string {
  return GAP_TEXT[kind] ?? "";
}

export const RESOLUTION_ACTION_TEXT: Record<Schemas["ResolutionAction"], { label: string; help: string }> = {
  write_off: { label: "Write off the difference", help: "Close the invoice: the gap was a fee or a discount." },
  credit: { label: "Keep as a credit", help: "The extra stays with the counterparty for a later invoice." },
  not_duplicate: { label: "Not a duplicate", help: "Both are real and should stay." },
  paid_outside: { label: "Paid outside the bank", help: "Close the invoice: it was paid in cash or another account." },
  expected: { label: "Expected", help: "The amount is right; stop flagging it." },
  dismiss: { label: "Dismiss", help: "Hide it without changing anything. Say why." },
};
