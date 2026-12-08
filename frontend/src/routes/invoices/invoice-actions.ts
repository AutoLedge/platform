import type { ActionFunctionArgs, LoaderFunctionArgs, ShouldRevalidateFunctionArgs } from "react-router";
import {
  DUE_BEFORE_ISSUE_MESSAGE,
  DUPLICATE_MESSAGE,
  FIELD_ORDER,
  TOTAL_MESSAGE,
  readInvoiceForm,
  sameDecimal,
  validateInvoiceForm,
  type DeleteInvoiceResult,
  type InvoiceActionData,
  type InvoiceFormErrors,
  type InvoiceFormValues,
} from "@/components/invoices/invoice-form-model";
import { showAttachFailed } from "@/components/invoices/invoice-file-actions";
import { setPendingFile } from "@/components/invoices/pending-files";
import { toast } from "@/components/ui/toast";
import { ApiError, apiErrorDetail, apiErrorMessage, apiFetch, type Schemas } from "@/lib/api";
import { formatInvoiceMoney } from "@/lib/format";
import { queryClient } from "@/lib/query-client";
import { businessCurrencyFor } from "@/queries/businesses";
import { uploadInvoiceFile } from "@/queries/invoice-files";
import { invalidateInvoiceData, invoiceQuery } from "@/queries/invoices";

// `/b/:businessId/invoices/new` and `/b/:businessId/invoices/:invoiceId`: the sheet over the list.
// A successful save returns `{ saved: true }` rather than redirecting: the sheet then slides out
// and goes back to the list itself (replacing the form's history entry), so the close animation
// plays. A redirect would unmount the sheet mid-slide.

const invoicesPath = (businessId: string) => `/businesses/${encodeURIComponent(businessId)}/invoices`;

// The edit sheet needs the invoice before it opens. 404 (or another business's id) → error page.
export async function invoiceLoader({ params }: LoaderFunctionArgs) {
  await queryClient.ensureQueryData(invoiceQuery(params.businessId!, params.invoiceId!));
  return null;
}

/** Field errors from a FastAPI 422 list; `loc` is ["body", "<field>"] or ["body"] for the model. */
function validationErrors(detail: unknown): InvoiceFormErrors {
  const errors: InvoiceFormErrors = {};
  if (!Array.isArray(detail)) return errors;
  for (const item of detail) {
    if (!item || typeof item !== "object") continue;
    const loc: unknown[] = Array.isArray(item.loc) ? item.loc : [];
    const msg = typeof item.msg === "string" ? item.msg : "";
    const field = FIELD_ORDER.find((name) => name === loc[1]);
    if (field === "total") errors.total = TOTAL_MESSAGE;
    else if (field) errors[field] ??= msg.replace(/^Value error, /, "");
    else if (msg.includes("due_date")) errors.due_date = DUE_BEFORE_ISSUE_MESSAGE;
  }
  return errors;
}

/** Expected refusals become messages on the form; anything else goes to the error page. */
function refusal(
  error: unknown,
  matched?: { amount: string; currency: string; businessCurrency: string },
): InvoiceActionData {
  if (!(error instanceof ApiError)) throw error;
  const { message, code, invoice_id } = apiErrorDetail(error);
  if (error.status === 409) {
    // The code (object detail, with the existing invoice) or, when the API couldn't find that
    // invoice any more, the plain text: the message alone then.
    if (code === "duplicate_invoice_number" || message.startsWith("An invoice with this number"))
      return { errors: { invoice_number: DUPLICATE_MESSAGE }, duplicateInvoiceId: invoice_id };
    if (message.startsWith("Total can't be below")) {
      const amount = matched ? ` (${formatInvoiceMoney(matched.amount, matched.currency, matched.businessCurrency)})` : "";
      return { errors: { total: `Total can't be below the amount already matched${amount}.` } };
    }
    if (message.startsWith("Direction and currency")) return { errors: { direction: `${message}.` } };
    return { errors: {}, formError: message || "That change was refused." };
  }
  if (error.status === 422) {
    if (message.startsWith("Due date can't be before")) return { errors: { due_date: DUE_BEFORE_ISSUE_MESSAGE } };
    const errors = validationErrors(error.detail);
    if (Object.keys(errors).length) return { errors };
    return { errors: {}, formError: message || "Some details weren't accepted." };
  }
  throw error;
}

const SAVED = { errors: {}, saved: true } as const satisfies InvoiceActionData;

/** The file sent with the form (multipart), if one was chosen. */
function formFile(form: FormData): File | null {
  const file = form.get("file");
  return file instanceof File && file.size > 0 ? file : null;
}

/**
 * After the invoice is saved: attach its file. A failed upload rolls nothing back (Sebastian,
 * 2026-12-07): the file waits under the invoice's id, a toast offers Retry until dismissed, and the
 * sheet shows this invoice with the same Retry.
 */
