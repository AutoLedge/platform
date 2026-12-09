import { queryOptions, useSuspenseQuery } from "@tanstack/react-query";
import { apiFetch, type Schemas } from "@/lib/api";
import { queryClient } from "@/lib/query-client";

// Every business-scoped query key starts with businessKeys.detail(id) or includes the id,
// so two businesses' data never share a cache entry.
export const businessKeys = {
  all: ["businesses"] as const,
  list: () => ["businesses", "list"] as const,
  detail: (id: string) => ["businesses", "detail", id] as const,
};

export const businessListQuery = () =>
  queryOptions({
    queryKey: businessKeys.list(),
    queryFn: ({ signal }) => apiFetch<Schemas["BusinessResponse"][]>("/businesses", { signal }),
  });

export const businessQuery = (id: string) =>
  queryOptions({
    queryKey: businessKeys.detail(id),
    queryFn: ({ signal }) =>
      apiFetch<Schemas["BusinessResponse"]>(`/businesses/${encodeURIComponent(id)}`, { signal }),
  });

// The business currency: the one source for every page (money formats, the invoice form's default).
// businessLoader has already put the business in the cache for every /b/:businessId page, so the
// hook never suspends there.

/** For components: the business's currency, an ISO 4217 code. */
export function useBusinessCurrency(businessId: string) {
  return useSuspenseQuery(businessQuery(businessId)).data.currency;
}

/** For components: the business itself (name, currency…), from the cache businessLoader filled. */
export function useBusiness(businessId: string) {
  return useSuspenseQuery(businessQuery(businessId)).data;
}

/** For route actions, which can't use hooks. */
export async function businessCurrencyFor(businessId: string) {
  return (await queryClient.ensureQueryData(businessQuery(businessId))).currency;
}
