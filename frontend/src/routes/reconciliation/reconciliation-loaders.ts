import type { LoaderFunctionArgs } from "react-router";
import { queryClient } from "@/lib/query-client";
import { parseReconciliationView } from "@/lib/reconciliation";
import {
  discrepanciesQuery,
  discrepancyResolutionsQuery,
  needsAttentionQuery,
  reconciliationSummaryQuery,
  suggestionsQuery,
} from "@/queries/reconciliation";

// `/b/:businessId/reconciliation`. Render-as-you-fetch: the summary (tiles, tab counts, aside) and
// the active view's list start here without being awaited; the page shows each part's own
// skeleton until its data arrives, so a slow list never holds back the counts.
export function reconciliationLoader({ request, params }: LoaderFunctionArgs) {
  const businessId = params.businessId!;
  const view = parseReconciliationView(new URL(request.url).searchParams);

  void queryClient.prefetchQuery(reconciliationSummaryQuery(businessId));
  if (view === "discrepancies") {
    void queryClient.prefetchQuery(discrepanciesQuery(businessId));
    void queryClient.prefetchQuery(needsAttentionQuery(businessId));
  } else if (view === "resolved") void queryClient.prefetchQuery(discrepancyResolutionsQuery(businessId));
  else void queryClient.prefetchInfiniteQuery(suggestionsQuery(businessId));
  return { view };
}
