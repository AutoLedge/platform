// Cells of the invoices table (SPEC-N23 §2 → Cells). Every state pairs an icon with a word.
import { Link, useLocation, useNavigate } from "react-router";
import {
  ArrowDownLeftIcon,
  ArrowUpRightIcon,
  CheckIcon,
  CircleAlertIcon,
  EllipsisIcon,
  PaperclipIcon,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuShortcut,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import type { Schemas } from "@/lib/api";
import { daysOverdue } from "@/lib/date-ranges";
import { formatInvoiceMoney as money, formatShortDate, parseLocalDate } from "@/lib/format";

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
  switch (invoice.reconciliation_status) {
    case "unmatched":
      return (
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden="true" className="flex size-4 flex-none items-center justify-center">
            <span className="size-2 rounded-full border-[1.5px] border-destructive" />
          </span>
          <Badge variant="negative-tint" className="rounded-xs">
            Unmatched
          </Badge>
        </span>
      );
    case "partial":
      return (
        <span className="inline-flex min-w-0 items-center gap-1.5">
          <svg viewBox="0 0 24 24" className="size-4 flex-none text-foreground" aria-hidden="true">
            <circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" strokeWidth="1.5" />
            <path d="M12 4a8 8 0 0 1 0 16Z" fill="currentColor" />
          </svg>
          <Badge className="rounded-xs bg-surface-hover text-foreground">Partial</Badge>
          {remaining && (
            <span className="truncate text-xs text-muted-foreground">
              {money(invoice.remaining, invoice.currency)} left
            </span>
          )}
        </span>
      );
    case "matched":
      return (
        <span className="inline-flex items-center gap-1.5">
          <CheckIcon className="size-4 text-positive" strokeWidth={2} aria-hidden="true" />
          <span className="text-xs font-medium">Matched</span>
        </span>
      );
  }
}

/** Paperclip when a file is attached, "–" otherwise. Download arrives with N23.4. */
export function FileCell({ invoice }: { invoice: Invoice }) {
  if (!invoice.has_file) return <span className="block text-center text-muted-foreground">–</span>;
  return (
    <Button
      variant="ghost"
      size="icon"
      className="text-muted-foreground"
      aria-label={`Download file for ${invoice.invoice_number}`}
      disabled
    >
      <PaperclipIcon />
    </Button>
  );
}

/** The row's ⋯ menu (SPEC-N23 §7). File items arrive with N23.4, Delete with N23.5. */
export function RowActions({ invoice }: { invoice: Invoice }) {
  const navigate = useNavigate();
  const { search } = useLocation();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button
            variant="ghost"
            size="icon"
            className="text-muted-foreground"
            aria-label={`Actions for ${invoice.invoice_number}`}
          />
        }
      >
        <EllipsisIcon />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-52">
        <DropdownMenuItem onClick={() => navigate({ pathname: encodeURIComponent(invoice.id), search })}>
          Edit invoice
          <DropdownMenuShortcut>↵</DropdownMenuShortcut>
        </DropdownMenuItem>
        {invoice.has_file ? (
          <>
            <DropdownMenuItem disabled>Download file</DropdownMenuItem>
            <DropdownMenuItem disabled>Replace file…</DropdownMenuItem>
            <DropdownMenuItem disabled>Remove file</DropdownMenuItem>
          </>
        ) : (
          <DropdownMenuItem disabled>Attach a file…</DropdownMenuItem>
        )}
        <DropdownMenuSeparator />
        <DropdownMenuItem variant="destructive" disabled>
          Delete invoice…
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
