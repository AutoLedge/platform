// Reconciliation page, "Discrepancies" and "Resolved" views. Discrepancies are computed by the API
// on each read; each shows the numbers behind it so it can be judged before it is resolved. Every
// write goes through the reconciliation route action, which refreshes the summary and the lists.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useFetcher } from "react-router";
import { useQuery } from "@tanstack/react-query";
import {
  CheckIcon,
  CircleAlertIcon,
  CopyIcon,
  HistoryIcon,
  RotateCcwIcon,
  TrendingUpIcon,
  TriangleAlertIcon,
  type LucideIcon,
} from "lucide-react";
import { InvoiceLine, ListFooter, ListSkeleton, LoadError } from "@/components/reconciliation/reconciliation-list";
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
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import type { Schemas } from "@/lib/api";
import { formatMoney, formatShortDate, parseLocalDate } from "@/lib/format";
import {
  RESOLUTION_ACTION_TEXT,
  discrepancyGapText,
  discrepancyKindText,
  isOutflow,
  trimAmount,
} from "@/lib/reconciliation";
import { cn } from "@/lib/utils";
import { useBusinessCurrency } from "@/queries/businesses";
import { discrepanciesQuery, discrepancyResolutionsQuery } from "@/queries/reconciliation";
import type { ReconciliationActionResult, ReconciliationIntent } from "@/routes/reconciliation/reconciliation-actions";

type Discrepancy = Schemas["DiscrepancyResponse"];
type Action = Schemas["ResolutionAction"];

const KIND_ICON: Record<Discrepancy["kind"], LucideIcon> = {
  short_paid: TriangleAlertIcon,
  overpaid: TriangleAlertIcon,
  overdue_unpaid: CircleAlertIcon,
  duplicate_invoice: CopyIcon,
  duplicate_payment: CopyIcon,
  unusual_transaction: TrendingUpIcon,
};

const SEVERITY_CLASS: Record<Discrepancy["severity"], string> = {
  high: "bg-negative-tint text-negative-foreground",
  medium: "bg-secondary text-secondary-foreground",
  low: "bg-muted text-muted-foreground",
};

function useSubmit(businessId: string) {
  const fetcher = useFetcher<ReconciliationActionResult>();
  const submit = (intent: ReconciliationIntent) =>
    void fetcher.submit(intent, {
      method: "post",
      action: `/b/${businessId}/reconciliation`,
      encType: "application/json",
    });
  const busy = fetcher.state !== "idle";
  return { submit, busy, result: busy ? undefined : fetcher.data };
}

/** Toasts a successful result once (StrictMode and re-renders reuse the same result object). */
function useAnnounce(result: ReconciliationActionResult | undefined, title: string) {
  const announced = useRef<ReconciliationActionResult | undefined>(undefined);
  useEffect(() => {
    if (!result?.ok || announced.current === result) return;
    announced.current = result;
    toast.add({ type: "success", title });
  }, [result, title]);
}

export function DiscrepancyList({ businessId }: { businessId: string }) {
  const query = useQuery(discrepanciesQuery(businessId));
  const businessCurrency = useBusinessCurrency(businessId);

  if (query.isPending) return <ListSkeleton label="Loading discrepancies" />;
  if (query.isError) return <LoadError title="Couldn't load discrepancies" onRetry={() => void query.refetch()} />;

  const { items, total, by_severity } = query.data;
  if (items.length === 0)
    return (
      <Empty className="py-12">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <CheckIcon />
          </EmptyMedia>
          <EmptyTitle>No discrepancies</EmptyTitle>
          <EmptyDescription>
            Short or extra payments, overdue invoices, possible duplicates and unusual amounts show up here.
          </EmptyDescription>
        </EmptyHeader>
      </Empty>
    );

  return (
    <>
      <ul>
        {items.map((item) => (
          <DiscrepancyRow key={item.key} businessId={businessId} item={item} businessCurrency={businessCurrency} />
        ))}
      </ul>
      <ListFooter
        text={`${total} open · ${by_severity.high ?? 0} high, ${by_severity.medium ?? 0} medium, ${by_severity.low ?? 0} low`}
      />
    </>
  );
}

