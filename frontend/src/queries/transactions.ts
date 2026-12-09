import { infiniteQueryOptions, queryOptions } from "@tanstack/react-query";
import { apiFetch, type Schemas } from "@/lib/api";
import { businessKeys } from "@/queries/businesses";

/** Filters for GET …/transactions, named as the API names them. */
export type TransactionFilters = {
  from?: string; // YYYY-MM-DD
  to?: string; // YYYY-MM-DD
  account_id?: string;
  /** The status tab (omitted = All). */
  reconciliation?: Schemas["ReconciliationFilter"];
  q?: string;
  /** Only the transactions confirmed as paying this invoice. */
  invoice_id?: string;
};

const FILTER_NAMES = ["from", "to", "account_id", "reconciliation", "q", "invoice_id"] as const;

/** The Transactions page filtered to one invoice's confirmed payments ("View in Transactions"). */
export function invoiceTransactionsPath(businessId: string, invoiceId: string) {
  return `/b/${businessId}/transactions?${new URLSearchParams({ invoice_id: invoiceId })}`;
}

/** Drops empty values so `{}` and `{q: ""}` share one cache entry. */
function normaliseFilters(filters: TransactionFilters): TransactionFilters {
  const result: TransactionFilters = {};
  for (const name of FILTER_NAMES) {
    const value = filters[name];
    if (value) (result as Record<string, string>)[name] = value;
  }
  return result;
}

/** The filters without the status tab: what the tab counts depend on. */
function countFilters(filters: TransactionFilters): TransactionFilters {
  return normaliseFilters({ ...filters, reconciliation: undefined });
}

/** Under `all`, so every invalidation of transactions refreshes the tab counts too. */
export const transactionKeys = {
  all: (businessId: string) => [...businessKeys.detail(businessId), "transactions"] as const,
  list: (businessId: string, filters: TransactionFilters) =>
    [...transactionKeys.all(businessId), normaliseFilters(filters)] as const,
  counts: (businessId: string, filters: TransactionFilters) =>
    [...transactionKeys.all(businessId), "counts", countFilters(filters)] as const,
};

function filtersToSearch(filters: TransactionFilters): string {
  const params = new URLSearchParams();
  for (const name of FILTER_NAMES) {
    const value = filters[name];
    if (value) params.set(name, value);
  }
  const search = params.toString();
  return search ? `?${search}` : "";
}

/**
 * How many transactions each status tab would show with these filters. The tab itself is ignored,
 * so switching tabs reuses the same entry.
 */
export const transactionCountsQuery = (businessId: string, filters: TransactionFilters) => {
  const withoutTab = countFilters(filters);
  return queryOptions({
    queryKey: transactionKeys.counts(businessId, withoutTab),
    queryFn: ({ signal }) =>
      apiFetch<Schemas["TransactionTabCounts"]>(
        `/businesses/${encodeURIComponent(businessId)}/transactions/counts${filtersToSearch(withoutTab)}`,
        { signal },
      ),
  });
};

export const transactionsQuery = (businessId: string, filters: TransactionFilters) => {
  const normalised = normaliseFilters(filters);
  return infiniteQueryOptions({
    queryKey: transactionKeys.list(businessId, normalised),
    queryFn: ({ signal, pageParam }) => {
      const params = new URLSearchParams(filtersToSearch(normalised));
      if (pageParam) params.set("cursor", pageParam);
      const search = params.toString();
      const query = search ? `?${search}` : "";
      return apiFetch<Schemas["TransactionPage"]>(
        `/businesses/${encodeURIComponent(businessId)}/transactions${query}`,
        { signal },
      );
    },
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  });
};
