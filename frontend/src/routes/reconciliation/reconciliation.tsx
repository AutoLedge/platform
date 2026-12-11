import type { ReactNode } from "react";
import { useLoaderData, useParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { HistoryIcon, InfoIcon, SparklesIcon } from "lucide-react";
import { StatusTabLinks } from "@/components/filters/filter-controls";
import { DiscrepancyList, ResolvedList } from "@/components/reconciliation/discrepancies";
import { MatchesNeedingAttention } from "@/components/reconciliation/matches-needing-attention";
import { SuggestedMatches } from "@/components/reconciliation/suggested-matches";
import { SummaryTiles } from "@/components/reconciliation/summary-tiles";
import { UnmatchedAmountsCard } from "@/components/reconciliation/unmatched-amounts-card";
import type { ReconciliationView } from "@/lib/reconciliation";
import { reconciliationSummaryQuery } from "@/queries/reconciliation";
import type { reconciliationLoader } from "@/routes/reconciliation/reconciliation-loaders";

// A work queue, not a second list: only what the Transactions and Invoices pages can't show
// (pairs AutoLedge suggests, and discrepancies, including matches the bank has since changed).
// Their Unmatched tabs are the unmatched lists; tiles 3 and 4 and the aside's links open them.
export default function Reconciliation() {
  const businessId = useParams().businessId!;
  const { view } = useLoaderData<typeof reconciliationLoader>();

  return (
    // No visible title (the breadcrumb names the page). Each part loads and fails on its own.
    <main className="mx-auto flex w-full max-w-[1240px] flex-col gap-4 px-8 pt-6 pb-10 max-md:px-4">
      <h1 className="sr-only">Reconciliation</h1>
      <SummaryTiles businessId={businessId} view={view} />
      <div className="grid grid-cols-[minmax(0,1fr)_352px] items-start gap-4 max-lg:grid-cols-1">
        <section aria-label={VIEW_LABEL[view]} className="overflow-hidden rounded-lg border border-border bg-card">
          <ViewTabs businessId={businessId} view={view} />
          {view === "discrepancies" ? (
            <DiscrepanciesView businessId={businessId} />
          ) : view === "resolved" ? (
            <>
              <InfoStrip icon={<HistoryIcon aria-hidden="true" />}>
                Every resolution, newest first, with who made it. Reopening undoes it, including a write-off.
              </InfoStrip>
              <ResolvedList businessId={businessId} />
            </>
          ) : (
            <>
              <InfoStrip icon={<SparklesIcon aria-hidden="true" />}>
                Best match first. Each pair agrees on the amount and is close in date. Confirming allocates the amount
                shown.
              </InfoStrip>
              <SuggestedMatches businessId={businessId} />
            </>
          )}
        </section>
        <UnmatchedAmountsCard businessId={businessId} />
      </div>
    </main>
  );
}

const VIEW_LABEL: Record<ReconciliationView, string> = {
  suggestions: "Suggested matches",
  discrepancies: "Discrepancies",
  resolved: "Resolved discrepancies",
};

// Matches the bank changed are discrepancies too; they keep their own list (Unmatch is their fix)
// above the computed ones, shown only when there are any.
function DiscrepanciesView({ businessId }: { businessId: string }) {
  const { data } = useQuery(reconciliationSummaryQuery(businessId));
  return (
    <>
      <InfoStrip icon={<InfoIcon aria-hidden="true" />}>
        Payments that don't add up, overdue invoices, possible duplicates and unusual amounts. Each shows the numbers
        behind it; resolving one is saved with your name.
      </InfoStrip>
      {!!data?.needs_attention && (
        <div className="border-b border-border">
          <h2 className="px-4 pt-3 text-xs font-medium tracking-wide text-muted-foreground uppercase">
            Matches the bank changed
          </h2>
          <MatchesNeedingAttention businessId={businessId} />
        </div>
      )}
      <DiscrepancyList businessId={businessId} />
    </>
  );
}

function ViewTabs({ businessId, view }: { businessId: string; view: ReconciliationView }) {
  // The counts cover the whole business, so they come from the summary, not the loaded rows.
  const { data, isPending } = useQuery(reconciliationSummaryQuery(businessId));
  const count = (n: number | undefined) => (isPending ? ("loading" as const) : n);
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border p-2">
      <StatusTabLinks
        page="reconciliation"
        param="view"
        current={view === "suggestions" ? undefined : view}
        label="Reconciliation views"
        tabs={[
          { label: "Suggested matches", value: undefined, count: count(data?.open_suggestions) },
          {
            label: "Discrepancies",
            value: "discrepancies",
            count: count(data && data.open_discrepancies + data.needs_attention),
          },
          { label: "Resolved", value: "resolved" },
        ]}
      />
      <span className="flex-1" />
      <span className="pr-2 text-xs text-muted-foreground">
        {view === "suggestions" ? "Counts cover everything, not just this page" : "Checked again on every visit"}
      </span>
    </div>
  );
}

function InfoStrip({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <p className="flex items-start gap-2 border-b border-border bg-background px-4 py-2.5 text-[13px] text-muted-foreground [&_svg]:mt-0.5 [&_svg]:size-3.5 [&_svg]:flex-none">
      {icon}
      <span>{children}</span>
    </p>
  );
}
