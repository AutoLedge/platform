import type { LoaderFunctionArgs } from "react-router";
import type { Schemas } from "@/lib/api";
import { isISODate } from "@/lib/date-ranges";
import { queryClient } from "@/lib/query-client";
import { invoiceQuery } from "@/queries/invoices";
import { accountsQuery } from "@/queries/plaid";
import { reconciliationSummaryQuery } from "@/queries/reconciliation";
import { transactionsQuery, type TransactionFilters } from "@/queries/transactions";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const RECONCILIATION_FILTERS: readonly string[] = [
  "unmatched",
  "partial",
  "matched",
  "no_invoice_needed",
  "pending",
] satisfies Schemas["ReconciliationFilter"][];

/** The filters the URL carries, keeping only values the API accepts. Everything else is ignored. */
export function parseTransactionFilters(params: URLSearchParams): TransactionFilters {
  const filters: TransactionFilters = {};
  const from = params.get("from");
  const to = params.get("to");
  const accountId = params.get("account_id");
  const reconciliation = params.get("reconciliation");
  const q = params.get("q")?.trim().slice(0, 100);
  const invoiceId = params.get("invoice_id");

  if (isISODate(from)) filters.from = from;
  if (isISODate(to)) filters.to = to;
  if (accountId) filters.account_id = accountId;
  // The status tab. The old `pending` parameter (All / Pending / Posted, before N24) is ignored.
  if (reconciliation && RECONCILIATION_FILTERS.includes(reconciliation))
    filters.reconciliation = reconciliation as TransactionFilters["reconciliation"];
  if (q) filters.q = q;
  // Only a UUID: anything else would be a 422 from the API, so it is ignored like other bad values.
  if (invoiceId && UUID.test(invoiceId)) filters.invoice_id = invoiceId.toLowerCase();
  return filters;
}

// `/b/:businessId/transactions`. The business loader above has already checked membership.
// Render-as-you-fetch: the loader STARTS the queries without awaiting them, so the page shows at
// once and its Suspense boundaries show skeletons until the data arrives (cached data shows
// straight away). The page's useSuspense* hooks pick up these same in-flight requests.
export function transactionsLoader({ request, params }: LoaderFunctionArgs) {
  const businessId = params.businessId!;
  const filters = parseTransactionFilters(new URL(request.url).searchParams);
  // The API answers 422 for this; say so on the page instead of asking.
  const invalidRange = Boolean(filters.from && filters.to && filters.from > filters.to);

  void queryClient.prefetchQuery(accountsQuery(businessId));
  void queryClient.prefetchQuery(reconciliationSummaryQuery(businessId)); // the tab counts
  // The invoice chip's label (a 404 just shows "Invoice").
  if (filters.invoice_id) void queryClient.prefetchQuery(invoiceQuery(businessId, filters.invoice_id));
  if (!invalidRange) void queryClient.prefetchInfiniteQuery(transactionsQuery(businessId, filters));
  return { filters, invalidRange };
}
