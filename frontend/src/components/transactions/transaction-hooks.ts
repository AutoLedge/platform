import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { Schemas } from "@/lib/api";
import { transactionCountsQuery, type TransactionFilters } from "@/queries/transactions";

/** The status tabs' numbers: `counts` is undefined when there are none to show. */
export type TransactionTabCounts = { counts: Schemas["TransactionTabCounts"] | undefined; loading: boolean };

/** Any filter other than the status tab. */
export function transactionFiltersActive(filters: TransactionFilters): boolean {
  return Boolean(filters.q || filters.from || filters.to || filters.account_id || filters.invoice_id);
}

/**
 * The status tabs' counts for the page's filters (the tab itself is ignored). Call it in the route
 * component, which stays mounted across filter changes: the previous numbers then stay on screen
 * while new ones load. Off (no numbers, no skeleton) when `enabled` is false; no numbers on error.
 */
export function useTransactionTabCounts(
  businessId: string,
  filters: TransactionFilters,
  enabled: boolean,
): TransactionTabCounts {
  const { data, isLoading, isError } = useQuery({
    ...transactionCountsQuery(businessId, filters),
    enabled,
    placeholderData: keepPreviousData,
  });
  return { counts: enabled && !isError ? data : undefined, loading: enabled && isLoading };
}
