// File actions shared by the list, the row menu, the sheet and the route actions (SPEC-N23 §6–§7):
// they call the file API, refresh the invoice data and say what happened in a toast.
import { toast } from "@/components/ui/toast";
import { queryClient } from "@/lib/query-client";
import {
  downloadInvoiceFile,
  fileRefusal,
  uploadInvoiceFile,
  type FileProblem,
} from "@/queries/invoice-files";
import { getPendingFile, setPendingFile } from "./pending-files";

/** A refusal in words; an unexpected error (a bug, a 404) gets a plain retry message instead. */
export function describeFileError(error: unknown): FileProblem {
  try {
    return fileRefusal(error);
  } catch {
    return { title: "Something went wrong with the file", detail: "Nothing was changed. Try again." };
  }
}

/** Starts the download; a failure toasts with Retry (it stays until dismissed). */
export async function startDownload(businessId: string, invoiceId: string) {
  try {
    await downloadInvoiceFile(businessId, invoiceId);
  } catch {
    const id = toast.add({
      type: "error",
      title: "Couldn't prepare the download. Try again.",
      timeout: 0,
      actionProps: {
        children: "Retry",
        onClick: () => {
          toast.close(id);
          void startDownload(businessId, invoiceId);
        },
      },
    });
  }
}

// The open "couldn't be attached" toast for each invoice, so a successful retry can close it.
const attachToasts = new Map<string, string>();

/** The invoice is saved but its file isn't: a toast with Retry that stays until dismissed. */
export function showAttachFailed(businessId: string, invoiceId: string, invoiceNumber: string) {
  const previous = attachToasts.get(invoiceId);
  if (previous) toast.close(previous);
  const id = toast.add({
    type: "warning",
    title: "Invoice saved, but the file couldn't be attached",
    timeout: 0,
    actionProps: {
      children: "Retry",
      onClick: () => void retryAttach(businessId, invoiceId, invoiceNumber),
    },
    onClose: () => attachToasts.delete(invoiceId),
  });
  attachToasts.set(invoiceId, id);
}

/** Uploads the file kept after a failed attach. Returns the problem when it fails again. */
export async function retryAttach(
  businessId: string,
  invoiceId: string,
  invoiceNumber: string,
): Promise<FileProblem | null> {
  const pending = getPendingFile(invoiceId);
  if (!pending) return null;
  try {
    await uploadInvoiceFile(queryClient, businessId, invoiceId, pending.file);
  } catch (error) {
    return describeFileError(error);
  }
  setPendingFile(invoiceId, undefined);
  const open = attachToasts.get(invoiceId);
  if (open) toast.close(open);
  toast.add({ type: "success", title: `File attached to ${invoiceNumber}` });
  return null;
}
