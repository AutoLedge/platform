import { useState } from "react";
import { useParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import PeriodSelector, { type ForecastPeriod } from "@/components/PeriodSelector";
import { AttentionPanel } from "@/components/overview/attention-panel";
import { CashFlowCard } from "@/components/overview/cash-flow-card";
import { greeting, todayText } from "@/components/overview/greeting";
import { KpiAmount, KpiCard } from "@/components/overview/kpi-card";
import { ApiError, type Schemas } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { isZeroAmount, unmatchedTransactionsPath } from "@/lib/reconciliation";
import { useBusiness } from "@/queries/businesses";
import { forecastQuery } from "@/queries/forecast";
import { reconciliationSummaryQuery } from "@/queries/reconciliation";
// PeriodSelector's width and focus ring (the teammate's file, unchanged).
import "@/components/forecast.css";

type Summary = Schemas["ReconciliationSummary"];
type Outstanding = "receivables_outstanding" | "payables_outstanding";

// SPEC-OVERVIEW (design/n24-overview). The one page with a visible title. The loader has started
// the summary; every widget shows its own skeleton and its own error, so one failure hides nothing
// else. Amounts are the API's strings in their own currency, never added in the browser.
export default function Overview() {
  const businessId = useParams().businessId!;
  const business = useBusiness(businessId);
  const businessCurrency = business.currency;
  const [period, setPeriod] = useState<ForecastPeriod>(30);
  const summary = useQuery(reconciliationSummaryQuery(businessId));
  const now = new Date();

  return (
    <main className="@container mx-auto flex w-full max-w-[1240px] flex-col gap-4 px-8 pt-6 pb-10 max-md:px-4">
      <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div className="min-w-0">
          <h1 className="text-2xl/8 font-semibold tracking-normal text-foreground">{greeting(now)}</h1>
          <p className="mt-1 text-[13px] text-muted-foreground">
            {todayText(now)} · Here’s what’s going on with {business.name}.
          </p>
        </div>
        <PeriodSelector value={period} onChange={setPeriod} />
      </header>

      <section
        aria-label="Key figures"
        className="grid grid-cols-1 gap-4 @min-[480px]:grid-cols-2 @min-[900px]:grid-cols-4"
      >
        <OutstandingCard
          caption="Accounts receivable"
          field="receivables_outstanding"
          link={{ to: `/b/${businessId}/invoices?direction=receivable`, label: "View receivables" }}
          summary={summary}
          businessCurrency={businessCurrency}
        />
        <OutstandingCard
          caption="Accounts payable"
          field="payables_outstanding"
          link={{ to: `/b/${businessId}/invoices?direction=payable`, label: "View payables" }}
          summary={summary}
          businessCurrency={businessCurrency}
        />
        <KpiCard
          caption="Unmatched transactions"
          state={
            summary.isPending
              ? { status: "loading" }
              : summary.isError
                ? { status: "error", onRetry: () => void summary.refetch() }
                : unmatchedState(summary.data, unmatchedTransactionsPath(businessId))
          }
        />
        <ForecastCard businessId={businessId} period={period} businessCurrency={businessCurrency} />
      </section>

      <div className="grid grid-cols-1 gap-4 @min-[1000px]:grid-cols-3">
        <CashFlowCard businessId={businessId} period={period} businessCurrency={businessCurrency} />
        <AttentionPanel businessId={businessId} />
      </div>
    </main>
  );
}

function unmatchedState(data: Summary, to: string) {
  // Counts of rows (integers), not money: adding them is safe.
  const count = data.transactions.unmatched + data.transactions.partial;
  return {
    status: "ready" as const,
    value: count,
    help: count === 0 ? "Everything has an invoice" : "No invoice yet",
    link: { to, label: "Find matches" },
  };
}

/**
 * Receivables or payables still outstanding in the business currency (0.00 when it has none).
 * Each other currency gets an "Also …" line in its own currency: no total across currencies.
 */
function OutstandingCard({
  caption,
  field,
  link,
  summary,
  businessCurrency,
}: {
  caption: string;
  field: Outstanding;
  link: { to: string; label: string };
  summary: { data: Summary | undefined; isPending: boolean; isError: boolean; refetch: () => unknown };
  businessCurrency: string;
}) {
  if (summary.isPending) return <KpiCard caption={caption} state={{ status: "loading" }} />;
  if (summary.isError || !summary.data)
    return <KpiCard caption={caption} state={{ status: "error", onRetry: () => void summary.refetch() }} />;

  const own = summary.data.amounts.find((row) => row.currency === businessCurrency);
  const others = summary.data.amounts.filter((row) => row.currency !== businessCurrency && !isZeroAmount(row[field]));
  return (
    <KpiCard
      caption={caption}
      state={{
        status: "ready",
        value: formatMoney(own?.[field] ?? "0", businessCurrency, { businessCurrency }),
        help: (
          <>
            <span>Outstanding</span>
            {others.map((row) => (
              <span key={row.currency}>
                Also <KpiAmount>{formatMoney(row[field], row.currency, { businessCurrency })}</KpiAmount>
              </span>
            ))}
          </>
        ),
        link,
      }}
    />
  );
}

/** The projected cash position at the end of the selected period, in the KPI card's frame. */
function ForecastCard({
  businessId,
  period,
  businessCurrency,
}: {
  businessId: string;
  period: ForecastPeriod;
  businessCurrency: string;
}) {
  const forecast = useQuery(forecastQuery(businessId, period));
  const caption = `Projected cash in ${period} days`;

  let state: Parameters<typeof KpiCard>[0]["state"];
  if (forecast.isError) {
    const detail = forecast.error instanceof ApiError ? forecast.error.detail : null;
    const message =
      detail !== null && typeof detail === "object" && "message" in detail && typeof detail.message === "string"
        ? detail.message
        : "The forecast could not be loaded. Try again later.";
    state = { status: "error", message, onRetry: () => void forecast.refetch() };
  } else if (forecast.data === undefined) {
    state = { status: "loading" };
  } else {
    state = {
      status: "ready",
      value: formatMoney(forecast.data.projected_cash_position, forecast.data.currency, { businessCurrency }),
      help: forecast.data.method === "lightgbm" ? "ML projected cash position" : "Baseline projected cash position",
    };
  }
  // A live region (as before): the figure is announced when the period changes.
  return (
    <div aria-live="polite" className="contents">
      <KpiCard caption={caption} state={state} />
    </div>
  );
}
