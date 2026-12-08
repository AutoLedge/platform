// Cells of the invoices table (SPEC-N23 §2 → Cells). Every state pairs an icon with a word.
import { useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import {
  ArrowDownLeftIcon,
  ArrowUpRightIcon,
  CheckIcon,
  CircleAlertIcon,
  DownloadIcon,
  EllipsisIcon,
  PaperclipIcon,
  PencilIcon,
  RefreshCwIcon,
  Trash2Icon,
  XIcon,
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
import { toast } from "@/components/ui/toast";
import type { Schemas } from "@/lib/api";
import { daysOverdue } from "@/lib/date-ranges";
import { formatInvoiceMoney as money, formatShortDate, parseLocalDate } from "@/lib/format";
import { queryClient } from "@/lib/query-client";
import { checkXlsx, uploadInvoiceFile } from "@/queries/invoice-files";
import { describeFileError, startDownload } from "./invoice-file-actions";
import { setPendingFile } from "./pending-files";
import { RemoveFileDialog } from "./remove-file-dialog";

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

/** Attaches a file from the row menu: no form is open, so it uploads straight away, unparsed. */
async function attachFromRow(businessId: string, invoice: Invoice, file: File) {
  const refused = checkXlsx(file, "attached");
  if (refused) {
    toast.add({ type: "error", title: refused.title, description: refused.detail });
    return;
  }
  try {
    await uploadInvoiceFile(queryClient, businessId, invoice.id, file);
    toast.add({ type: "success", title: `File attached to ${invoice.invoice_number}` });
  } catch (error) {
    const problem = describeFileError(error);
    toast.add({ type: "error", title: problem.title, description: problem.detail });
  }
}

/** The row's ⋯ menu (SPEC-N23 §7). Delete arrives with N23.5. */
export function RowActions({ invoice }: { invoice: Invoice }) {
  const navigate = useNavigate();
  const { search } = useLocation();
  const businessId = useParams().businessId!;
  const picker = useRef<HTMLInputElement>(null);
  const [picking, setPicking] = useState<"attach" | "replace">("attach");
  const [removing, setRemoving] = useState(false);
  const edit = () => navigate({ pathname: encodeURIComponent(invoice.id), search });

  function pick(mode: "attach" | "replace") {
    setPicking(mode);
    picker.current?.click();
  }

  function picked(file: File) {
    if (picking === "attach") {
      void attachFromRow(businessId, invoice, file);
      return;
    }
    // Replace re-reads the file (Sebastian, 2026-12-07): the edit sheet parses it, asks before
    // changing fields, and uploads it with Save changes. Type and size are checked there too.
    setPendingFile(invoice.id, { file, kind: "incoming" });
    edit();
  }

  return (
    <>
      <input
        ref={picker}
        type="file"
        accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        className="hidden"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) picked(file);
        }}
      />
      {invoice.has_file && (
        <RemoveFileDialog
          businessId={businessId}
          invoice={{ id: invoice.id, invoice_number: invoice.invoice_number }}
          open={removing}
          onOpenChange={setRemoving}
        />
      )}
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
          <DropdownMenuItem onClick={edit}>
            <PencilIcon />
            Edit invoice
            <DropdownMenuShortcut>↵</DropdownMenuShortcut>
          </DropdownMenuItem>
          {invoice.has_file ? (
            <>
              <DropdownMenuItem onClick={() => void startDownload(businessId, invoice.id)}>
                <DownloadIcon />
                Download file
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => pick("replace")}>
                <RefreshCwIcon />
                Replace file…
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => setRemoving(true)}>
                <XIcon />
                Remove file
              </DropdownMenuItem>
            </>
          ) : (
            <DropdownMenuItem onClick={() => pick("attach")}>
              <PaperclipIcon />
              Attach a file…
            </DropdownMenuItem>
          )}
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="destructive" disabled>
            <Trash2Icon />
            Delete invoice…
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </>
  );
}
