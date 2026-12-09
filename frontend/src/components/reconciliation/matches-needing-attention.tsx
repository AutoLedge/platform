// Reconciliation page, "Matches needing attention" view: confirmed matches whose bank transaction
// was later removed or changed (as of the last bank refresh). Unmatch is the only action: it puts
// the invoice back in the queue. There is no paging; the API sends every item and the total.
import { useEffect, useRef, type ReactNode } from "react";
import { useFetcher } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { CheckIcon, RotateCcwIcon, TriangleAlertIcon } from "lucide-react";
import { InvoiceLine, ListFooter, ListSkeleton, LoadError } from "@/components/reconciliation/reconciliation-list";
import { Button } from "@/components/ui/button";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { toast } from "@/components/ui/toast";
import type { Schemas } from "@/lib/api";
import { formatMoney, formatShortDate, parseLocalDate } from "@/lib/format";
import { isOutflow, needsAttentionReasonDetail, needsAttentionReasonText } from "@/lib/reconciliation";
import { useBusinessCurrency } from "@/queries/businesses";
import { needsAttentionQuery } from "@/queries/reconciliation";
import type { ReconciliationActionResult } from "@/routes/reconciliation/reconciliation-actions";

type AttentionItem = Schemas["NeedsAttentionItem"];

export function MatchesNeedingAttention({ businessId }: { businessId: string }) {
  const query = useQuery(needsAttentionQuery(businessId));
  const businessCurrency = useBusinessCurrency(businessId);

  if (query.isPending) return <ListSkeleton label="Loading matches needing attention" />;
  if (query.isError)
    return <LoadError title="Couldn't load matches needing attention" onRetry={() => void query.refetch()} />;

  const { items, total } = query.data;
  if (items.length === 0)
    return (
      <Empty className="py-12">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <CheckIcon />
          </EmptyMedia>
          <EmptyTitle>Nothing needs attention</EmptyTitle>
          <EmptyDescription>
            A match shows up here if the bank later removes or changes a payment you confirmed.
          </EmptyDescription>
        </EmptyHeader>
      </Empty>
    );

  return (
    <>
      <ul>
        {items.map((item) => (
          <AttentionRow key={item.match_id} businessId={businessId} item={item} businessCurrency={businessCurrency} />
        ))}
      </ul>
      <ListFooter text={`Showing ${total} ${total === 1 ? "match" : "matches"} needing attention`} />
    </>
  );
}

function AttentionRow({
  businessId,
  item,
  businessCurrency,
}: {
  businessId: string;
  item: AttentionItem;
  businessCurrency: string;
}) {
  const fetcher = useFetcher<ReconciliationActionResult>();
  const busy = fetcher.state !== "idle";
  const result = !busy ? fetcher.data : undefined;
  const { invoice, transaction } = item;
  const [first, ...others] = item.reasons;

  // Each unmatch is announced once (StrictMode and re-renders reuse the same result object).
  const announced = useRef<ReconciliationActionResult | undefined>(undefined);
  useEffect(() => {
    if (!result?.ok || announced.current === result) return;
    announced.current = result;
    toast.add({ type: "success", title: `Unmatched from ${invoice.invoice_number}` });
  }, [result, invoice.invoice_number]);

  // Unmatched: hide the row now; the refetch the action started removes it from the list.
  if (result?.ok) return null;
  const error = result && !result.ok ? result.error : undefined;

  const money = (value: string, currency: string | null) =>
    formatMoney(value, currency ?? invoice.currency, { unsigned: true, businessCurrency });
  const outflow = isOutflow(transaction.amount);
  const sign = outflow ? "−" : "+";
  const now = `${sign}${money(transaction.amount, transaction.currency)}`;
  const matched = `${sign}${money(item.amount, invoice.currency)}`;

  return (
    <li className="flex flex-col gap-3 border-b border-border px-4 py-4 last:border-b-0">
      <div className="flex items-start gap-3">
        <TriangleAlertIcon className="mt-0.5 size-4 flex-none text-destructive" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold">{first ? needsAttentionReasonText(first) : "The bank changed this transaction"}</p>
          {first && <p className="text-[13px] text-muted-foreground">{needsAttentionReasonDetail(first)}</p>}
          {others.map((reason) => (
            <p key={reason} className="text-[13px] text-muted-foreground">
              {needsAttentionReasonText(reason)}. {needsAttentionReasonDetail(reason)}
            </p>
          ))}
        </div>
        <Button
          variant="outline"
          className="flex-none"
          disabled={busy}
          onClick={() =>
            void fetcher.submit(
              { intent: "unmatch", match_id: item.match_id },
              { method: "post", action: `/b/${businessId}/reconciliation`, encType: "application/json" },
            )
          }
        >
          <RotateCcwIcon data-icon="inline-start" />
          {busy ? "Unmatching…" : "Unmatch"}
        </Button>
      </div>

      <div className="grid grid-cols-2 gap-3 pl-7 max-md:grid-cols-1">
        <Inset label="Invoice">
          <InvoiceLine
            invoice={invoice}
            to={`/b/${businessId}/invoices/${encodeURIComponent(invoice.id)}`}
            detail={`Matched ${money(item.amount, invoice.currency)} on ${formatShortDate(new Date(item.decided_at))}`}
          />
        </Inset>
        <Inset label="Bank transaction">
          <p className="truncate text-sm">
            <span className="text-muted-foreground">{formatShortDate(parseLocalDate(transaction.date))} · </span>
            <span className="font-medium">{transaction.merchant_name || transaction.description}</span>
          </p>
          <p className="mt-1 text-[13px] text-muted-foreground tabular-nums">
            <span className="sr-only">{outflow ? "Money out" : "Money in"} </span>
            {item.reasons.includes("amount_changed") ? `${now} now, matched ${matched}` : now}
            {transaction.removed_at && (
              <span className="text-destructive"> · removed {formatShortDate(new Date(transaction.removed_at))}</span>
            )}
            {transaction.pending && !transaction.removed_at && <span className="text-destructive"> · pending</span>}
          </p>
        </Inset>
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

function Inset({ label, children }: { label: string; children: ReactNode }) {
  return (
    <section aria-label={label} className="min-w-0 rounded-md border border-border bg-background px-3 py-2.5">
      <h3 className="mb-1 text-xs font-medium tracking-wide text-muted-foreground uppercase">{label}</h3>
      {children}
    </section>
  );
}
