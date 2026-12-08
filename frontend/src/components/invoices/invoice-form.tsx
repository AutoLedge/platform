// The create / edit form inside the invoice sheet (SPEC-N23 §5, InvFormNew 1–3, InvFormEdit A–B).
// The route actions save it; their expected refusals come back here as field messages.
import { useEffect, useEffectEvent, useRef, useState } from "react";
import { Form, Link, useActionData, useLocation, useNavigation, useSubmit } from "react-router";
import {
  ArrowDownLeftIcon,
  ArrowUpRightIcon,
  CircleAlertIcon,
  InfoIcon,
  LockIcon,
  Trash2Icon,
  TriangleAlertIcon,
  WandSparklesIcon,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { Schemas } from "@/lib/api";
import { currencyOptions } from "@/lib/currencies";
import { formatInvoiceMoney as money } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useBusinessCurrency } from "@/queries/businesses";
import { invoiceTransactionsPath } from "@/queries/transactions";
import { CounterpartyField } from "./counterparty-field";
import { DateField } from "./date-field";
import { FileDropzone } from "./file-dropzone";
import { FileSection } from "./file-section";
import { FormField } from "./form-field";
import { fieldControlClass, selectClass } from "./form-styles";
import {
  INVOICE_FORM_ID,
  LIMITS,
  emptyInvoiceValues,
  sameValues,
  suggestInvoiceNumber,
  valuesFromInvoice,
  type InvoiceActionData,
  type InvoiceField,
  type InvoiceFormErrors,
  type InvoiceFormValues,
} from "./invoice-form-model";
import { retryAttach } from "./invoice-file-actions";
import { OverwriteDialog } from "./overwrite-dialog";
import { getPendingFile, setPendingFile, usePendingFile } from "./pending-files";
import { useInvoiceImport, type ImportReview } from "./use-invoice-import";

type Invoice = Schemas["InvoiceDetail"];

/** "$1,200.00 of $2,850.00 matched", what's left, and where the matching transaction is. */
function PaymentSummary({ businessId, invoice }: { businessId: string; invoice: Invoice }) {
  const businessCurrency = useBusinessCurrency(businessId);
  // A display ratio for the bar only; the amounts shown are the API's own strings.
  const share = Math.min(100, Math.max(0, (Number(invoice.amount_matched) / Number(invoice.total)) * 100));
  return (
    <div className="flex flex-col gap-2 rounded-md border border-border bg-background px-3 py-2.5">
      <div className="flex items-baseline justify-between gap-3">
        <p>
          <span className="font-mono font-semibold">{money(invoice.amount_matched, invoice.currency, businessCurrency)}</span>
          <span className="text-muted-foreground"> of {money(invoice.total, invoice.currency, businessCurrency)} matched</span>
        </p>
        <p className="shrink-0">
          <span className="font-mono font-semibold">{money(invoice.remaining, invoice.currency, businessCurrency)}</span>
          <span className="text-muted-foreground"> left</span>
        </p>
      </div>
      <div className="h-1 overflow-hidden rounded-full bg-surface-hover" aria-hidden="true">
        <div className="h-full rounded-full bg-primary" style={{ width: `${share}%` }} />
      </div>
      <div className="flex items-baseline justify-between gap-3">
        <p className="text-xs text-muted-foreground">
          {invoice.matched_transaction_count > 0 &&
            `${invoice.matched_transaction_count} ${invoice.matched_transaction_count === 1 ? "transaction" : "transactions"} matched`}
        </p>
        <Button
          variant="link"
          size="sm"
          className="h-auto px-0 underline"
          render={<Link to={invoiceTransactionsPath(businessId, invoice.id)} />}
          nativeButton={false}
        >
          View in Transactions
        </Button>
      </div>
    </div>
  );
}

function ErrorSummary({ count, message }: { count: number; message?: string }) {
  return (
    <div role="alert" className="flex items-start gap-2 rounded-md bg-negative-tint px-3 py-2.5 text-negative-foreground">
      <CircleAlertIcon className="mt-0.5 size-4 flex-none" aria-hidden="true" />
      <p>
        <strong className="font-semibold">Nothing was saved.</strong>{" "}
        {message ??
          `Fix the ${count === 1 ? "thing" : `${count} things`} marked below and save again.`}
      </p>
    </div>
  );
}

