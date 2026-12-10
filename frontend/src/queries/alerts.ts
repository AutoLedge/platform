import { queryOptions } from "@tanstack/react-query";
import { apiFetch, type Schemas } from "@/lib/api";
import { businessKeys } from "@/queries/businesses";
//import { queryClient } from "@/lib/query-client";

// Filters for alerts, includes based on read status, limit of alerts, and the alert category
export type AlertFilters = 
{
    is_read?: boolean;
    limit?: number;
    alert_cat?: Schemas["AlertCategory"];
};

const FILTER_NAMES = ["is_read", "limit", "alert_cat"] as const;

// Drops empty/default values so filters with defaults share one cache entry
function normaliseFilters(filters: AlertFilters): AlertFilters
{
    const result: AlertFilters = {};
    for (const name of FILTER_NAMES) {
        const value = filters[name];
        if (value !== undefined && value !== null) {
            (result as Record<string, AlertFilters[keyof AlertFilters]>)[name] = value;
        }
    }
    return result;
}

export const alertKeys =
{
    all: (businessId: string) => [...businessKeys.detail(businessId), "alerts"] as const,
    list: (businessId: string, filters: AlertFilters) =>
        [...alertKeys.all(businessId), normaliseFilters(filters)] as const,
};

/** Invalidate all alerts for a business when data changes. 
export function invalidateAlerts(businessId: string)
{
    return queryClient.invalidateQueries({ queryKey: alertKeys.all(businessId) });
}
*/

// Query for fetching alerts with optional filters
export const alertsQuery = (businessId: string, filters: AlertFilters = {}) => {
    const normalised = normaliseFilters(filters);
    return queryOptions(
        {
        queryKey: alertKeys.list(businessId, normalised),
            queryFn: ({ signal }) =>
            {
            const params = new URLSearchParams();

            for (const name of FILTER_NAMES)
            {
                const value = normalised[name as keyof AlertFilters];

                if (value !== undefined && value !== null)
                {
                    params.set(name, String(value));
                }
            }
            const search = params.toString();
                const query = search ? `?${search}` : "";

            return apiFetch<Schemas["AlertsListResponse"]>(`/businesses/${encodeURIComponent(businessId)}/alerts${query}`,
                { signal });
        },
    });
};

// Fetch only unread alerts
export const activeAlertsQuery = (businessId: string) =>
{
    return alertsQuery(businessId, { is_read: false });
};

// Fetch only alerts of a specific type
export const categoryAlertsQuery = (businessId: string, alert_category: Schemas["AlertCategory"]) =>
{
    return alertsQuery(businessId, { alert_cat: alert_category });
};

// Mark a alert as having been read
export async function markAsReadAlert(businessId: string, alertId: string) {
    return apiFetch<Schemas["AlertResponse"]>(
        `/businesses/${encodeURIComponent(businessId)}/alerts/${encodeURIComponent(alertId)}`, { method: "PATCH" });
}

// Delete a alert
export async function deleteAlert(businessId: string, alertId: string)
{
    return apiFetch<Schemas["AlertResponse"]>(
        `/businesses/${encodeURIComponent(businessId)}/alerts/${encodeURIComponent(alertId)}`, { method: "DELETE" });
}