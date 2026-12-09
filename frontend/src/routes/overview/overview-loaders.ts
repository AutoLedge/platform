import type { LoaderFunctionArgs } from "react-router";
import { queryClient } from "@/lib/query-client";
import { reconciliationSummaryQuery } from "@/queries/reconciliation";

// `/b/:businessId` (Overview). Starts the summary (the metric cards and the needs-attention panel)
// without awaiting it; the forecast card loads its own period-driven query.
export function overviewLoader({ params }: LoaderFunctionArgs) {
  void queryClient.prefetchQuery(reconciliationSummaryQuery(params.businessId!));
  return null;
}
