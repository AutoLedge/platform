// Reconciliation page, "Suggested matches" view: pairs AutoLedge proposes, best first. Each row is
// confirmed (with the suggestion's amount, as the API sent it) or rejected; either way it leaves
// the list, and the action's invalidation refreshes the list and every count.
import { useEffect, useRef } from "react";
import { useFetcher } from "react-router";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { CheckIcon, Link2Icon, SparklesIcon, TriangleAlertIcon } from "lucide-react";
import { MatchReasons, ScoreBadge } from "@/components/reconciliation/match-reasons";
import { InvoiceLine, ListFooter, ListSkeleton, LoadError } from "@/components/reconciliation/reconciliation-list";
import { Button } from "@/components/ui/button";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { toast } from "@/components/ui/toast";
import type { Schemas } from "@/lib/api";
import { formatMoney, formatShortDate, parseLocalDate } from "@/lib/format";
import { isOutflow } from "@/lib/reconciliation";
import { cn } from "@/lib/utils";
import { useBusinessCurrency } from "@/queries/businesses";
import { reconciliationSummaryQuery, suggestionsQuery } from "@/queries/reconciliation";
import type { ReconciliationActionResult, ReconciliationIntent } from "@/routes/reconciliation/reconciliation-actions";

type Suggestion = Schemas["SuggestionResponse"];

export function SuggestedMatches({ businessId }: { businessId: string }) {
  const query = useInfiniteQuery(suggestionsQuery(businessId));
  const { data: summary } = useQuery(reconciliationSummaryQuery(businessId));
  const businessCurrency = useBusinessCurrency(businessId);

  if (query.isPending) return <ListSkeleton label="Loading suggested matches" footer="Showing … of … suggested matches" />;
  if (query.isError)
    return <LoadError title="Couldn't load suggested matches" onRetry={() => void query.refetch()} />;

  const rows = query.data.pages.flatMap((page) => page.items);
  if (rows.length === 0)
    return (
      <Empty className="py-12">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <SparklesIcon />
          </EmptyMedia>
          <EmptyTitle>No suggested matches right now</EmptyTitle>
          <EmptyDescription>
            AutoLedge suggests a match when a bank payment and an invoice agree on the amount and are close in date.
          </EmptyDescription>
        </EmptyHeader>
      </Empty>
    );

  const total = summary?.open_suggestions;
  return (
    <>
      <ul>
        {rows.map((suggestion) => (
          <SuggestionRow
            key={`${suggestion.invoice.id}:${suggestion.transaction.id}`}
            businessId={businessId}
            suggestion={suggestion}
            businessCurrency={businessCurrency}
          />
        ))}
      </ul>
      <ListFooter
        text={
          total !== undefined && total >= rows.length
            ? `Showing ${rows.length} of ${total} suggested ${total === 1 ? "match" : "matches"}`
            : `Showing ${rows.length} suggested ${rows.length === 1 ? "match" : "matches"}`
        }
        hasMore={query.hasNextPage}
        loadingMore={query.isFetchingNextPage}
        loadMoreFailed={query.isFetchNextPageError}
        failedText="Couldn't load more suggestions."
        onLoadMore={() => void query.fetchNextPage()}
      />
    </>
  );
}

function SuggestionRow({
  businessId,
  suggestion,
  businessCurrency,
}: {
  businessId: string;
  suggestion: Suggestion;
  businessCurrency: string;
}) {
  const fetcher = useFetcher<ReconciliationActionResult>();
  const busy = fetcher.state !== "idle";
  const pendingIntent = busy ? (fetcher.json as ReconciliationIntent | undefined)?.intent : undefined;
  const result = !busy ? fetcher.data : undefined;
  const { invoice, transaction } = suggestion;
  const outflow = isOutflow(transaction.amount);
  const amount = formatMoney(suggestion.amount, transaction.currency ?? invoice.currency, {
    unsigned: true,
    businessCurrency,
  });

  function submit(payload: ReconciliationIntent) {
    void fetcher.submit(payload, {
      method: "post",
      action: `/b/${businessId}/reconciliation`,
      encType: "application/json",
    });
  }

  // Each success is announced once (StrictMode and re-renders reuse the same result object).
  const announced = useRef<ReconciliationActionResult | undefined>(undefined);
  useEffect(() => {
    if (!result?.ok || announced.current === result) return;
    announced.current = result;
    toast.add(
      result.intent === "confirm"
        ? { type: "success", title: `Matched ${amount} to ${invoice.invoice_number}` }
        : { type: "success", title: "Suggestion rejected", description: "This pair won't be suggested again." },
    );
  }, [result, amount, invoice.invoice_number]);

  // Decided: hide the row now; the refetch the action started removes it from the list.
  if (result?.ok) return null;
  const error = result && !result.ok ? result.error : undefined;

  return (
    <li className="flex flex-col gap-2.5 border-b border-border px-4 py-4 last:border-b-0">
      <div className="flex items-center gap-4 max-md:flex-wrap">
        <InvoiceLine
          invoice={invoice}
          detail={invoice.due_date ? `due ${formatShortDate(parseLocalDate(invoice.due_date))}` : `issued ${formatShortDate(parseLocalDate(invoice.issue_date))}`}
          className="min-w-0 flex-1 basis-[200px]"
        />
        <Link2Icon className="size-4 flex-none text-muted-foreground max-md:hidden" aria-hidden="true" />
        <div className="min-w-0 flex-1 basis-[200px]">
          <p className="truncate text-sm">
            <span className="text-muted-foreground">{formatShortDate(parseLocalDate(transaction.date))} · </span>
            <span className="font-medium">{transaction.merchant_name || transaction.description}</span>
          </p>
          {transaction.merchant_name && (
            <p className="truncate text-xs text-muted-foreground uppercase">{transaction.description}</p>
          )}
        </div>
        <div className="flex flex-none flex-col items-end gap-1">
          <span className={cn("font-semibold tabular-nums", outflow ? "text-foreground" : "text-positive")}>
            <span className="sr-only">{outflow ? "Money out" : "Money in"} </span>
            {outflow ? "−" : "+"}
            {amount}
          </span>
          <ScoreBadge score={suggestion.score} />
        </div>
        <div className="flex flex-none items-center gap-1">
          <Button
            variant="outline"
            disabled={busy}
            onClick={() =>
              submit({
                intent: "confirm",
                invoice_id: invoice.id,
                transaction_id: transaction.id,
                amount: suggestion.amount,
                source: "suggested",
              })
            }
          >
            <CheckIcon data-icon="inline-start" />
            {pendingIntent === "confirm" ? "Confirming…" : "Confirm"}
          </Button>
          <Button
            variant="ghost"
            disabled={busy}
            onClick={() =>
              submit({ intent: "reject", invoice_id: invoice.id, transaction_id: transaction.id, source: "suggested" })
            }
          >
            {pendingIntent === "reject" ? "Rejecting…" : "Reject"}
          </Button>
        </div>
      </div>
      <MatchReasons reasons={suggestion.reasons} />
      {error && (
        <p role="alert" className="flex items-center gap-1.5 text-xs text-destructive">
          <TriangleAlertIcon className="size-3.5 flex-none" aria-hidden="true" />
          {error}
        </p>
      )}
    </li>
  );
}
