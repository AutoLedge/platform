// Cells of the invoices table (SPEC-N23 §2 → Cells). Every state pairs an icon with a word.
import { Link, useLocation, useParams } from "react-router";
import { ArrowDownLeftIcon, ArrowUpRightIcon, CircleAlertIcon, PaperclipIcon } from "lucide-react";
import { MatchStatus } from "@/components/reconciliation/match-status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { Schemas } from "@/lib/api";
import { daysOverdue } from "@/lib/date-ranges";
import { formatInvoiceMoney as money, formatShortDate, parseLocalDate } from "@/lib/format";
import { useBusinessCurrency } from "@/queries/businesses";
import { startDownload } from "./invoice-file-actions";

type Invoice = Schemas["InvoiceResponse"];

/** The invoice number as a brand chip that opens the edit sheet, keeping the list's filters. */
export function InvoiceNumberLink({ invoice }: { invoice: Invoice }) {
  const { search } = useLocation();
  return (
    <Badge
      variant="brand"
      className="max-w-full rounded-xs no-underline hover:bg-secondary"
      render={
        // Relative to the invoices route, so it works with or without a sheet already open.
        <Link
          to={{ pathname: encodeURIComponent(invoice.id), search }}
          aria-label={`Edit invoice ${invoice.invoice_number}`}
        />
      }
    >
      <span className="truncate">{invoice.invoice_number}</span>
    </Badge>
  );
}

export function DirectionCell({ direction }: { direction: Invoice["direction"] }) {
  return direction === "receivable" ? (
    <span className="inline-flex items-center gap-1.5 text-positive">
      <ArrowDownLeftIcon className="size-3.5" aria-hidden="true" />
      Receivable
    </span>
  ) : (
    <span className="inline-flex items-center gap-1.5">
      <ArrowUpRightIcon className="size-3.5 text-muted-foreground" aria-hidden="true" />
      Payable
    </span>
  );
}

export function DueCell({ due, overdue }: { due: string | null; overdue: boolean }) {
  if (!due) return <span className="text-muted-foreground">–</span>;
  const date = formatShortDate(parseLocalDate(due));
  if (!overdue) return <span className="text-muted-foreground">{date}</span>;
  // The API marks overdue only for invoices that aren't fully matched; days are counted here.
  const days = Math.max(daysOverdue(due), 1);
  return (
    <span className="inline-flex items-center gap-1.5 font-medium text-destructive">
      <CircleAlertIcon className="size-3.5" role="img" aria-label="Overdue" />
      {date}
      <span className="text-xs font-normal">
        · {days} {days === 1 ? "day" : "days"} overdue
      </span>
    </span>
  );
}

/** `remaining` adds "$X left" to Partial (the table); the sheet's header leaves it out. */
export function StatusCell({
  invoice,
  remaining = true,
}: {
  invoice: Pick<Invoice, "reconciliation_status" | "remaining" | "currency">;
  remaining?: boolean;
}) {
  const businessCurrency = useBusinessCurrency(useParams().businessId!);
  const detail =
    remaining && invoice.reconciliation_status === "partial"
      ? `${money(invoice.remaining, invoice.currency, businessCurrency)} left`
      : undefined;
  return <MatchStatus status={invoice.reconciliation_status} detail={detail} />;
}

/** Paperclip when a file is attached (it downloads the file), "–" otherwise. */
export function FileCell({ invoice }: { invoice: Invoice }) {
  const businessId = useParams().businessId!;
  if (!invoice.has_file) return <span className="block text-center text-muted-foreground">–</span>;
  return (
    <Button
      variant="ghost"
      size="icon"
      className="text-muted-foreground"
      aria-label={`Download file for ${invoice.invoice_number}`}
      onClick={() => void startDownload(businessId, invoice.id)}
    >
      <PaperclipIcon />
    </Button>
  );
}