function DiscrepancyRow({
  businessId,
  item,
  businessCurrency,
}: {
  businessId: string;
  item: Discrepancy;
  businessCurrency: string;
}) {
  const [open, setOpen] = useState(false);
  const Icon = KIND_ICON[item.kind] ?? TriangleAlertIcon;
  const money = (value: string, currency: string | null) =>
    formatMoney(value, currency ?? item.currency, { unsigned: true, businessCurrency });

  return (
    <li className="flex flex-col gap-3 border-b border-border px-4 py-4 last:border-b-0">
      <div className="flex items-start gap-3 max-md:flex-wrap">
        <Icon
          className={cn("mt-0.5 size-4 flex-none", item.severity === "high" ? "text-destructive" : "text-muted-foreground")}
          aria-hidden="true"
        />
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-center gap-2 text-sm font-semibold">
            {discrepancyKindText(item.kind)}
            <Badge className={cn("rounded-xs font-normal capitalize", SEVERITY_CLASS[item.severity])}>
              {item.severity}
            </Badge>
          </p>
          <p className="text-[13px] text-muted-foreground">
            {item.detail}
            {item.days != null && ` · ${item.days} days past due`}
          </p>
        </div>
        <p className="flex-none text-right tabular-nums max-md:order-last max-md:w-full max-md:pl-7 max-md:text-left">
          <span className="font-semibold">{money(item.amount, item.currency)}</span>{" "}
          <span className="text-[13px] text-muted-foreground">{discrepancyGapText(item.kind)}</span>
        </p>
        <Button variant="outline" className="flex-none max-md:ml-auto" onClick={() => setOpen(true)}>
          Resolve
        </Button>
      </div>

      <div className="grid grid-cols-2 gap-3 pl-7 max-md:grid-cols-1">
        {item.invoices.map((invoice) => (
          <Inset key={invoice.id} label="Invoice">
            <InvoiceLine
              invoice={invoice}
              to={`/b/${businessId}/invoices/${encodeURIComponent(invoice.id)}`}
              detail={`${money(invoice.remaining, invoice.currency)} of ${money(invoice.total, invoice.currency)} left`}
            />
          </Inset>
        ))}
        {item.transactions.map((transaction) => (
          <Inset key={transaction.id} label="Bank transaction">
            <TransactionLine transaction={transaction} money={money} />
          </Inset>
        ))}
      </div>

      <ResolveDialog businessId={businessId} item={item} open={open} onOpenChange={setOpen} money={money} />
    </li>
  );
}

function TransactionLine({
  transaction,
  money,
}: {
  transaction: Schemas["SuggestionTransaction"];
  money: (value: string, currency: string | null) => string;
}) {
  const outflow = isOutflow(transaction.amount);
  return (
    <>
      <p className="truncate text-sm">
        <span className="text-muted-foreground">{formatShortDate(parseLocalDate(transaction.date))} · </span>
        <span className="font-medium">{transaction.merchant_name || transaction.description}</span>
      </p>
      <p className="mt-1 text-[13px] text-muted-foreground tabular-nums">
        <span className="sr-only">{outflow ? "Money out" : "Money in"} </span>
        {outflow ? "−" : "+"}
        {money(transaction.amount, transaction.currency)}
      </p>
    </>
  );
}