/** "Read from X. 2 things to check, marked below. Nothing is saved until you press Save." */
function ReadBanner({ review }: { review: ImportReview }) {
  const count = Object.values(review.warnings).filter(Boolean).length + (review.totalNotes.length ? 1 : 0);
  return (
    <div role="status" className="flex items-start gap-2 rounded-md bg-secondary px-3 py-2.5 text-secondary-foreground">
      <InfoIcon className="mt-0.5 size-4 flex-none" aria-hidden="true" />
      <div>
        <p>
          <strong className="font-semibold">Read from {review.fileName}.</strong>{" "}
          {count > 0 && `${count} ${count === 1 ? "thing" : "things"} to check, marked below. `}
          Nothing is saved until you press Save.
        </p>
        {review.general.map((message) => (
          <p key={message} className="mt-1">
            <strong className="font-semibold">Check:</strong> {message}
          </p>
        ))}
      </div>
    </div>
  );
}

/** The invoice was saved but its file wasn't attached (InvFormEdit C). */
function AttachFailedBanner({ onRetry, retrying }: { onRetry: () => void; retrying: boolean }) {
  return (
    <div role="alert" className="flex items-start gap-2 rounded-md bg-negative-tint px-3 py-2.5 text-negative-foreground">
      <TriangleAlertIcon className="mt-0.5 size-4 flex-none" aria-hidden="true" />
      <p className="flex-1">
        <strong className="font-semibold">Invoice saved, but the file couldn't be attached.</strong> Your invoice is
        safe. Try the upload again.
      </p>
      <Button type="button" variant="outline" size="sm" onClick={onRetry} disabled={retrying}>
        {retrying ? "Retrying…" : "Retry"}
      </Button>
    </div>
  );
}

