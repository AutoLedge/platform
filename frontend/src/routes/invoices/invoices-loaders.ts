import type { LoaderFunctionArgs } from "react-router";
import { queryClient } from "@/lib/query-client";
import { counterpartyQuery, invoiceCountsQuery, invoicesQuery, parseInvoiceFilters } from "@/queries/invoices";
import { reconciliationSummaryQuery } from "@/queries/reconciliation";

// `/b/:businessId/invoices` (and its child routes, which keep the list behind the sheet).
// The business loader above has already checked membership. Render-as-you-fetch, as Transactions:
// the loader STARTS the queries without awaiting them, so the page frame shows at once and the
// tab counts and table show skeletons until their data arrives (cached data shows straight away).
export function invoicesLoader({ request, params }: LoaderFunctionArgs) {
  const businessId = params.businessId!;
  const filters = parseInvoiceFilters(new URL(request.url).searchParams);
  // The API answers 422 for this; say so on the page instead of asking.
  const invalidRange = Boolean(filters.from && filters.to && filters.from > filters.to);

  void queryClient.prefetchQuery(reconciliationSummaryQuery(businessId)); // the Outstanding band
  // The filter button's label. A 404 (stale link) is shown as "Unknown counterparty" by the page.
  if (filters.counterparty_id) void queryClient.prefetchQuery(counterpartyQuery(businessId, filters.counterparty_id));
  if (!invalidRange) {
    void queryClient.prefetchInfiniteQuery(invoicesQuery(businessId, filters));
    void queryClient.prefetchQuery(invoiceCountsQuery(businessId, filters)); // the tab counts
  }
  return { filters, invalidRange };
}
