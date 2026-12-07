import type { LoaderFunctionArgs } from "react-router";
import { isISODate } from "@/lib/date-ranges";
import { queryClient } from "@/lib/query-client";
import { accountsQuery } from "@/queries/plaid";
import { transactionsQuery, type TransactionFilters } from "@/queries/transactions";

/** The filters the URL carries, keeping only values the API accepts. Everything else is ignored. */
export function parseTransactionFilters(params: URLSearchParams): TransactionFilters {
  const filters: TransactionFilters = {};
  const from = params.get("from");
  const to = params.get("to");
  const accountId = params.get("account_id");
  const pending = params.get("pending");
  const q = params.get("q")?.trim().slice(0, 100);

  if (isISODate(from)) filters.from = from;
  if (isISODate(to)) filters.to = to;
  if (accountId) filters.account_id = accountId;
  if (pending === "true" || pending === "false") filters.pending = pending;
  if (q) filters.q = q;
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
  if (!invalidRange) void queryClient.prefetchInfiniteQuery(transactionsQuery(businessId, filters));
  return { filters, invalidRange };
}
