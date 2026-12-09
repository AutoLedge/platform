// Find match (N24.2; design/n24 → Find-match-dialog): one dialog, two modes. For a transaction it
// lists the invoices it could pay; for an invoice, the transactions that could pay it. One
// Confirm per row with an editable amount, so a payment can be split over several invoices (or
// an invoice paid in parts) one confirm at a time. The dialog stays open after a Confirm.
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useFetcher, useParams } from "react-router";
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { CheckIcon, InfoIcon, SearchXIcon, TriangleAlertIcon, Undo2Icon } from "lucide-react";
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
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/ui/input-group";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toast";
import type { Schemas } from "@/lib/api";
import { currencySymbol, formatMoney, formatShortDate, parseLocalDate } from "@/lib/format";
import { isZeroAmount, trimAmount } from "@/lib/reconciliation";
import { cn } from "@/lib/utils";
import { useBusinessCurrency } from "@/queries/businesses";
import { invoiceCandidatesQuery, transactionCandidatesQuery } from "@/queries/reconciliation";
import type { ReconciliationActionResult, ReconciliationIntent } from "@/routes/reconciliation/reconciliation-actions";

/** What the invoice side needs (the list row and the sheet's detail both fit). */
export type MatchInvoice = Pick<
  Schemas["InvoiceResponse"],
  "id" | "invoice_number" | "counterparty_name" | "direction" | "currency" | "total" | "remaining"
>;
export type MatchTransaction = Pick<
  Schemas["TransactionResponse"],
  "id" | "date" | "amount" | "currency" | "description" | "merchant_name" | "matched_amount" | "reconciliation_status"
>;

export type FindMatchSubject =
  | { kind: "invoice"; invoice: MatchInvoice }
  | { kind: "transaction"; transaction: MatchTransaction };

const MAX_CANDIDATES = 50;

/** Plaid's sign: positive is money out of the account, negative is money in. */
const isOutflow = (amount: string) => !amount.trim().startsWith("-");

export function FindMatchDialog({
  subject,
  open,
  onOpenChange,
  actionPath,
}: {
  subject: FindMatchSubject;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** The route whose action is `reconciliationRouteAction`. */
  actionPath: string;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="gap-0 overflow-hidden p-0 sm:max-w-[780px]">
        {/* Mounted only while open, so the candidates load when the dialog opens. */}
        {open && <FindMatchBody subject={subject} actionPath={actionPath} />}
      </DialogContent>
    </Dialog>
  );
}

function FindMatchBody({ subject, actionPath }: { subject: FindMatchSubject; actionPath: string }) {
  const businessId = useParams().businessId!;
  const businessCurrency = useBusinessCurrency(businessId);
  return subject.kind === "invoice" ? (
    <InvoiceModeBody subject={subject} businessId={businessId} businessCurrency={businessCurrency} actionPath={actionPath} />
  ) : (
    <TransactionModeBody
      subject={subject}
      businessId={businessId}
      businessCurrency={businessCurrency}
      actionPath={actionPath}
    />
  );
}

type ModeProps<S extends FindMatchSubject> = {
  subject: S;
  businessId: string;
  businessCurrency: string;
  actionPath: string;
};

/** Invoice mode: the transactions that could pay this invoice. */
function InvoiceModeBody({
  subject,
  businessId,
  businessCurrency,
  actionPath,
}: ModeProps<Extract<FindMatchSubject, { kind: "invoice" }>>) {
  const query = useQuery(invoiceCandidatesQuery(businessId, subject.invoice.id));
  return (
    <CandidatesLayout subject={subject} businessCurrency={businessCurrency} query={query}>
      {(query.data?.items ?? []).map((candidate) => (
        <CandidateRow
          key={candidate.transaction.id}
          actionPath={actionPath}
          businessCurrency={businessCurrency}
          candidate={candidate}
          invoiceId={subject.invoice.id}
          transactionId={candidate.transaction.id}
          invoiceNumber={subject.invoice.invoice_number}
          currency={subject.invoice.currency}
          side={<TransactionSide transaction={candidate.transaction} businessCurrency={businessCurrency} />}
        />
      ))}
    </CandidatesLayout>
  );
}

