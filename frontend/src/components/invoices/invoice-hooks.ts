import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { counterpartyQuery } from "@/queries/invoices";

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
