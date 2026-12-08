import { useEffect, useState } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { counterpartiesQuery, invoicesQuery, type InvoiceFilters } from "@/queries/invoices";

/**
 * The name of the counterparty the list is filtered on. The API has no lookup by id, so it comes
 * from the unfiltered counterparty list, or else from a loaded invoice of that counterparty
 * (every row of a list filtered on it has the name). Neither fetches anything new.
 */
export function useCounterpartyName(businessId: string, filters: InvoiceFilters): string | undefined {
  const id = filters.counterparty_id;
  const { data: counterparties } = useQuery({ ...counterpartiesQuery(businessId, ""), enabled: Boolean(id) });
  const { data: invoices } = useInfiniteQuery({ ...invoicesQuery(businessId, filters), enabled: false });
  if (!id) return undefined;
  return (
    counterparties?.find((c) => c.id === id)?.name ??
    invoices?.pages.flatMap((page) => page.items).find((invoice) => invoice.counterparty_id === id)?.counterparty_name
  );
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
