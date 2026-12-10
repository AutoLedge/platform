import { type Schemas } from "@/lib/api";
import { Button } from "@/components/ui/button";
import "./alert-card.css";
import { AlertTriangle } from "lucide-react";

interface AlertCardProps
{
    alert: Schemas["AlertResponse"];
    onRead: () => void;
    onDelete: () => void;
    isRead: boolean;
    isDeleting: boolean;
}

export default function AlertCard({alert, onRead, onDelete, isRead, isDeleting}: AlertCardProps)
{
    return (
        <div className={`alert-card alert-card--${alert.alert_cat}`}>
            <div className="alert-card__header">
                <div className="alert-card__icon">
                    <AlertTriangle size={20}/>
                </div>
                <div className="alert-card__content">
                    <h3 className="alert-card__title">{alert.alert_title}</h3>
                    <p className="alert-card__message">{alert.alert_message}</p>
                    {
                        alert.account_id &&
                        (
                        <span className="alert-card__account">
                            Account ID: {alert.account_id.slice(0, 8)}...
                        </span>)
                    }
                </div>
            </div>
            
            <div className="alert-card__actions">
                <Button
                    variant="ghost"
                    size="sm"
                    onClick={onRead}
                    disabled={isRead || isDeleting}
                    className="alert-card__action"
                >
                    {isRead ? "MarkingAsRead..." : "MarkedAsRead"}
                </Button>

                <Button
                    variant="ghost"
                    size="sm"
                    onClick={onDelete}
                    disabled={isRead || isDeleting}
                    className="alert-card__action alert-card__action--delete"
                >
                    {isDeleting ? "Deleting..." : "Delete"}
                </Button>
            </div>
        </div>
    );
}