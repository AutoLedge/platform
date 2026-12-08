import { queryOptions } from "@tanstack/react-query";
import { apiFetch, type Schemas } from "@/lib/api";
import { businessKeys } from "@/queries/businesses";

export const reconciliationKeys = {
  all: (businessId: string) => [...businessKeys.detail(businessId), "reconciliation"] as const,
  summary: (businessId: string) => [...reconciliationKeys.all(businessId), "summary"] as const,
};

/** Invoice and transaction counts for the whole business, and outstanding amounts per currency. */
export const reconciliationSummaryQuery = (businessId: string) =>
  queryOptions({
    queryKey: reconciliationKeys.summary(businessId),
    queryFn: ({ signal }) =>
      apiFetch<Schemas["ReconciliationSummary"]>(
        `/businesses/${encodeURIComponent(businessId)}/reconciliation/summary`,
        { signal },
      ),
  });