function ResolveDialog({
  businessId,
  item,
  open,
  onOpenChange,
  money,
}: {
  businessId: string;
  item: Discrepancy;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  money: (value: string, currency: string | null) => string;
}) {
  const [action, setAction] = useState<Action>(item.actions[0] ?? "dismiss");
  const [note, setNote] = useState("");
  const [amount, setAmount] = useState(trimAmount(item.amount));
  const [confirming, setConfirming] = useState(false);
  const { submit, busy, result } = useSubmit(businessId);
  useAnnounce(result, `${discrepancyKindText(item.kind)} resolved`);

  const takesAmount = action === "write_off";
  const missingNote = action === "dismiss" && note.trim() === "";
  const badAmount = takesAmount && !(Number(amount) > 0);
  const error = result && !result.ok ? result.error : undefined;

  const close = (next: boolean) => {
    onOpenChange(next);
    if (!next) setConfirming(false);
  };

  return (
    <Dialog open={open && !result?.ok} onOpenChange={close}>
      <DialogContent className="sm:max-w-[520px]">
        <DialogHeader>
          <DialogTitle>{confirming ? "Confirm the resolution" : `Resolve: ${discrepancyKindText(item.kind)}`}</DialogTitle>
          <DialogDescription>
            {confirming
              ? "This is saved with your name and the time, and can be reopened from Resolved."
              : `${item.detail}. ${money(item.amount, item.currency)} ${discrepancyGapText(item.kind)}.`}
          </DialogDescription>
        </DialogHeader>

        {confirming ? (
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 rounded-md border border-border bg-background px-4 py-3 text-sm">
            <dt className="text-muted-foreground">Action</dt>
            <dd>{RESOLUTION_ACTION_TEXT[action].label}</dd>
            {takesAmount && (
              <>
                <dt className="text-muted-foreground">Written off</dt>
                <dd className="tabular-nums">{money(amount, item.currency)}</dd>
              </>
            )}
            {action === "paid_outside" && (
              <>
                <dt className="text-muted-foreground">Closes</dt>
                <dd>{item.invoices[0]?.invoice_number}</dd>
              </>
            )}
            {note.trim() && (
              <>
                <dt className="text-muted-foreground">Note</dt>
                <dd className="break-words">{note.trim()}</dd>
              </>
            )}
          </dl>
        ) : (
          <div className="flex flex-col gap-4">
            <fieldset className="flex flex-col gap-2">
              <legend className="mb-2 text-sm font-medium">What happened?</legend>
              {item.actions.map((value) => (
                <label
                  key={value}
                  className={cn(
                    "flex cursor-pointer items-start gap-3 rounded-md border border-border px-3 py-2.5 text-sm has-[:checked]:border-primary has-[:checked]:bg-secondary/50",
                  )}
                >
                  <input
                    type="radio"
                    name={`action-${item.key}`}
                    value={value}
                    checked={action === value}
                    onChange={() => setAction(value)}
                    className="mt-0.5 accent-primary"
                  />
                  <span>
                    <span className="font-medium">{RESOLUTION_ACTION_TEXT[value].label}</span>
                    <span className="block text-[13px] text-muted-foreground">{RESOLUTION_ACTION_TEXT[value].help}</span>
                  </span>
                </label>
              ))}
            </fieldset>
            {takesAmount && (
              <label className="flex flex-col gap-1.5 text-sm font-medium">
                Amount to write off ({item.currency})
                <Input
                  inputMode="decimal"
                  value={amount}
                  onChange={(event) => setAmount(event.target.value)}
                  aria-invalid={badAmount || undefined}
                  className="tabular-nums"
                />
              </label>
            )}
            <label className="flex flex-col gap-1.5 text-sm font-medium">
              {action === "dismiss" ? "Why dismiss it?" : "Note (optional)"}
              <Textarea value={note} onChange={(event) => setNote(event.target.value)} maxLength={500} rows={3} />
            </label>
          </div>
        )}

        {error && (
          <p role="alert" className="flex items-center gap-1.5 text-xs text-destructive">
            <TriangleAlertIcon className="size-3.5 flex-none" aria-hidden="true" />
            {error}
          </p>
        )}

        <DialogFooter>
          {confirming ? (
            <>
              <Button variant="outline" disabled={busy} onClick={() => setConfirming(false)}>
                Back
              </Button>
              <Button
                disabled={busy}
                onClick={() =>
                  submit({
                    intent: "resolve-discrepancy",
                    key: item.key,
                    action,
                    note: note.trim() || undefined,
                    amount: takesAmount ? amount.trim() : undefined,
                  })
                }
              >
                {busy ? "Saving…" : "Confirm"}
              </Button>
            </>
          ) : (
            <>
              <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
              <Button disabled={missingNote || badAmount} onClick={() => setConfirming(true)}>
                Continue
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function ResolvedList({ businessId }: { businessId: string }) {
  const query = useQuery(discrepancyResolutionsQuery(businessId));
  const businessCurrency = useBusinessCurrency(businessId);

  if (query.isPending) return <ListSkeleton label="Loading resolved discrepancies" />;
  if (query.isError) return <LoadError title="Couldn't load the history" onRetry={() => void query.refetch()} />;

  const { items } = query.data;
  if (items.length === 0)
    return (
      <Empty className="py-12">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <HistoryIcon />
          </EmptyMedia>
          <EmptyTitle>Nothing resolved yet</EmptyTitle>
          <EmptyDescription>Each resolution is kept here with who made it and when.</EmptyDescription>
        </EmptyHeader>
      </Empty>
    );

  return (
    <>
      <ul>
        {items.map((item) => (
          <ResolvedRow key={item.key} businessId={businessId} item={item} businessCurrency={businessCurrency} />
        ))}
      </ul>
      <ListFooter text={`${items.length} ${items.length === 1 ? "resolution" : "resolutions"}`} />
    </>
  );
}

function ResolvedRow({
  businessId,
  item,
  businessCurrency,
}: {
  businessId: string;
  item: Schemas["ResolutionResponse"];
  businessCurrency: string;
}) {
  const { submit, busy, result } = useSubmit(businessId);
  useAnnounce(result, "Reopened");
  if (result?.ok) return null;
  const error = result && !result.ok ? result.error : undefined;
  const writtenOff = item.action === "write_off" || item.action === "paid_outside";

  return (
    <li className="flex flex-col gap-1 border-b border-border px-4 py-3.5 last:border-b-0">
      <div className="flex items-start gap-3 max-md:flex-wrap">
        <CheckIcon className="mt-0.5 size-4 flex-none text-positive" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold">
            {discrepancyKindText(item.kind)}
            <span className="font-normal text-muted-foreground"> · {RESOLUTION_ACTION_TEXT[item.action].label}</span>
          </p>
          <p className="text-[13px] text-muted-foreground">
            {writtenOff ? "Wrote off " : ""}
            <span className="tabular-nums">
              {formatMoney(item.amount, item.currency, { unsigned: true, businessCurrency })}
            </span>
            {" · "}
            {item.resolved_by_name ?? "A former member"}, {formatShortDate(new Date(item.resolved_at))}
          </p>
          {item.note && <Quote>{item.note}</Quote>}
        </div>
        <Button
          variant="outline"
          className="flex-none max-md:ml-auto"
          disabled={busy}
          onClick={() => submit({ intent: "reopen-discrepancy", key: item.key })}
        >
          <RotateCcwIcon data-icon="inline-start" />
          {busy ? "Reopening…" : "Reopen"}
        </Button>
      </div>
      {error && (
        <p role="alert" className="flex items-center gap-1.5 pl-7 text-xs text-destructive">
          <TriangleAlertIcon className="size-3.5 flex-none" aria-hidden="true" />
          {error}
        </p>
      )}
    </li>
  );
}

function Quote({ children }: { children: ReactNode }) {
  return <p className="mt-1 border-l-2 border-border pl-2 text-[13px] break-words">{children}</p>;
}

function Inset({ label, children }: { label: string; children: ReactNode }) {
  return (
    <section aria-label={label} className="min-w-0 rounded-md border border-border bg-background px-3 py-2.5">
      <h3 className="mb-1 text-xs font-medium tracking-wide text-muted-foreground uppercase">{label}</h3>
      {children}
    </section>
  );
}