/** Transaction mode: the invoices this transaction could pay. */
function TransactionModeBody({
  subject,
  businessId,
  businessCurrency,
  actionPath,
}: ModeProps<Extract<FindMatchSubject, { kind: "transaction" }>>) {
  const query = useQuery(transactionCandidatesQuery(businessId, subject.transaction.id));
  return (
    <CandidatesLayout subject={subject} businessCurrency={businessCurrency} query={query}>
      {(query.data?.items ?? []).map((candidate) => (
        <CandidateRow
          key={candidate.invoice.id}
          actionPath={actionPath}
          businessCurrency={businessCurrency}
          candidate={candidate}
          invoiceId={candidate.invoice.id}
          transactionId={subject.transaction.id}
          invoiceNumber={candidate.invoice.invoice_number}
          currency={candidate.invoice.currency}
          side={<InvoiceSide invoice={candidate.invoice} businessCurrency={businessCurrency} />}
        />
      ))}
    </CandidatesLayout>
  );
}

/** Header, the rule strip, the list or its state, and the footer: the same in both modes. */
function CandidatesLayout({
  subject,
  businessCurrency,
  query,
  children,
}: {
  subject: FindMatchSubject;
  businessCurrency: string;
  query: Pick<UseQueryResult<{ items: unknown[] }>, "data" | "isPending" | "isError" | "isFetching" | "refetch">;
  children: ReactNode;
}) {
  const items = query.data?.items ?? [];
  const forInvoice = subject.kind === "invoice";
  const other = forInvoice ? "payment" : "invoice";

  return (
    <>
      <DialogHeader className="gap-1 border-b border-border px-5 pt-5 pb-4">
        <SubjectHeading subject={subject} businessCurrency={businessCurrency} />
      </DialogHeader>
      <p className="flex items-center gap-2 border-b border-border bg-muted px-5 py-2 text-xs text-muted-foreground">
        <InfoIcon className="size-3.5 flex-none" aria-hidden="true" />
        One confirm per {other}. Pay an invoice in parts, or one payment across several invoices, by lowering the
        amount.
      </p>

      <div className="max-h-[min(60vh,560px)] overflow-y-auto">
        {query.isPending ? (
          <CandidatesSkeleton />
        ) : query.isError ? (
          <Empty className="py-10">
            <EmptyHeader>
              <EmptyMedia variant="icon" className="bg-negative-tint text-destructive">
                <TriangleAlertIcon />
              </EmptyMedia>
              <EmptyTitle>Couldn't load matches</EmptyTitle>
              <EmptyDescription>Check your connection and try again. Nothing has been changed.</EmptyDescription>
            </EmptyHeader>
            <EmptyContent>
              <Button variant="outline" disabled={query.isFetching} onClick={() => void query.refetch()}>
                Try again
              </Button>
            </EmptyContent>
          </Empty>
        ) : items.length === 0 ? (
          <Empty className="py-10">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <SearchXIcon />
              </EmptyMedia>
              <EmptyTitle>{forInvoice ? "No matching payments" : "No matching invoices"}</EmptyTitle>
              <EmptyDescription>{ruleText(subject)}</EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <ul aria-label={forInvoice ? "Payments that could pay this invoice" : "Invoices this payment could pay"}>
            {children}
          </ul>
        )}
      </div>

      <DialogFooter className="m-0 flex-row items-center justify-between gap-4 rounded-none border-t border-border bg-transparent px-5 py-3">
        <p className="text-xs text-muted-foreground">
          {items.length > 0 &&
            (items.length >= MAX_CANDIDATES
              ? "Showing the best 50. "
              : `Showing the ${items.length === 1 ? "best match" : `${items.length} best matches`}. `)}
          {items.length > 0 && ruleText(subject)}
        </p>
        <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
      </DialogFooter>
    </>
  );
}

function SubjectHeading({ subject, businessCurrency }: { subject: FindMatchSubject; businessCurrency: string }) {
  if (subject.kind === "invoice") {
    const { invoice } = subject;
    const money = (value: string) => formatMoney(value, invoice.currency, { businessCurrency });
    return (
      <>
        <DialogTitle className="text-lg font-semibold">Find a payment for {invoice.invoice_number}</DialogTitle>
        <DialogDescription>
          {invoice.counterparty_name} · {invoice.direction === "receivable" ? "Receivable" : "Payable"} ·{" "}
          {money(invoice.remaining)} left of {money(invoice.total)}
        </DialogDescription>
      </>
    );
  }
  const { transaction } = subject;
  const outflow = isOutflow(transaction.amount);
  const money = (value: string) => formatMoney(value, transaction.currency, { unsigned: true, businessCurrency });
  return (
    <>
      <DialogTitle className="text-lg font-semibold">
        Find an invoice for {transaction.merchant_name || transaction.description}
      </DialogTitle>
      <DialogDescription>
        {outflow ? "Money out · pays a payable" : "Money in · pays a receivable"} · {money(transaction.amount)} ·{" "}
        {formatShortDate(parseLocalDate(transaction.date))}
        {transaction.reconciliation_status === "partial" && ` · ${money(transaction.matched_amount)} matched`}
      </DialogDescription>
    </>
  );
}

