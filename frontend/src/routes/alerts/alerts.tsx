import { useState } from "react";
import { useSuspenseQuery } from "@tanstack/react-query";
import { useParams } from "react-router";
import { queryClient } from "@/lib/query-client";
import { activeAlertsQuery, alertKeys, markAsReadAlert, deleteAlert } from "@/queries/alerts";
import AlertCard from "@/routes/alerts/alert-card";

export default function AlertsPage()
{
    const { businessId } = useParams();
    const { data } = useSuspenseQuery(activeAlertsQuery(businessId!));
    const [read, setRead] = useState<string | null>(null);
    const [deleting, setDeleting] = useState<string | null>(null);

    // Handle marking alert as read
    const handleMarkAsRead = async (alertId: string) => {
        try
        {
            setRead(alertId);
            await markAsReadAlert(businessId!, alertId);
            await queryClient.invalidateQueries({ queryKey: alertKeys.all(businessId!) });
        }
        catch (error)
        {
            console.error("Failed to dismiss alert:", error);
        }
        finally
        {
            setRead(null);
        }
    };

    // Handle alert deletion
    const handleDelete = async (alertId: string) =>
    {
        try
        {
            setDeleting(alertId);
            await deleteAlert(businessId!, alertId);
            await queryClient.invalidateQueries({ queryKey: alertKeys.all(businessId!) });
        }
        catch (error)
        {
            console.error("Failed to delete alert:", error);
        }
        finally
        {
            setDeleting(null);
        }
    };
    
    return (
        <div className="alerts-page">
            <h1>Account Alerts</h1>

            <div className="alerts-container">
                {data.alerts.length === 0 ? (
                    <p className="no-alerts">No active alerts</p>
                ) : (
                    data.alerts.map((alert) => (
                        <AlertCard
                            key={alert.id}
                            alert={alert}
                            onRead={() => handleMarkAsRead(alert.id)}
                            onDelete={() => handleDelete(alert.id)}
                            isRead={read === alert.id}
                            isDeleting={deleting === alert.id}
                        />
                    ))
                )}
            </div>
        </div>
    );
}