export function InvoiceForm({
  businessId,
  invoice,
  onCancel,
  onDelete,
  onDirtyChange,
}: {
  businessId: string;
  invoice?: Invoice;
  onCancel: () => void;
  /** Edit only: opens the delete dialog, which the sheet owns. */
  onDelete?: () => void;
  onDirtyChange: (dirty: boolean) => void;
}) {
  const { pathname, search } = useLocation();
  const navigation = useNavigation();
  const saving = navigation.state !== "idle" && navigation.formData !== undefined;
  const actionData = useActionData() as InvoiceActionData | undefined;
  const formRef = useRef<HTMLFormElement>(null);

  const submit = useSubmit();
  const businessCurrency = useBusinessCurrency(businessId);
  // An invoice being edited keeps its own currency; a new one starts in the business currency.
  const [initial] = useState<InvoiceFormValues>(() =>
    invoice ? valuesFromInvoice(invoice) : emptyInvoiceValues(businessCurrency),
  );
  const [values, setValues] = useState(initial);
  // Fields typed in by hand since the form opened or the last import: the overwrite prompt names them.
  const [typed, setTyped] = useState<ReadonlySet<InvoiceField>>(new Set());
  const set = <K extends InvoiceField>(name: K, value: InvoiceFormValues[K]) => {
    setValues((current) => ({ ...current, [name]: value }));
    setErrors((current) => (current[name] ? { ...current, [name]: undefined } : current));
    setTyped((current) => (current.has(name) ? current : new Set(current).add(name)));
    importer.clearWarning(name);
  };

  // A file chosen for this form waits here until Save ("new", or the invoice's id).
  const pendingKey = invoice?.id ?? "new";
  const pending = usePendingFile(pendingKey);
  const importer = useInvoiceImport({
    businessId,
    pendingKey,
    isEdit: Boolean(invoice),
    values,
    setValues,
    typed,
    locked: invoice && Number(invoice.amount_matched) > 0 ? ["direction", "currency"] : [],
    onApplied: (filled) => {
      setTyped(new Set());
      setErrors((current) => {
        const next = { ...current };
        for (const name of filled) delete next[name];
        return next;
      });
    },
  });
  const review = importer.review;

  // The row menu's "Replace file…" hands its file over through the store: read it once the sheet opens.
  const readIncoming = useEffectEvent(() => {
    const incoming = getPendingFile(pendingKey);
    if (incoming?.kind !== "incoming") return;
    setPendingFile(pendingKey, undefined);
    void importer.chooseFile(incoming.file, "file");
  });
  useEffect(() => readIncoming(), []);

  const [retrying, setRetrying] = useState(false);
  const [retryError, setRetryError] = useState<string | null>(null);
  async function retry() {
    if (!invoice) return;
    setRetrying(true);
    const problem = await retryAttach(businessId, invoice.id, invoice.invoice_number);
    setRetryError(problem ? [problem.title, problem.detail].filter(Boolean).join(". ") : null);
    setRetrying(false);
  }

  // Each submit's errors show until their field is changed.
  const [submitted, setSubmitted] = useState(actionData);
  const [errors, setErrors] = useState<InvoiceFormErrors>(actionData?.errors ?? {});
  if (actionData !== submitted) {
    setSubmitted(actionData);
    setErrors(actionData?.errors ?? {});
  }

  // A chosen file is a change too; a failed attach isn't (the invoice is saved, Retry stays in the toast).
  const fileChanged = pending !== undefined && pending.kind !== "attach-failed";
  const dirty = !sameValues(values, initial) || fileChanged;
  useEffect(() => onDirtyChange(dirty), [dirty, onDirtyChange]);

  // After a refused submit, focus goes to the first field marked invalid.
  useEffect(() => {
    if (!actionData) return;
    formRef.current?.querySelector<HTMLElement>('[aria-invalid="true"], [data-invalid] button:not(:disabled)')?.focus();
  }, [actionData]);

  const locked = Boolean(invoice && Number(invoice.amount_matched) > 0);
  const party = values.direction === "receivable" ? "customer" : "vendor";
  // New receivables only: an existing invoice already has its number.
  const canSuggest = !invoice && values.direction === "receivable";
  const currencies = currencyOptions(values.currency);
  const errorCount = Object.keys(actionData?.errors ?? {}).length;
  // The invoice that already has this number, while the duplicate error shows (and isn't this one).
  const duplicateOf =
    submitted?.duplicateInvoiceId && submitted.duplicateInvoiceId !== invoice?.id ? submitted.duplicateInvoiceId : undefined;

  return (
    <Form
      id={INVOICE_FORM_ID}
      ref={formRef}
      method="post"
      action={`${pathname}${search}`}
      replace
      noValidate
      onSubmit={(event) => {
        // Multipart, so the waiting file goes up with the invoice (attached after it is saved).
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        if (pending && pending.kind !== "incoming") data.set("file", pending.file);
        submit(data, { method: "post", action: `${pathname}${search}`, encType: "multipart/form-data", replace: true });
      }}
      className="flex min-h-0 flex-1 flex-col"
    >
      <div className="flex flex-1 flex-col gap-4 overflow-y-auto px-5 pt-4 pb-5">
        {(errorCount > 0 || actionData?.formError) && (
          <ErrorSummary count={errorCount} message={errorCount ? undefined : actionData?.formError} />
        )}
        {pending?.kind === "attach-failed" && <AttachFailedBanner onRetry={retry} retrying={retrying} />}
        {retryError && (
          <p role="alert" className="-mt-2 text-xs text-negative-foreground">
            {retryError}
          </p>
        )}
        {review && !review.notTemplate && <ReadBanner review={review} />}
        {!invoice && !pending && (
          <FileDropzone
            onFile={(file) => void importer.chooseFile(file, "dropzone")}
            readingName={importer.reading?.source === "dropzone" ? importer.reading.name : undefined}
            problem={importer.problem?.source === "dropzone" ? importer.problem : null}
          />
        )}
        {invoice && locked && <PaymentSummary businessId={businessId} invoice={invoice} />}

        <FormField
          id="invoice-direction"
          label="Direction"
          labelFor={false}
          locked={locked}
          error={errors.direction}
          warning={review?.warnings.direction}
          helper={locked ? undefined : "Payable: a bill you pay. Receivable: an invoice you issue."}
        >
          {(control) => (
            <div
              data-invalid={control["aria-invalid"]}
              className={cn(
                "rounded-md border border-transparent",
                (control["aria-invalid"] || control["data-warning"]) && "border-destructive",
              )}
            >
              <input type="hidden" name="direction" value={values.direction} />
              <ToggleGroup
                aria-labelledby="invoice-direction-label"
                aria-describedby={control["aria-describedby"]}
                value={[values.direction]}
                onValueChange={(next: string[]) => {
                  const direction = next[0];
                  if (direction === "payable" || direction === "receivable") set("direction", direction);
                }}
                disabled={locked}
                spacing={0.5}
                className="w-full rounded-md bg-surface-hover p-0.5"
              >
                <ToggleGroupItem value="payable" className="flex-1 rounded-sm">
                  <ArrowUpRightIcon className="size-3.5" aria-hidden="true" />
                  Payable
                </ToggleGroupItem>
                <ToggleGroupItem value="receivable" className="flex-1 rounded-sm">
                  <ArrowDownLeftIcon className="size-3.5" aria-hidden="true" />
                  Receivable
                </ToggleGroupItem>
              </ToggleGroup>
            </div>
          )}
        </FormField>

        <FormField
          id="invoice-counterparty"
          label={party === "customer" ? "Customer" : "Vendor"}
          error={errors.counterparty_name}
          warning={review?.warnings.counterparty_name}
          helper={
            review?.counterpartyFromFile
              ? `Taken from the ${party === "customer" ? "Buyer" : "Seller"} on the invoice. A new ${party} is added when you save.`
              : "The other party. Type a new name to add them."
          }
        >
          {(control) => (
            <CounterpartyField
              businessId={businessId}
              control={control}
              party={party}
              direction={values.direction}
              value={values.counterparty_name}
              onChange={(value) => set("counterparty_name", value)}
            />
          )}
        </FormField>

        <FormField
          id="invoice-number"
          label="Invoice number"
          error={
            errors.invoice_number && duplicateOf ? (
              <span>
                {errors.invoice_number}{" "}
                <Link
                  to={{ pathname: `/b/${businessId}/invoices/${encodeURIComponent(duplicateOf)}`, search }}
                  className="font-medium text-foreground underline underline-offset-2"
                >
                  View it
                </Link>
              </span>
            ) : (
              errors.invoice_number
            )
          }
          warning={review?.warnings.invoice_number}
          helper={
            canSuggest ? "Your own numbering. Suggest fills a date-based number you can change." : undefined
          }
        >
          {(control) => (
            <div className="relative">
              <Input
                {...control}
                name="invoice_number"
                value={values.invoice_number}
                onChange={(event) => set("invoice_number", event.target.value)}
                maxLength={LIMITS.invoice_number}
                placeholder="INV-2026-0147"
                autoComplete="off"
                className={cn(fieldControlClass, "font-mono", canSuggest && "pr-24")}
              />
              {canSuggest && (
                // Receivables only: a payable's number is the vendor's, printed on their bill.
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="absolute top-1/2 right-1 -translate-y-1/2 text-muted-foreground"
                  aria-label="Suggest an invoice number"
                  onClick={() => set("invoice_number", suggestInvoiceNumber())}
                >
                  <WandSparklesIcon data-icon="inline-start" />
                  Suggest
                </Button>
              )}
            </div>
          )}
        </FormField>

        <div className="grid grid-cols-2 gap-3">
          <FormField
            id="invoice-issue-date"
            label="Issue date"
            error={errors.issue_date}
            warning={review?.warnings.issue_date}
          >
            {(control) => (
              <DateField
                control={control}
                name="issue_date"
                label="Issue date"
                value={values.issue_date}
                onChange={(value) => set("issue_date", value)}
              />
            )}
          </FormField>
          <FormField
            id="invoice-due-date"
            label="Due date"
            optional
            error={errors.due_date}
            warning={review?.warnings.due_date}
          >
            {(control) => (
              <DateField
                control={control}
                name="due_date"
                label="Due date"
                value={values.due_date}
                onChange={(value) => set("due_date", value)}
              />
            )}
          </FormField>
        </div>

        <div className="grid grid-cols-[140px_1fr] gap-3">
          <FormField
            id="invoice-currency"
            label="Currency"
            locked={locked}
            error={errors.currency}
            warning={review?.warnings.currency}
          >
            {(control) => (
              <>
                {/* A disabled select isn't submitted: the locked value still goes with the form. */}
                {locked && <input type="hidden" name="currency" value={values.currency} />}
                <select
                  {...control}
                  name={locked ? undefined : "currency"}
                  value={values.currency}
                  onChange={(event) => set("currency", event.target.value)}
                  disabled={locked}
                  className={selectClass}
                >
                  {currencies.map((code) => (
                    <option key={code} value={code}>
                      {code}
                    </option>
                  ))}
                </select>
              </>
            )}
          </FormField>
          <FormField
            id="invoice-total"
            label="Total"
            error={errors.total}
            warning={
              review?.warnings.total || review?.totalNotes.length
                ? [review.warnings.total, ...review.totalNotes].filter(Boolean).join(" ")
                : undefined
            }
            helper={
              locked && invoice
                ? `Total can't be below the amount already matched (${money(invoice.amount_matched, invoice.currency, businessCurrency)}).`
                : undefined
            }
          >
            {(control) => (
              <Input
                {...control}
                name="total"
                value={values.total}
                onChange={(event) => set("total", event.target.value)}
                inputMode="decimal"
                placeholder="0.00"
                autoComplete="off"
                className={cn(fieldControlClass, "text-right font-mono tabular-nums")}
              />
            )}
          </FormField>
        </div>

        {locked && (
          <p className="-mt-1 flex items-start gap-1.5 text-xs/4 text-muted-foreground">
            <LockIcon className="mt-px size-3.5 flex-none" aria-hidden="true" />
            Direction and currency can't change once the invoice is matched. To change them, unmatch its
            transaction first on the Transactions page.
          </p>
        )}

        <FormField id="invoice-notes" label="Notes" optional error={errors.notes} warning={review?.warnings.notes}>
          {(control) => (
            <Textarea
              {...control}
              name="notes"
              value={values.notes}
              onChange={(event) => set("notes", event.target.value)}
              rows={3}
              maxLength={LIMITS.notes}
              className="min-h-16 resize-y data-warning:border-destructive aria-invalid:ring-1 aria-invalid:ring-destructive"
            />
          )}
        </FormField>

        <FileSection
          businessId={businessId}
          invoice={invoice}
          pendingKey={pendingKey}
          pending={pending}
          readingName={importer.reading?.source === "file" ? importer.reading.name : undefined}
          problem={importer.problem?.source === "file" ? importer.problem : null}
          notTemplate={Boolean(review?.notTemplate)}
          onChoose={(file) => void importer.chooseFile(file, "file")}
        />
      </div>

      {importer.prompt && (
        <OverwriteDialog
          fileName={importer.prompt.file.name}
          fields={importer.prompt.conflicts}
          typed={importer.prompt.typed}
          onKeep={() => importer.resolvePrompt(false)}
          onReplace={() => importer.resolvePrompt(true)}
        />
      )}

      <div className="flex items-center gap-2 border-t border-border bg-background px-5 py-3">
        {invoice && onDelete && (
          <Button type="button" variant="outline" size="lg" className="text-destructive" onClick={onDelete}>
            <Trash2Icon data-icon="inline-start" />
            Delete invoice
          </Button>
        )}
        <span className="flex-1" />
        <Button type="button" variant="outline" size="lg" onClick={onCancel}>
          Cancel
        </Button>
        {/* Once saved, the sheet is sliding out: no second submit. */}
        <Button type="submit" size="lg" disabled={saving || actionData?.saved || importer.reading !== null}>
          {saving ? "Saving…" : invoice ? "Save changes" : "Save invoice"}
        </Button>
      </div>
    </Form>
  );
}
