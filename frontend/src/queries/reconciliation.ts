import { infiniteQueryOptions, queryOptions } from "@tanstack/react-query";
import { apiFetch, type Schemas } from "@/lib/api";
import { businessKeys } from "@/queries/businesses";

/** Every reconciliation read lives under `all`, so one invalidation refreshes them together. */
export const reconciliationKeys = {
  all: (businessId: string) => [...businessKeys.detail(businessId), "reconciliation"] as const,
  summary: (businessId: string) => [...reconciliationKeys.all(businessId), "summary"] as const,
  suggestions: (businessId: string) => [...reconciliationKeys.all(businessId), "suggestions"] as const,
  candidates: (businessId: string, subject: "invoice" | "transaction", id: string) =>
    [...reconciliationKeys.all(businessId), "candidates", subject, id] as const,
  needsAttention: (businessId: string) => [...reconciliationKeys.all(businessId), "needs-attention"] as const,
  discrepancies: (businessId: string) => [...reconciliationKeys.all(businessId), "discrepancies"] as const,
  resolutions: (businessId: string) => [...reconciliationKeys.all(businessId), "discrepancy-resolutions"] as const,
};

const SUGGESTIONS_PAGE_SIZE = 20;

const businessPath = (businessId: string) => `/businesses/${encodeURIComponent(businessId)}`;

/** Invoice and transaction counts for the whole business, and outstanding amounts per currency. */
export const reconciliationSummaryQuery = (businessId: string) =>
  queryOptions({
    queryKey: reconciliationKeys.summary(businessId),
    queryFn: ({ signal }) =>
      apiFetch<Schemas["ReconciliationSummary"]>(`${businessPath(businessId)}/reconciliation/summary`, { signal }),
  });

/** Pairs worth confirming, best first; "Load more" follows the API's cursor (valid after decisions). */
export const suggestionsQuery = (businessId: string) =>
  infiniteQueryOptions({
    queryKey: reconciliationKeys.suggestions(businessId),
    queryFn: ({ signal, pageParam }) => {
      const params = new URLSearchParams({ limit: String(SUGGESTIONS_PAGE_SIZE) });
      if (pageParam) params.set("cursor", pageParam);
      return apiFetch<Schemas["SuggestionPage"]>(`${businessPath(businessId)}/reconciliation/suggestions?${params}`, {
        signal,
      });
    },
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  });

/** Transactions that could pay this invoice, best first, at most 50, including decided pairs. */
export const invoiceCandidatesQuery = (businessId: string, invoiceId: string) =>
  queryOptions({
    queryKey: reconciliationKeys.candidates(businessId, "invoice", invoiceId),
    queryFn: ({ signal }) =>
      // The invoice's candidates are transactions (TransactionCandidate items), and vice versa.
      apiFetch<Schemas["TransactionCandidateList"]>(
        `${businessPath(businessId)}/invoices/${encodeURIComponent(invoiceId)}/candidates`,
        { signal },
      ),
  });

/** Invoices this transaction could pay, best first, at most 50, including decided pairs. */
export const transactionCandidatesQuery = (businessId: string, transactionId: string) =>
  queryOptions({
    queryKey: reconciliationKeys.candidates(businessId, "transaction", transactionId),
    queryFn: ({ signal }) =>
      apiFetch<Schemas["InvoiceCandidateList"]>(
        `${businessPath(businessId)}/transactions/${encodeURIComponent(transactionId)}/candidates`,
        { signal },
      ),
  });

/** Confirmed matches the bank has since removed or changed (as of the last sync). No paging. */
export const needsAttentionQuery = (businessId: string) =>
  queryOptions({
    queryKey: reconciliationKeys.needsAttention(businessId),
    queryFn: ({ signal }) =>
      apiFetch<Schemas["NeedsAttentionList"]>(`${businessPath(businessId)}/reconciliation/needs-attention`, {
        signal,
      }),
  });

/** Open discrepancies, most severe first, with the invoices and transactions behind each. No paging. */
export const discrepanciesQuery = (businessId: string) =>
  queryOptions({
    queryKey: reconciliationKeys.discrepancies(businessId),
    queryFn: ({ signal }) =>
      apiFetch<Schemas["DiscrepancyList"]>(`${businessPath(businessId)}/discrepancies`, { signal }),
  });

/** Every discrepancy decision, newest first: the audit trail. */
export const discrepancyResolutionsQuery = (businessId: string) =>
  queryOptions({
    queryKey: reconciliationKeys.resolutions(businessId),
    queryFn: ({ signal }) =>
      apiFetch<Schemas["ResolutionList"]>(`${businessPath(businessId)}/discrepancies/resolutions`, { signal }),
  });
