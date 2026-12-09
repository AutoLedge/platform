import { infiniteQueryOptions, queryOptions, type QueryClient } from "@tanstack/react-query";
import { apiFetch, type Schemas } from "@/lib/api";
import { isISODate } from "@/lib/date-ranges";
import { businessKeys } from "@/queries/businesses";
import { reconciliationKeys } from "@/queries/reconciliation";
import { transactionKeys } from "@/queries/transactions";

/** Filters for GET …/invoices, named as the API names them. `status` is the tab (omitted = All). */
export type InvoiceFilters = {
  status?: Schemas["ReconciliationStatus"];
  direction?: Schemas["InvoiceDirection"];
  counterparty_id?: string;
  q?: string;
  from?: string; // YYYY-MM-DD, issue date, inclusive
  to?: string; // YYYY-MM-DD, issue date, inclusive
};

const FILTER_NAMES = ["status", "direction", "counterparty_id", "q", "from", "to"] as const;
const STATUSES: readonly string[] = ["unmatched", "partial", "matched"] satisfies Schemas["ReconciliationStatus"][];
const DIRECTIONS: readonly string[] = ["payable", "receivable"] satisfies Schemas["InvoiceDirection"][];

/** Drops empty values so `{}` and `{q: ""}` share one cache entry. */
function normaliseFilters(filters: InvoiceFilters): InvoiceFilters {
  const result: InvoiceFilters = {};
  for (const name of FILTER_NAMES) {
    const value = filters[name];
    if (value) (result as Record<string, string>)[name] = value;
  }
  return result;
}

/** The filters the URL carries, keeping only values the API accepts. Everything else is ignored. */
export function parseInvoiceFilters(params: URLSearchParams): InvoiceFilters {
  const filters: InvoiceFilters = {};
  const status = params.get("status");
  const direction = params.get("direction");
  const counterpartyId = params.get("counterparty_id");
  const q = params.get("q")?.trim().slice(0, 100);
  const from = params.get("from");
  const to = params.get("to");

  if (status && STATUSES.includes(status)) filters.status = status as InvoiceFilters["status"];
  if (direction && DIRECTIONS.includes(direction)) filters.direction = direction as InvoiceFilters["direction"];
  if (counterpartyId) filters.counterparty_id = counterpartyId;
  if (q) filters.q = q;
  if (isISODate(from)) filters.from = from;
  if (isISODate(to)) filters.to = to;
  return filters;
}

/** The URL query for these filters, in a stable order: "?status=unmatched&q=bell", or "" for none. */
export function invoiceFiltersToSearch(filters: InvoiceFilters): string {
  const normalised = normaliseFilters(filters);
  const params = new URLSearchParams();
  for (const name of FILTER_NAMES) {
    const value = normalised[name];
    if (value) params.set(name, value);
  }
  const search = params.toString();
  return search ? `?${search}` : "";
}

/** The filters without the status tab: what the tab counts depend on. */
function countFilters(filters: InvoiceFilters): InvoiceFilters {
  return normaliseFilters({ ...filters, status: undefined });
}

/** Counts live under `all`, so invalidateInvoiceData refreshes the tab counts too. */
export const invoiceKeys = {
  all: (businessId: string) => [...businessKeys.detail(businessId), "invoices"] as const,
  lists: (businessId: string) => [...invoiceKeys.all(businessId), "list"] as const,
  list: (businessId: string, filters: InvoiceFilters) =>
    [...invoiceKeys.lists(businessId), normaliseFilters(filters)] as const,
  counts: (businessId: string, filters: InvoiceFilters) =>
    [...invoiceKeys.all(businessId), "counts", countFilters(filters)] as const,
  detail: (businessId: string, invoiceId: string) => [...invoiceKeys.all(businessId), "detail", invoiceId] as const,
};

export const counterpartyKeys = {
  all: (businessId: string) => [...businessKeys.detail(businessId), "counterparties"] as const,
  search: (businessId: string, q: string, direction?: InvoiceDirection) =>
    [...counterpartyKeys.all(businessId), "search", q.trim(), direction ?? "all"] as const,
  detail: (businessId: string, counterpartyId: string) =>
    [...counterpartyKeys.all(businessId), "detail", counterpartyId] as const,
};

