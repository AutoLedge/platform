import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { Schemas } from "@/lib/api";
import { counterpartyQuery, invoiceCountsQuery, type InvoiceFilters } from "@/queries/invoices";

/** The status tabs' numbers: `counts` is undefined when there are none to show. */
export type InvoiceTabCounts = { counts: Schemas["InvoiceTabCounts"] | undefined; loading: boolean };

/** Any filter other than the status tab. */
export function invoiceFiltersActive(filters: InvoiceFilters): boolean {
  return Boolean(filters.q || filters.from || filters.to || filters.direction || filters.counterparty_id);
}

/**
 * The status tabs' counts for the page's filters (the tab itself is ignored). Call it in the route
 * component, which stays mounted across filter changes: the previous numbers then stay on screen
 * while new ones load. Off (no numbers, no skeleton) when `enabled` is false; no numbers on error.
 */
export function useInvoiceTabCounts(businessId: string, filters: InvoiceFilters, enabled: boolean): InvoiceTabCounts {
  const { data, isLoading, isError } = useQuery({
    ...invoiceCountsQuery(businessId, filters),
    enabled,
    placeholderData: keepPreviousData,
  });
  return { counts: enabled && !isError ? data : undefined, loading: enabled && isLoading };
}

/**
 * What to call the counterparty the list is filtered on: its name, "Unknown counterparty" when the
 * API doesn't know it here (a stale or made-up link), or undefined while it loads.
 */
export function useCounterpartyLabel(businessId: string, counterpartyId: string | undefined): string | undefined {
  const { data, isError } = useQuery({
    ...counterpartyQuery(businessId, counterpartyId ?? ""),
    enabled: Boolean(counterpartyId),
  });
  if (!counterpartyId) return undefined;
  if (isError) return "Unknown counterparty";
  return data?.name;
}

/** `value`, once it has stopped changing for `delay` ms (search-as-you-type without a request per key). */
export function useDebouncedValue<T>(value: T, delay = 250): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}
