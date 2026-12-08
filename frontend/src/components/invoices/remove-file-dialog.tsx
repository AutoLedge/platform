import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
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
import { toast } from "@/components/ui/toast";
import { queryClient } from "@/lib/query-client";
import { removeInvoiceFile, type FileProblem } from "@/queries/invoice-files";
import { invoiceQuery } from "@/queries/invoices";
import { describeFileError } from "./invoice-file-actions";

/** "Remove the file from INV-…?" (SPEC-N23 §6). The invoice stays; only its file is deleted. */
export function RemoveFileDialog({
  businessId,
  invoice,
  open,
  onOpenChange,
}: {
  businessId: string;
  invoice: { id: string; invoice_number: string; fileName?: string };
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const [removing, setRemoving] = useState(false);
  const [problem, setProblem] = useState<FileProblem | null>(null);
  // From the row menu there's no file name to hand: read it from the invoice once the dialog opens.
  // Until it arrives (or if it can't), the wording stays "The file".
  const { data: detail } = useQuery({
    ...invoiceQuery(businessId, invoice.id),
    enabled: open && !invoice.fileName,
  });
  const fileName = invoice.fileName ?? detail?.file?.filename;

  async function remove() {
    setRemoving(true);
    setProblem(null);
    try {
      await removeInvoiceFile(queryClient, businessId, invoice.id);
      toast.add({ type: "success", title: `File removed from ${invoice.invoice_number}` });
      onOpenChange(false);
    } catch (error) {
      setProblem(describeFileError(error));
    } finally {
      setRemoving(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent showCloseButton={false}>
        <DialogHeader>
          <DialogTitle>Remove the file from {invoice.invoice_number}?</DialogTitle>
          <DialogDescription>
            {fileName ?? "The file"} will be deleted. The invoice itself isn't affected, and you can attach a
            file again later.
          </DialogDescription>
        </DialogHeader>
        {problem && (
          <p role="alert" className="text-xs text-negative-foreground">
            {problem.title}. {problem.detail}
          </p>
        )}
        <DialogFooter>
          <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
          <Button variant="destructive" onClick={remove} disabled={removing}>
            {removing ? "Removing…" : "Remove file"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