/** Why a pair can show up at all (Planning §2.2): same currency, matching direction, something left. */
function ruleText(subject: FindMatchSubject) {
  if (subject.kind === "invoice") {
    const { currency, direction } = subject.invoice;
    return direction === "receivable"
      ? `Only payments in ${currency} that came in can pay a receivable, while something is left on both.`
      : `Only payments in ${currency} that went out can pay a payable, while something is left on both.`;
  }
  const { currency, amount } = subject.transaction;
  const inCurrency = currency ? `in ${currency}` : "in the same currency";
  return isOutflow(amount)
    ? `Only payable invoices ${inCurrency} that still have something left can be paid by this payment.`
    : `Only receivable invoices ${inCurrency} that still have something left can be paid by this deposit.`;
}

// ── One candidate ──

type Candidate = Schemas["TransactionCandidate"] | Schemas["InvoiceCandidate"];

function CandidateRow({
  actionPath,
  businessCurrency,
  candidate,
  invoiceId,
  transactionId,
  invoiceNumber,
  currency,
  side,
}: {
  actionPath: string;
  businessCurrency: string;
  candidate: Candidate;
  invoiceId: string;
  transactionId: string;
  invoiceNumber: string;
  currency: string;
  side: React.ReactNode;
}) {
  const fetcher = useFetcher<ReconciliationActionResult>();
  const busy = fetcher.state !== "idle";
  const result = !busy ? fetcher.data : undefined;
  const [amount, setAmount] = useState(() => trimAmount(candidate.suggested_amount));
  const amountId = useId();
  const errorId = useId();
  const existing = candidate.existing_match;
  const nothingLeft = isZeroAmount(candidate.suggested_amount);
  const money = (value: string) => formatMoney(value, currency, { unsigned: true, businessCurrency });

  function submit(payload: ReconciliationIntent) {
    void fetcher.submit(payload, { method: "post", action: actionPath, encType: "application/json" });
  }

  // A confirm is announced once (StrictMode and re-renders reuse the same result object).
  const announced = useRef<ReconciliationActionResult | undefined>(undefined);
  useEffect(() => {
    if (!result?.ok || result.intent !== "confirm" || announced.current === result) return;
    announced.current = result;
    const matched = result.match.amount ?? (result.request.intent === "confirm" ? result.request.amount : "0");
    toast.add({
      type: "success",
      title: `Matched ${formatMoney(matched, currency, { unsigned: true, businessCurrency })} to ${invoiceNumber}`,
    });
  }, [result, currency, businessCurrency, invoiceNumber]);

  // After an unmatch the row may offer Confirm again: start from the new suggested amount.
  const suggested = candidate.suggested_amount;
  const [lastSuggested, setLastSuggested] = useState(suggested);
  if (suggested !== lastSuggested) {
    setLastSuggested(suggested);
    setAmount(trimAmount(suggested));
  }

  const error = result && !result.ok ? result.error : undefined;

  return (
    <li className="flex flex-col gap-2 border-b border-border px-5 py-4 last:border-b-0">
      <div className="flex items-start gap-4 max-sm:flex-col">
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          {side}
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant="brand" className="rounded-xs font-sans">
              Score {candidate.score}
            </Badge>
            {candidate.reasons.map((reason) => (
              <Badge key={reason.code} variant="secondary" className="rounded-xs font-normal">
                {reason.detail}
              </Badge>
            ))}
          </div>
        </div>

        <div className="flex flex-none items-center gap-3 self-center max-sm:self-stretch">
          {existing?.status === "confirmed" ? (
            <>
              <span className="inline-flex items-center gap-1.5 text-[13px] text-positive">
                <CheckIcon className="size-4" aria-hidden="true" />
                Matched {existing.amount ? money(existing.amount) : ""}
              </span>
              <Button
                variant="outline"
                disabled={busy}
                onClick={() => submit({ intent: "unmatch", match_id: existing.id })}
              >
                {busy ? "Unmatching…" : "Unmatch"}
              </Button>
            </>
          ) : existing?.status === "rejected" ? (
            // The API refuses a confirm on a rejected pair (409): undo the rejection first.
            <>
              <span className="text-[13px] text-muted-foreground">Rejected earlier</span>
              <Button
                variant="outline"
                disabled={busy}
                onClick={() => submit({ intent: "unmatch", match_id: existing.id })}
              >
                <Undo2Icon data-icon="inline-start" />
                {busy ? "Undoing…" : "Undo rejection"}
              </Button>
            </>
          ) : nothingLeft ? (
            <>
              <span className="text-[13px] text-muted-foreground">Nothing left to match</span>
              <Button variant="outline" disabled>
                Confirm
              </Button>
            </>
          ) : (
            <form
              className="flex items-end gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                submit({
                  intent: "confirm",
                  invoice_id: invoiceId,
                  transaction_id: transactionId,
                  amount,
                  source: "manual",
                });
              }}
            >
              <div className="flex flex-col gap-1">
                <label htmlFor={amountId} className="text-xs text-muted-foreground">
                  Amount to match
                </label>
                <InputGroup className="w-[136px]">
                  <InputGroupAddon>{currencySymbol(currency, businessCurrency)}</InputGroupAddon>
                  <InputGroupInput
                    id={amountId}
                    inputMode="decimal"
                    autoComplete="off"
                    className="text-right tabular-nums"
                    value={amount}
                    onChange={(event) => setAmount(event.target.value)}
                    aria-invalid={error ? true : undefined}
                    aria-describedby={error ? errorId : undefined}
                  />
                </InputGroup>
              </div>
              <Button type="submit" variant="outline" disabled={busy || amount.trim() === ""}>
                {busy ? "Confirming…" : "Confirm"}
              </Button>
            </form>
          )}
        </div>
      </div>

      {error && (
        <p id={errorId} role="alert" className="flex items-center gap-1.5 text-xs text-destructive">
          <TriangleAlertIcon className="size-3.5 flex-none" aria-hidden="true" />
          {error}
        </p>
      )}
    </li>
  );
}

