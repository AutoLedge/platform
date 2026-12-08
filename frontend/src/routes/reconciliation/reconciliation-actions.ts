import type { ActionFunctionArgs } from "react-router";
import { ApiError, apiErrorMessage, apiFetch, type Schemas } from "@/lib/api";
import { queryClient } from "@/lib/query-client";
import { invalidateReconciliationData } from "@/queries/invoices";

// Shared reconciliation write logic: match decisions, unmatch and No invoice needed. Every page
// that writes (Transactions, Invoices, Reconciliation) registers reconciliationRouteAction and
// posts JSON through one useFetcher, so the rules below hold everywhere.

export type ReconciliationIntent =
  | {
      intent: "confirm";
      invoice_id: string;
      transaction_id: string;
      /** Decimal string as typed or as the API sent it; never parsed to a number here. */
      amount: string;
      source: Schemas["MatchSource"];
    }
  | { intent: "reject"; invoice_id: string; transaction_id: string; source?: Schemas["MatchSource"] }
  | { intent: "unmatch"; match_id: string }
  | { intent: "mark-no-invoice"; transaction_id: string }
  | { intent: "unmark-no-invoice"; transaction_id: string };

/** Each result echoes the request, so a list can tell which row it belongs to. */
export type ReconciliationActionResult =
  | { ok: true; intent: "confirm" | "reject"; request: ReconciliationIntent; match: Schemas["MatchResponse"] }
  | { ok: true; intent: "unmatch"; request: ReconciliationIntent }
  | {
      ok: true;
      intent: "mark-no-invoice" | "unmark-no-invoice";
      request: ReconciliationIntent;
      transaction: Schemas["TransactionResponse"];
    }
  | { ok: false; intent: ReconciliationIntent["intent"]; request: ReconciliationIntent; status: number; error: string };

/**
 * Shown inline with the server's message: 409 (nothing left to allocate, amounts don't fit, marked
 * No invoice needed, has confirmed matches), 422 (invalid amount or pair) and 404 (the match,
 * invoice or transaction is gone, e.g. changed in another tab). Anything else is re-thrown.
 */
const INLINE_STATUSES = [404, 409, 422];

/** Reads a JSON request body as a ReconciliationIntent, or answers 400 when it isn't one. */
export async function readReconciliationIntent(request: Request): Promise<ReconciliationIntent> {
  const body: unknown = await request.json().catch(() => null);
  const value = (body ?? {}) as Record<string, unknown>;
  const isText = (v: unknown): v is string => typeof v === "string" && v.trim().length > 0;

  switch (value.intent) {
    case "confirm":
      if (!isText(value.invoice_id) || !isText(value.transaction_id) || !isText(value.amount)) break;
      if (value.source !== "suggested" && value.source !== "manual") break;
      return {
        intent: "confirm",
        invoice_id: value.invoice_id,
        transaction_id: value.transaction_id,
        amount: value.amount.trim(),
        source: value.source,
      };
    case "reject":
      if (!isText(value.invoice_id) || !isText(value.transaction_id)) break;
      return {
        intent: "reject",
        invoice_id: value.invoice_id,
        transaction_id: value.transaction_id,
        source: value.source === "suggested" ? "suggested" : "manual",
      };
    case "unmatch":
      if (!isText(value.match_id)) break;
      return { intent: "unmatch", match_id: value.match_id };
    case "mark-no-invoice":
    case "unmark-no-invoice":
      if (!isText(value.transaction_id)) break;
      return { intent: value.intent, transaction_id: value.transaction_id };
  }
  throw new Response("Bad request", { status: 400 });
}

/** The route action for every page that matches: the JSON intent, run for the route's business. */
export async function reconciliationRouteAction({ request, params }: ActionFunctionArgs) {
  const payload = await readReconciliationIntent(request);
  return handleReconciliationIntent(params.businessId!, payload);
}

export async function handleReconciliationIntent(
  businessId: string,
  payload: ReconciliationIntent,
): Promise<ReconciliationActionResult> {
  const base = `/businesses/${encodeURIComponent(businessId)}`;

  try {
    let result: ReconciliationActionResult;
    switch (payload.intent) {
      case "confirm":
      case "reject": {
        const body: Schemas["MatchCreate"] =
          payload.intent === "confirm"
            ? {
                invoice_id: payload.invoice_id,
                transaction_id: payload.transaction_id,
                decision: "confirmed",
                amount: payload.amount,
                source: payload.source,
              }
            : {
                invoice_id: payload.invoice_id,
                transaction_id: payload.transaction_id,
                decision: "rejected",
                source: payload.source ?? "manual",
              };
        const match = await apiFetch<Schemas["MatchResponse"]>(`${base}/reconciliation/matches`, {
          method: "POST",
          json: body,
        });
        result = { ok: true, intent: payload.intent, request: payload, match };
        break;
      }
      case "unmatch": {
        await apiFetch<void>(`${base}/reconciliation/matches/${encodeURIComponent(payload.match_id)}`, {
          method: "DELETE",
        });
        result = { ok: true, intent: "unmatch", request: payload };
        break;
      }
      case "mark-no-invoice":
      case "unmark-no-invoice": {
        const transaction = await apiFetch<Schemas["TransactionResponse"]>(
          `${base}/transactions/${encodeURIComponent(payload.transaction_id)}/no-invoice`,
          { method: payload.intent === "mark-no-invoice" ? "POST" : "DELETE" },
        );
        result = { ok: true, intent: payload.intent, request: payload, transaction };
        break;
      }
    }
    await invalidateReconciliationData(queryClient, businessId);
    return result;
  } catch (error) {
    if (!(error instanceof ApiError) || !INLINE_STATUSES.includes(error.status)) throw error;
    // What the page shows may be out of date (the usual cause of a 404 or a 409): reload it.
    await invalidateReconciliationData(queryClient, businessId);
    return { ok: false, intent: payload.intent, request: payload, status: error.status, error: apiErrorMessage(error) };
  }
}
