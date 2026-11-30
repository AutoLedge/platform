import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api";
import { businessKeys } from "@/queries/businesses";
import type { ForecastPeriod } from "@/components/PeriodSelector";

export type ForecastResponse = {
  period: ForecastPeriod;
  projected_cash_position: string;
  currency: string;
};

export const forecastKeys = {
  all: (businessId: string) => [...businessKeys.detail(businessId), "forecast"] as const,
  detail: (businessId: string, period: ForecastPeriod) =>
    [...forecastKeys.all(businessId), period] as const,
};

export const forecastQuery = (businessId: string, period: ForecastPeriod) =>
  queryOptions({
    queryKey: forecastKeys.detail(businessId, period),
    staleTime: 0,
    queryFn: ({ signal }) =>
      apiFetch<ForecastResponse>(
        `/businesses/${encodeURIComponent(businessId)}/forecast?period=${period}`,
        { signal },
      ),
  });
