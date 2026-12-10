// A row of the invoices table with its menu (SPEC-N23 §7): the ⋯ button and a right-click on the
// row open the same items. Base UI's context menu is built from the same Menu parts as the
// dropdown, so one list of `DropdownMenuItem`s serves both.
import { useRef, useState, type ReactNode } from "react";
import { useLocation, useNavigate, useParams } from "react-router";
import {
  DownloadIcon,
  EllipsisIcon,
  PaperclipIcon,
  PencilIcon,
  RefreshCwIcon,
  SearchIcon,
  Trash2Icon,
  XIcon,
} from "lucide-react";
import { FindMatchDialog } from "@/components/reconciliation/find-match-dialog";
import { Button } from "@/components/ui/button";
import { ContextMenu, ContextMenuContent, ContextMenuTrigger } from "@/components/ui/context-menu";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuShortcut,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { TableCell, TableRow } from "@/components/ui/table";
import { toast } from "@/components/ui/toast";
import type { Schemas } from "@/lib/api";
import { queryClient } from "@/lib/query-client";
import { checkXlsx, uploadInvoiceFile } from "@/queries/invoice-files";
import { DeleteInvoiceDialog } from "./delete-invoice-dialog";
import { describeFileError, startDownload } from "./invoice-file-actions";
import { setPendingFile } from "./pending-files";
import { RemoveFileDialog } from "./remove-file-dialog";

type Invoice = Schemas["InvoiceResponse"];

/** Attaches a file from the row menu: no form is open, so it uploads straight away, unparsed. */
async function attachFromRow(businessId: string, invoice: Invoice, file: File) {
  const refused = checkXlsx(file, "attached");
  if (refused) {
    toast.add({
      type: "error",
      title: refused.title,
      description: refused.detail,
    });
    return;
  }
  try {
    await uploadInvoiceFile(queryClient, businessId, invoice.id, file);
    toast.add({
      type: "success",
      title: `File attached to ${invoice.invoice_number}`,
    });
  } catch (error) {
    const problem = describeFileError(error);
    toast.add({
      type: "error",
      title: problem.title,
      description: problem.detail,
    });
  }
}

/**
 * `children` are the row's cells; the menu's cell comes last. `list` renders the phone layout:
 * an `<li>` whose children are the card's content, with the menu on the right.
 */
export function InvoiceRow({
  invoice,
  layout = "table",
  children,
}: {
  invoice: Invoice;
  layout?: "table" | "list";
  children: ReactNode;
}) {
  const navigate = useNavigate();
  const { search } = useLocation();
  const businessId = useParams().businessId!;
  const picker = useRef<HTMLInputElement>(null);
  const [picking, setPicking] = useState<"attach" | "replace">("attach");
  const [removing, setRemoving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [finding, setFinding] = useState(false);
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

  const canFind = invoice.reconciliation_status !== "matched";

  const items = (
    <>
      {canFind && (
        <>
          <DropdownMenuItem onClick={() => setFinding(true)}>
            <SearchIcon />
            Find match…
          </DropdownMenuItem>
          <DropdownMenuSeparator />
        </>
      )}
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
      <DropdownMenuItem variant="destructive" onClick={() => setDeleting(true)}>
        <Trash2Icon />
        Delete invoice…
      </DropdownMenuItem>
    </>
  );

  return (
    <>
      <ContextMenu>
        {/* Text in the row stays selectable; the trigger turns selection off by default. */}
        <ContextMenuTrigger
          render={layout === "list" ? <li /> : <TableRow />}
          className={layout === "list" ? "flex items-start gap-1 py-3 pr-2 pl-4 select-auto" : "select-auto"}
        >
          {children}
          <MenuCell layout={layout}>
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
              <DropdownMenuContent align="end" className="w-52" onContextMenu={(event) => event.stopPropagation()}>
                {items}
              </DropdownMenuContent>
            </DropdownMenu>
          </MenuCell>
        </ContextMenuTrigger>
        <ContextMenuContent className="w-52">{items}</ContextMenuContent>
      </ContextMenu>
      {/* Outside the row: events from portaled dialogs still bubble through the React tree. */}
      {invoice.has_file && (
        <RemoveFileDialog
          businessId={businessId}
          invoice={{ id: invoice.id, invoice_number: invoice.invoice_number }}
          open={removing}
          onOpenChange={setRemoving}
        />
      )}
      <DeleteInvoiceDialog businessId={businessId} invoice={invoice} open={deleting} onOpenChange={setDeleting} />
      {canFind && (
        <FindMatchDialog
          subject={{ kind: "invoice", invoice }}
          open={finding}
          onOpenChange={setFinding}
          actionPath={`/b/${businessId}/invoices`}
        />
      )}
    </>
  );
}

function MenuCell({ layout, children }: { layout: "table" | "list"; children: ReactNode }) {
  return layout === "list" ? (
    <div className="shrink-0">{children}</div>
  ) : (
    <TableCell className="py-0 pr-2 pl-0">{children}</TableCell>
  );
}