/** Invoice mode: the candidate transaction. Its amount keeps the bank's sign (+ in, − out). */
function TransactionSide({
  transaction,
  businessCurrency,
}: {
  transaction: Schemas["SuggestionTransaction"];
  businessCurrency: string;
}) {
  const outflow = isOutflow(transaction.amount);
  const money = (value: string) => formatMoney(value, transaction.currency, { unsigned: true, businessCurrency });
  const total = money(transaction.amount);
  const left = money(transaction.remaining);
  return (
    <div className="flex items-start justify-between gap-3">
      <div className="min-w-0">
        <p className="truncate text-sm">
          <span className="text-muted-foreground">{formatShortDate(parseLocalDate(transaction.date))} · </span>
          <span className="font-medium">{transaction.merchant_name || transaction.description}</span>
        </p>
        {transaction.merchant_name && (
          <p className="truncate text-xs text-muted-foreground uppercase">{transaction.description}</p>
        )}
      </div>
      <p className={cn("flex-none text-right font-medium tabular-nums", outflow ? "text-foreground" : "text-positive")}>
        <span className="sr-only">{outflow ? "Money out" : "Money in"} </span>
        {outflow ? "−" : "+"}
        {total}
        {left !== total && <span className="block text-xs font-normal text-muted-foreground">{left} left</span>}
      </p>
    </div>
  );
}

/** Transaction mode: the candidate invoice. */
function InvoiceSide({ invoice, businessCurrency }: { invoice: Schemas["SuggestionInvoice"]; businessCurrency: string }) {
  const money = (value: string) => formatMoney(value, invoice.currency, { businessCurrency });
  return (
    <div className="flex items-start justify-between gap-3">
      <div className="min-w-0">
        <p className="flex min-w-0 items-center gap-2 text-sm">
          <Badge variant="brand" className="rounded-xs">
            {invoice.invoice_number}
          </Badge>
          <span className="truncate font-medium">{invoice.counterparty_name}</span>
        </p>
        <p className="mt-0.5 truncate text-xs text-muted-foreground">
          {invoice.direction === "receivable" ? "Receivable" : "Payable"} · issued{" "}
          {formatShortDate(parseLocalDate(invoice.issue_date))}
          {invoice.due_date && ` · due ${formatShortDate(parseLocalDate(invoice.due_date))}`}
        </p>
      </div>
      <p className="flex-none text-right font-medium tabular-nums">
        {money(invoice.remaining)} left
        <span className="block text-xs font-normal text-muted-foreground">of {money(invoice.total)}</span>
      </p>
    </div>
  );
}

function CandidatesSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading matches">
      {[0, 1, 2].map((i) => (
        <div key={i} className="flex items-center gap-4 border-b border-border px-5 py-4 last:border-b-0">
          <div className="flex flex-1 flex-col gap-2">
            <Skeleton className="h-3.5 w-2/5" />
            <Skeleton className="h-3 w-3/5" />
            <Skeleton className="h-4 w-1/3" />
          </div>
          <Skeleton className="h-8 w-[136px]" />
          <Skeleton className="h-8 w-20" />
        </div>
      ))}
    </div>
  );
}
