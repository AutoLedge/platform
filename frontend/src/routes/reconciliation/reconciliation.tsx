import type { ReactNode } from "react";
import { useLoaderData, useParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { InfoIcon, SparklesIcon } from "lucide-react";
import { StatusTabLinks } from "@/components/filters/filter-controls";
import { MatchesNeedingAttention } from "@/components/reconciliation/matches-needing-attention";
import { SuggestedMatches } from "@/components/reconciliation/suggested-matches";
import { SummaryTiles } from "@/components/reconciliation/summary-tiles";
import { UnmatchedAmountsCard } from "@/components/reconciliation/unmatched-amounts-card";
import type { ReconciliationView } from "@/lib/reconciliation";
import { reconciliationSummaryQuery } from "@/queries/reconciliation";
import type { reconciliationLoader } from "@/routes/reconciliation/reconciliation-loaders";

// A work queue, not a second list: only what the Transactions and Invoices pages can't show
// (pairs AutoLedge suggests, and matches the bank has since changed). Their Unmatched tabs are the
// unmatched lists; tiles 3 and 4 and the aside's links open them.
export default function Reconciliation() {
  const businessId = useParams().businessId!;
  const { view } = useLoaderData<typeof reconciliationLoader>();

  return (
    // No visible title (the breadcrumb names the page). Each part loads and fails on its own.
    <main className="mx-auto flex w-full max-w-[1240px] flex-col gap-4 px-8 pt-6 pb-10 max-md:px-4">
      <h1 className="sr-only">Reconciliation</h1>
      <SummaryTiles businessId={businessId} view={view} />
      <div className="grid grid-cols-[minmax(0,1fr)_352px] items-start gap-4 max-lg:grid-cols-1">
        <section
          aria-label={view === "attention" ? "Matches needing attention" : "Suggested matches"}
          className="overflow-hidden rounded-lg border border-border bg-card"
        >
          <ViewTabs businessId={businessId} view={view} />
          {view === "attention" ? (
            <>
              <InfoStrip icon={<InfoIcon aria-hidden="true" />}>
                You confirmed these matches earlier. The bank has since changed the transaction. Unmatch to put the
                invoice back in the queue.
              </InfoStrip>
              <MatchesNeedingAttention businessId={businessId} />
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
          { label: "Matches needing attention", value: "attention", count: count(data?.needs_attention) },
        ]}
      />
      <span className="flex-1" />
      <span className="pr-2 text-xs text-muted-foreground">
        {view === "attention" ? "The list refreshes after every bank refresh" : "Counts cover everything, not just this page"}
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