type InvoiceDirection = Schemas["InvoiceDirection"];

const counterpartiesPath = (businessId: string) => `/businesses/${encodeURIComponent(businessId)}/counterparties`;

const invoicesPath = (businessId: string) => `/businesses/${encodeURIComponent(businessId)}/invoices`;

/** One page of invoices per fetch; "Load more" follows the API's keyset cursor. */
export const invoicesQuery = (businessId: string, filters: InvoiceFilters) => {
  const normalised = normaliseFilters(filters);
  return infiniteQueryOptions({
    queryKey: invoiceKeys.list(businessId, normalised),
    queryFn: ({ signal, pageParam }) => {
      const params = new URLSearchParams(invoiceFiltersToSearch(normalised));
      if (pageParam) params.set("cursor", pageParam);
      const search = params.toString();
      return apiFetch<Schemas["InvoicePage"]>(`${invoicesPath(businessId)}${search ? `?${search}` : ""}`, {
        signal,
      });
    },
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  });
};

/**
 * How many invoices each status tab would show with these filters. The tab itself is ignored, so
 * switching tabs reuses the same entry.
 */
export const invoiceCountsQuery = (businessId: string, filters: InvoiceFilters) => {
  const withoutTab = countFilters(filters);
  return queryOptions({
    queryKey: invoiceKeys.counts(businessId, withoutTab),
    queryFn: ({ signal }) =>
      apiFetch<Schemas["InvoiceTabCounts"]>(`${invoicesPath(businessId)}/counts${invoiceFiltersToSearch(withoutTab)}`, {
        signal,
      }),
  });
};

/** One invoice with its file's details. */
export const invoiceQuery = (businessId: string, invoiceId: string) =>
  queryOptions({
    queryKey: invoiceKeys.detail(businessId, invoiceId),
    queryFn: ({ signal }) =>
      apiFetch<Schemas["InvoiceDetail"]>(`${invoicesPath(businessId)}/${encodeURIComponent(invoiceId)}`, {
        signal,
      }),
  });

/**
 * Counterparties whose name contains `q` (all of them, up to 20, when `q` is empty), each with its
 * invoice count: all its invoices, or only `direction`'s.
 */
export const counterpartiesQuery = (businessId: string, q: string, direction?: InvoiceDirection) =>
  queryOptions({
    queryKey: counterpartyKeys.search(businessId, q, direction),
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({ limit: "20" });
      if (q.trim()) params.set("q", q.trim());
      if (direction) params.set("direction", direction);
      return apiFetch<Schemas["CounterpartyResponse"][]>(`${counterpartiesPath(businessId)}?${params}`, { signal });
    },
  });

/** One counterparty by id (the Invoices filter's label). A 404 means it isn't this business's. */
export const counterpartyQuery = (businessId: string, counterpartyId: string) =>
  queryOptions({
    queryKey: counterpartyKeys.detail(businessId, counterpartyId),
    queryFn: ({ signal }) =>
      apiFetch<Schemas["CounterpartyResponse"]>(
        `${counterpartiesPath(businessId)}/${encodeURIComponent(counterpartyId)}`,
        { signal },
      ),
  });

/**
 * After any invoice write (create, edit, delete, file upload or removal): everything that write can
 * change. Invoices (list and detail), transactions (their reconciliation), the summary's counts and
 * amounts, and counterparties (a new name creates one).
 */
export async function invalidateInvoiceData(client: QueryClient, businessId: string): Promise<void> {
  await Promise.all([
    client.invalidateQueries({ queryKey: invoiceKeys.all(businessId) }),
    client.invalidateQueries({ queryKey: transactionKeys.all(businessId) }),
    client.invalidateQueries({ queryKey: reconciliationKeys.summary(businessId) }),
    client.invalidateQueries({ queryKey: counterpartyKeys.all(businessId) }),
  ]);
}

/**
 * After any match decision, unmatch or No-invoice-needed write: the invoice data above plus every
 * reconciliation read (summary, suggestions, candidates, needs attention).
 */
export async function invalidateReconciliationData(client: QueryClient, businessId: string): Promise<void> {
  await Promise.all([
    invalidateInvoiceData(client, businessId),
    client.invalidateQueries({ queryKey: reconciliationKeys.all(businessId) }),
  ]);
}