async function savedWithFile(
  businessId: string,
  invoice: Schemas["InvoiceDetail"],
  file: File | null,
): Promise<InvoiceActionData> {
  if (!file) {
    toast.add({ type: "success", title: `Invoice ${invoice.invoice_number} saved` });
    return SAVED;
  }
  try {
    await uploadInvoiceFile(queryClient, businessId, invoice.id, file);
  } catch {
    setPendingFile(invoice.id, { file, kind: "attach-failed" });
    showAttachFailed(businessId, invoice.id, invoice.invoice_number);
    return { errors: {}, attachFailed: { invoiceId: invoice.id } };
  }
  setPendingFile(invoice.id, undefined);
  toast.add({ type: "success", title: "Invoice saved and file attached" });
  return SAVED;
}

export async function createInvoiceAction({ request, params }: ActionFunctionArgs) {
  const businessId = params.businessId!;
  const form = await request.formData();
  const values = readInvoiceForm(form);
  const errors = validateInvoiceForm(values);
  if (Object.keys(errors).length) return { errors } satisfies InvoiceActionData;

  let invoice: Schemas["InvoiceDetail"];
  try {
    invoice = await apiFetch<Schemas["InvoiceDetail"]>(invoicesPath(businessId), {
      method: "POST",
      json: {
        counterparty_name: values.counterparty_name,
        direction: values.direction,
        invoice_number: values.invoice_number,
        issue_date: values.issue_date,
        due_date: values.due_date || null,
        currency: values.currency,
        total: values.total,
        notes: values.notes || null,
      } satisfies Schemas["InvoiceCreate"],
    });
  } catch (error) {
    return refusal(error);
  }

  // Refresh after the invoice save itself, whatever happens to the file.
  await invalidateInvoiceData(queryClient, businessId);
  return savedWithFile(businessId, invoice, formFile(form));
}

/** Only what changed: the API treats every field sent as a change (null clears due date and notes). */
function changes(values: InvoiceFormValues, current: Schemas["InvoiceDetail"]): Schemas["InvoiceUpdate"] {
  const patch: Schemas["InvoiceUpdate"] = {};
  if (values.counterparty_name !== current.counterparty_name) patch.counterparty_name = values.counterparty_name;
  if (values.direction !== current.direction) patch.direction = values.direction;
  if (values.invoice_number !== current.invoice_number) patch.invoice_number = values.invoice_number;
  if (values.issue_date !== current.issue_date) patch.issue_date = values.issue_date;
  if (values.due_date !== (current.due_date ?? "")) patch.due_date = values.due_date || null;
  if (values.currency !== current.currency) patch.currency = values.currency;
  if (!sameDecimal(values.total, current.total)) patch.total = values.total;
  if (values.notes !== (current.notes ?? "")) patch.notes = values.notes || null;
  return patch;
}

/**
 * `DELETE` on `/invoices/:invoiceId` (the delete dialog's fetcher, from the list or the sheet).
 * 409 means the invoice still has a confirmed match: the dialog explains how to unmatch it.
 */
async function deleteInvoice(businessId: string, invoiceId: string): Promise<DeleteInvoiceResult> {
  try {
    await apiFetch<void>(`${invoicesPath(businessId)}/${encodeURIComponent(invoiceId)}`, { method: "DELETE" });
  } catch (error) {
    if (error instanceof ApiError && error.status === 409)
      return { refused: apiErrorMessage(error, "Unmatch this invoice before deleting it") };
    throw error;
  }
  await invalidateInvoiceData(queryClient, businessId);
  toast.add({ type: "success", title: "Invoice deleted" });
  return { deleted: true };
}

/** The edit route's action: `DELETE` deletes the invoice, anything else saves the form. */
export async function invoiceAction(args: ActionFunctionArgs) {
  if (args.request.method === "DELETE") return deleteInvoice(args.params.businessId!, args.params.invoiceId!);
  return updateInvoiceAction(args);
}

/** After a delete, don't reload the (now missing) invoice while its sheet slides out. */
export function invoiceShouldRevalidate({ actionResult, defaultShouldRevalidate }: ShouldRevalidateFunctionArgs) {
  if (actionResult && typeof actionResult === "object" && "deleted" in actionResult) return false;
  return defaultShouldRevalidate;
}

async function updateInvoiceAction({ request, params }: ActionFunctionArgs) {
  const businessId = params.businessId!;
  const invoiceId = params.invoiceId!;
  const form = await request.formData();
  const values = readInvoiceForm(form);
  const errors = validateInvoiceForm(values);
  if (Object.keys(errors).length) return { errors } satisfies InvoiceActionData;
  const file = formFile(form);

  const current = await queryClient.ensureQueryData(invoiceQuery(businessId, invoiceId));
  const patch = changes(values, current);
  // No field changed: the API refuses an empty update. A chosen file may still need attaching.
  if (Object.keys(patch).length === 0) return file ? savedWithFile(businessId, current, file) : SAVED;

  let invoice: Schemas["InvoiceDetail"];
  try {
    invoice = await apiFetch<Schemas["InvoiceDetail"]>(`${invoicesPath(businessId)}/${encodeURIComponent(invoiceId)}`, {
      method: "PATCH",
      json: patch,
    });
  } catch (error) {
    const businessCurrency = await businessCurrencyFor(businessId);
    return refusal(error, { amount: current.amount_matched, currency: current.currency, businessCurrency });
  }

  await invalidateInvoiceData(queryClient, businessId);
  return savedWithFile(businessId, invoice, file);
}
