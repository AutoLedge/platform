// "Delete invoice …?" and, when the server refuses (409, the invoice is matched), the same dialog
// explaining how to unmatch it first (SPEC-N23 §7, InvDialogs). The delete runs as the edit
// route's action through a fetcher, so it works from the list and from the sheet alike.
import { useEffect, useRef, useState } from "react";
import { Link, useFetcher } from "react-router";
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
import type { Schemas } from "@/lib/api";
import { formatInvoiceMoney } from "@/lib/format";
import { useBusinessCurrency } from "@/queries/businesses";
import { invoiceTransactionsPath } from "@/queries/transactions";
import type { DeleteInvoiceResult } from "./invoice-form-model";

type DeletableInvoice = Pick<
  Schemas["InvoiceResponse"],
  "id" | "invoice_number" | "counterparty_name" | "total" | "currency" | "amount_matched"
>;

export function DeleteInvoiceDialog({
  businessId,
  invoice,
  open,
  onOpenChange,
  onDeleted,
}: {
  businessId: string;
  invoice: DeletableInvoice;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** After the 204: the sheet uses it to slide out. */
  onDeleted?: () => void;
}) {
  const fetcher = useFetcher<DeleteInvoiceResult>();
  const businessCurrency = useBusinessCurrency(businessId);
  const cancel = useRef<HTMLButtonElement>(null);
  const deleting = fetcher.state !== "idle";

  // Each answer is handled once; a refusal stays until the dialog has closed.
  const [handled, setHandled] = useState(fetcher.data);
  const [refused, setRefused] = useState<string | null>(null);
  if (fetcher.data !== handled) {
    setHandled(fetcher.data);
    if (fetcher.data && "refused" in fetcher.data) setRefused(fetcher.data.refused);
  }

  const deleted = fetcher.data !== undefined && "deleted" in fetcher.data;
  const onDone = useRef({ onOpenChange, onDeleted });
  useEffect(() => {
    onDone.current = { onOpenChange, onDeleted };
  });
  useEffect(() => {
    if (!deleted) return;
    onDone.current.onOpenChange(false);
    onDone.current.onDeleted?.();
  }, [deleted]);

  function remove() {
    fetcher.submit(null, {
      method: "delete",
      action: `/b/${businessId}/invoices/${encodeURIComponent(invoice.id)}`,
    });
  }

  const transactions = invoiceTransactionsPath(businessId, invoice.id);

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !deleting && onOpenChange(next)}
      onOpenChangeComplete={(isOpen) => !isOpen && setRefused(null)}
    >
      <DialogContent showCloseButton={false} initialFocus={cancel}>
        {refused ? (
          <>
            <DialogHeader>
              <DialogTitle>{refused}</DialogTitle>
              <DialogDescription>
                {invoice.invoice_number} has {formatInvoiceMoney(invoice.amount_matched, invoice.currency, businessCurrency)} matched to a
                bank transaction. Deleting it would leave that payment without an invoice.
              </DialogDescription>
            </DialogHeader>
            <ol className="flex list-decimal flex-col gap-1 pl-5 text-sm text-muted-foreground">
              <li>Open the matched transaction.</li>
              <li>Choose Unmatch from its ⋯ menu.</li>
              <li>Come back and delete the invoice.</li>
            </ol>
            <DialogFooter>
              <DialogClose render={<Button variant="outline" ref={cancel} />}>Close</DialogClose>
              {/* Transactions filtered to this invoice's confirmed payments. */}
              <Button render={<Link to={transactions} />} nativeButton={false}>
                View in Transactions
              </Button>
            </DialogFooter>
          </>
        ) : (
          <>
            <DialogHeader>
              <DialogTitle>Delete invoice {invoice.invoice_number}?</DialogTitle>
              <DialogDescription>
                {invoice.counterparty_name} · {formatInvoiceMoney(invoice.total, invoice.currency, businessCurrency)}. The invoice and its
                attached file are removed for good. This can't be undone.
              </DialogDescription>
            </DialogHeader>
            <DialogFooter>
              <DialogClose render={<Button variant="outline" ref={cancel} />} disabled={deleting}>
                Cancel
              </DialogClose>
              <Button variant="destructive" onClick={remove} disabled={deleting || deleted}>
                {deleting ? "Deleting…" : "Delete invoice"}
              </Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
