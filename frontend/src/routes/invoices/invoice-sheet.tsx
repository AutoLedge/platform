// `/b/:businessId/invoices/new` and `/invoices/:invoiceId`: the create / edit sheet over the list
// (SPEC-N23 §5). The URL keeps the list's filters, so closing returns to the same list.
import { useCallback, useEffect, useState } from "react";
import { useActionData, useLocation, useNavigate, useParams } from "react-router";
import { useSuspenseQuery } from "@tanstack/react-query";
import { DeleteInvoiceDialog } from "@/components/invoices/delete-invoice-dialog";
import { InvoiceForm } from "@/components/invoices/invoice-form";
import { firstInvoiceField, type InvoiceActionData } from "@/components/invoices/invoice-form-model";
import { getPendingFile, setPendingFile, usePendingFile } from "@/components/invoices/pending-files";
import { StatusCell } from "@/components/invoices/invoice-cells";
import { FindMatchDialog } from "@/components/reconciliation/find-match-dialog";
import { SearchIcon } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import type { Schemas } from "@/lib/api";
import { formatShortDate } from "@/lib/format";
import { invoiceQuery } from "@/queries/invoices";

export default function InvoiceSheetRoute() {
  const { businessId, invoiceId } = useParams();
  // A new key per invoice: moving between invoices starts a fresh form.
  return invoiceId ? (
    <EditInvoiceSheet key={invoiceId} businessId={businessId!} invoiceId={invoiceId} />
  ) : (
    <InvoiceSheet businessId={businessId!} />
  );
}

function EditInvoiceSheet({ businessId, invoiceId }: { businessId: string; invoiceId: string }) {
  // The route loader has already fetched it.
  const { data: invoice } = useSuspenseQuery(invoiceQuery(businessId, invoiceId));
  return <InvoiceSheet businessId={businessId} invoice={invoice} />;
}

function InvoiceSheet({ businessId, invoice }: { businessId: string; invoice?: Schemas["InvoiceDetail"] }) {
  const navigate = useNavigate();
  const { search } = useLocation();
  const [open, setOpen] = useState(true);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [finding, setFinding] = useState(false);
  const [dirty, setDirty] = useState(false);
  const onDirtyChange = useCallback((value: boolean) => setDirty(value), []);

  // A successful save (the action returns `saved`) slides the sheet out, then leaves the route,
  // replacing the form's history entry so Back doesn't reopen it.
  const result = useActionData() as InvoiceActionData | undefined;
  const [handled, setHandled] = useState(result);
  const [savedAndClosing, setSavedAndClosing] = useState(false);
  if (result !== handled) {
    setHandled(result);
    if (result?.saved) {
      setSavedAndClosing(true);
      setOpen(false);
    }
  }

  // Saved, but the file didn't attach: show the saved invoice's edit sheet, which offers Retry.
  const attachFailedId = result?.attachFailed?.invoiceId;
  useEffect(() => {
    if (attachFailedId && attachFailedId !== invoice?.id)
      navigate({ pathname: `/b/${businessId}/invoices/${encodeURIComponent(attachFailedId)}`, search }, { replace: true });
  }, [attachFailedId, invoice?.id, businessId, search, navigate]);

  // A file chosen in this sheet but not saved is dropped when the sheet goes. A failed attach stays:
  // its toast still offers Retry.
  const pendingKey = invoice?.id ?? "new";
  const pending = usePendingFile(pendingKey);
  useEffect(
    () => () => {
      if (getPendingFile(pendingKey)?.kind !== "attach-failed") setPendingFile(pendingKey, undefined);
    },
    [pendingKey],
  );

  // Esc, ✕, an outside click and Cancel all come here; typed changes ask first.
  function requestClose() {
    if (dirty) setConfirmDiscard(true);
    else setOpen(false);
  }

  return (
    <>
      <Sheet
        open={open}
        onOpenChange={(next) => (next ? setOpen(true) : requestClose())}
        // Leave the route once the slide-out has finished.
        onOpenChangeComplete={(isOpen) => {
          if (!isOpen) navigate({ pathname: `/b/${businessId}/invoices`, search }, { replace: savedAndClosing });
        }}
      >
        <SheetContent side="right" initialFocus={() => firstInvoiceField() ?? true}>
          <SheetHeader className="gap-0.5 border-b border-border pt-4 pr-14 pb-3 pl-5">
            <SheetTitle className="text-base font-semibold">{invoice ? "Edit invoice" : "New invoice"}</SheetTitle>
            {invoice ? (
              <div className="mt-1.5 flex flex-wrap items-center gap-2">
                <Badge variant="brand" className="rounded-xs font-mono">
                  {invoice.invoice_number}
                </Badge>
                <StatusCell invoice={invoice} remaining={false} />
                {invoice.reconciliation_status !== "matched" && (
                  <Button variant="outline" size="sm" onClick={() => setFinding(true)}>
                    <SearchIcon data-icon="inline-start" />
                    Find match
                  </Button>
                )}
                <SheetDescription className="text-xs">
                  Added {formatShortDate(new Date(invoice.created_at))}
                  {invoice.created_by_name && ` by ${invoice.created_by_name}`}
                </SheetDescription>
              </div>
            ) : (
              <SheetDescription className="text-xs">
                {pending?.kind === "import"
                  ? "Review what was read from the file, then save."
                  : "Fill it in by hand, or import an Excel file and check the result."}
              </SheetDescription>
            )}
          </SheetHeader>
          <InvoiceForm
            businessId={businessId}
            invoice={invoice}
            onCancel={requestClose}
            onDelete={() => setConfirmDelete(true)}
            onDirtyChange={onDirtyChange}
          />
        </SheetContent>
      </Sheet>

      {invoice && invoice.reconciliation_status !== "matched" && (
        <FindMatchDialog
          subject={{ kind: "invoice", invoice }}
          open={finding}
          onOpenChange={setFinding}
          actionPath={`/b/${businessId}/invoices`}
        />
      )}

      {invoice && (
        <DeleteInvoiceDialog
          businessId={businessId}
          invoice={invoice}
          open={confirmDelete}
          onOpenChange={setConfirmDelete}
          // Gone: slide out without asking about unsaved edits, replacing this entry in history.
          onDeleted={() => {
            setSavedAndClosing(true);
            setOpen(false);
          }}
        />
      )}

      <Dialog open={confirmDiscard} onOpenChange={setConfirmDiscard}>
        <DialogContent showCloseButton={false}>
          <DialogHeader>
            <DialogTitle>Discard your changes?</DialogTitle>
            <DialogDescription>
              This invoice hasn't been saved. Anything you typed or imported will be lost.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>Keep editing</DialogClose>
            <Button
              onClick={() => {
                setConfirmDiscard(false);
                setOpen(false);
              }}
            >
              Discard
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
