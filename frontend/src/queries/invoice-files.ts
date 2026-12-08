// The invoice file calls (SPEC-N23 §6): parse an Excel import, and attach, download and remove the
// stored workbook. Components use these through TanStack mutations or the route actions; they never
// call `apiFetch` themselves. Never log a file's name or the download link (`console.*` included).
import type { QueryClient } from "@tanstack/react-query";
import { ApiError, apiErrorMessage, apiFetch, type Schemas } from "@/lib/api";
import { formatFileSize } from "@/lib/format";
import { invalidateInvoiceData } from "@/queries/invoices";

export const MAX_FILE_BYTES = 5 * 1024 * 1024; // the API's limit, checked here first

/** The downloadable template, served from `public/` under the app's base path. */
export const TEMPLATE_URL = `${import.meta.env.BASE_URL}templates/AutoLedge%20Invoice%20Template%20v1.xlsx`;

const invoicesPath = (businessId: string) => `/businesses/${encodeURIComponent(businessId)}/invoices`;

function multipart(file: File) {
  const body = new FormData();
  body.append("file", file);
  return body;
}

/** Reads an Invoice Template v1 workbook. Saves nothing. */
export function parseInvoiceFile(businessId: string, file: File) {
  return apiFetch<Schemas["InvoiceParseResponse"]>(`${invoicesPath(businessId)}/parse`, {
    method: "POST",
    body: multipart(file),
  });
}

/** Attaches the workbook to the invoice, replacing any earlier file. */
export async function uploadInvoiceFile(client: QueryClient, businessId: string, invoiceId: string, file: File) {
  const info = await apiFetch<Schemas["InvoiceFileInfo"]>(
    `${invoicesPath(businessId)}/${encodeURIComponent(invoiceId)}/file`,
    { method: "POST", body: multipart(file) },
  );
  await invalidateInvoiceData(client, businessId); // `has_file` changed
  return info;
}

export async function removeInvoiceFile(client: QueryClient, businessId: string, invoiceId: string) {
  await apiFetch<void>(`${invoicesPath(businessId)}/${encodeURIComponent(invoiceId)}/file`, { method: "DELETE" });
  await invalidateInvoiceData(client, businessId);
}

/**
 * Asks for a 60-second link and starts the download. The link is a credential: it goes straight
 * to the browser and is never kept, cached or logged. The response names the file, so the page stays.
 */
export async function downloadInvoiceFile(businessId: string, invoiceId: string) {
  const link = await apiFetch<Schemas["InvoiceFileDownload"]>(
    `${invoicesPath(businessId)}/${encodeURIComponent(invoiceId)}/file`,
  );
  window.location.assign(link.url);
}

/** What went wrong with a chosen file, in two lines, for the drop area or the file row. */
export type FileProblem = { title: string; detail?: string; template?: boolean };

/** The browser's checks, before anything is sent. `use` is "imported" or "attached". */
export function checkXlsx(file: File, use: "imported" | "attached"): FileProblem | null {
  if (!file.name.toLowerCase().endsWith(".xlsx"))
    return { title: `Only .xlsx files can be ${use}`, detail: "Checked before upload, so nothing was sent." };
  if (file.size > MAX_FILE_BYTES)
    return { title: "That file is over 5 MB", detail: `It's ${formatFileSize(file.size)}. Choose a smaller .xlsx file.` };
  return null;
}

/** The server's refusal of a file (413, 422, 502) in the spec's words; anything else is re-thrown. */
export function fileRefusal(error: unknown): FileProblem {
  if (!(error instanceof ApiError)) throw error;
  const message = apiErrorMessage(error, "");
  if (error.status === 413) return { title: "That file is over 5 MB", detail: "Choose a smaller .xlsx file." };
  if (error.status === 422 && message.startsWith("This isn't the AutoLedge invoice template"))
    return {
      title: "That isn't the AutoLedge invoice template",
      detail: "Download the template, fill it in, and import that file.",
      template: true,
    };
  if (error.status === 422) return { title: "That file couldn't be read", detail: message || undefined };
  if (error.status === 502 || error.status === 0 || error.status >= 500)
    return { title: "The file service didn't answer", detail: "Nothing was changed. Try again in a moment." };
  throw error;
}
