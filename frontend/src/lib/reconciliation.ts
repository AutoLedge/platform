import type { Schemas } from "@/lib/api";

export type NeedsAttentionReason = Schemas["NeedsAttentionItem"]["reasons"][number];

const REASON_TEXT: Record<NeedsAttentionReason, string> = {
  transaction_removed: "The bank removed this transaction",
  amount_changed: "The bank changed this transaction so it no longer covers the matched amount",
  currency_changed: "The bank changed this transaction's currency",
  direction_changed: "The bank changed this transaction's direction (money in or out)",
  now_pending: "This transaction is pending again",
};

/** Why a confirmed match needs attention, in plain words. */
export function needsAttentionReasonText(reason: NeedsAttentionReason): string {
  return REASON_TEXT[reason] ?? "The bank changed this transaction";
}

/** "1 match needs attention" / "3 matches need attention". */
export function needsAttentionCountText(count: number): string {
  return count === 1 ? "1 match needs attention" : `${count} matches need attention`;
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
export const RECONCILIATION_VIEWS = ["suggestions", "attention"] as const;
export type ReconciliationView = (typeof RECONCILIATION_VIEWS)[number];

/** The `view` parameter; anything unknown (including the old `invoices`/`transactions`) is `suggestions`. */
export function parseReconciliationView(params: URLSearchParams): ReconciliationView {
  const view = params.get("view");
  return (RECONCILIATION_VIEWS as readonly string[]).includes(view ?? "") ? (view as ReconciliationView) : "suggestions";
}

/** Link to the Reconciliation page on one view (no parameter for the default). */
export function reconciliationPath(businessId: string, view: ReconciliationView = "suggestions"): string {
  return `/b/${businessId}/reconciliation${view === "suggestions" ? "" : `?view=${view}`}`;
}
