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
