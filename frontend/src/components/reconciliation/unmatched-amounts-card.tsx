import { Fragment, type ReactNode } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { ExternalLinkIcon } from "lucide-react";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import type { Schemas } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { isZeroAmount, unmatchedInvoicesPath, unmatchedTransactionsPath } from "@/lib/reconciliation";
import { cn } from "@/lib/utils";
import { useBusinessCurrency } from "@/queries/businesses";
import { reconciliationSummaryQuery } from "@/queries/reconciliation";

/**
 * "Not matched yet": what is still open, one block per currency, as the API's strings. Amounts in
 * different currencies are never added together, so there is no total.
 */
export function UnmatchedAmountsCard({ businessId }: { businessId: string }) {
  const { data, isPending, isError } = useQuery(reconciliationSummaryQuery(businessId));
  const businessCurrency = useBusinessCurrency(businessId);
  // The business currency first, then the others in the API's order.
  const all = data?.amounts ?? [];
  const amounts = [
    ...all.filter((row) => row.currency === businessCurrency),
    ...all.filter((row) => row.currency !== businessCurrency),
  ];

  return (
    <aside aria-labelledby="not-matched-yet" className="flex flex-col gap-4 rounded-lg border border-border bg-card p-4">
      <div>
        <h2 id="not-matched-yet" className="text-lg font-semibold">
          Not matched yet
        </h2>
        <p className="mt-0.5 text-[13px] text-muted-foreground">
          What is still open, per currency. Currencies are never added together.
        </p>
      </div>

      {isPending ? (
        <div aria-busy="true" aria-label="Loading amounts" className="flex flex-col gap-3">
          <Skeleton className="h-3 w-10" />
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="flex justify-between">
              <Skeleton className="h-3.5 w-32" />
              <Skeleton className="h-3.5 w-16" />
            </div>
          ))}
        </div>
      ) : isError ? (
        <p role="alert" className="text-[13px] text-destructive">
          Couldn't load amounts.
        </p>
      ) : amounts.length === 0 ? (
        <p className="text-[13px] text-muted-foreground">Nothing open.</p>
      ) : (
        amounts.map((row, i) => (
          <Fragment key={row.currency}>
            {i > 0 && <Separator />}
            <CurrencyBlock row={row} businessCurrency={businessCurrency} />
          </Fragment>
        ))
      )}

      <Separator />
      <div className="flex flex-col items-start gap-1.5 text-[13px]">
        <ReviewLink to={unmatchedInvoicesPath(businessId)}>Review unmatched invoices</ReviewLink>
        <ReviewLink to={unmatchedTransactionsPath(businessId)}>Review unmatched transactions</ReviewLink>
      </div>
    </aside>
  );
}

function CurrencyBlock({ row, businessCurrency }: { row: Schemas["CurrencyAmounts"]; businessCurrency: string }) {
  const money = (value: string) => formatMoney(value, row.currency, { unsigned: true, businessCurrency });
  const moneyIn = !isZeroAmount(row.unmatched_money_in);
  const moneyOut = !isZeroAmount(row.unmatched_money_out);
  return (
    <section aria-label={row.currency} className="flex flex-col gap-2 text-[13px]">
      <h3 className="font-mono text-xs text-muted-foreground">{row.currency}</h3>
      <dl className="flex flex-col gap-2">
        <AmountRow label="Money out, no invoice">
          {moneyOut && "−"}
          {money(row.unmatched_money_out)}
        </AmountRow>
        <AmountRow label="Money in, no invoice" className={moneyIn ? "text-positive" : undefined}>
          {moneyIn && "+"}
          {money(row.unmatched_money_in)}
        </AmountRow>
        <AmountRow label="Payables outstanding">{money(row.payables_outstanding)}</AmountRow>
        <AmountRow label="Receivables outstanding">{money(row.receivables_outstanding)}</AmountRow>
      </dl>
    </section>
  );
}

function AmountRow({ label, className, children }: { label: string; className?: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className={cn("font-medium whitespace-nowrap tabular-nums", className)}>{children}</dd>
    </div>
  );
}

function ReviewLink({ to, children }: { to: string; children: string }) {
  return (
    <Link
      to={to}
      className="inline-flex items-center gap-1.5 text-primary underline underline-offset-2 hover:no-underline"
    >
      {children}
      <ExternalLinkIcon className="size-3.5" aria-hidden="true" />
    </Link>
  );
}
