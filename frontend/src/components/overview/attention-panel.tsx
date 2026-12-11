import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { ChevronRightIcon, CircleAlertIcon, CircleCheckIcon, FileTextIcon, TriangleAlertIcon, type LucideIcon } from "lucide-react";
import { WidgetError } from "@/components/overview/widget-error";
import { Card, CardAction, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import type { Schemas } from "@/lib/api";
import { reconciliationPath, unmatchedTransactionsPath } from "@/lib/reconciliation";
import { cn } from "@/lib/utils";
import { reconciliationSummaryQuery } from "@/queries/reconciliation";

type Row = { count: number; one: string; many: string; to: string; icon: LucideIcon; alarm: boolean };

/** SPEC-OVERVIEW → Needs attention: the summary's non-zero counts, most urgent first. */
function attentionRows(businessId: string, summary: Schemas["ReconciliationSummary"]): Row[] {
  const rows: Row[] = [
    {
      count: summary.invoices.overdue,
      one: "invoice overdue",
      many: "invoices overdue",
      to: `/b/${businessId}/invoices`, // the Invoices page has no overdue filter
      icon: CircleAlertIcon,
      alarm: true,
    },
    {
      count: summary.open_discrepancies + summary.needs_attention,
      one: "discrepancy to review",
      many: "discrepancies to review",
      to: reconciliationPath(businessId, "discrepancies"),
      icon: TriangleAlertIcon,
      alarm: true,
    },
    {
      count: summary.open_suggestions,
      one: "suggested match to review",
      many: "suggested matches to review",
      to: reconciliationPath(businessId),
      icon: CircleCheckIcon,
      alarm: false,
    },
    {
      count: summary.transactions.unmatched,
      one: "transaction has no invoice",
      many: "transactions have no invoice",
      to: unmatchedTransactionsPath(businessId),
      icon: FileTextIcon,
      alarm: false,
    },
  ];
  return rows.filter((row) => row.count > 0);
}

export function AttentionPanel({ businessId }: { businessId: string }) {
  const summary = useQuery(reconciliationSummaryQuery(businessId));

  return (
    <Card aria-busy={summary.isPending || undefined}>
      <CardHeader>
        <CardTitle>
          <h2>Needs attention</h2>
        </CardTitle>
        <CardDescription>A few things to review</CardDescription>
        <CardAction>
          <Link
            to={reconciliationPath(businessId)}
            className="inline-flex items-center gap-0.5 rounded-xs text-[13px] text-primary underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            View all
            <ChevronRightIcon className="size-3.5" aria-hidden="true" />
          </Link>
        </CardAction>
      </CardHeader>

      {summary.isPending ? (
        <ul aria-label="Loading">
          {[0, 1, 2].map((i) => (
            <li key={i} className="flex min-h-12 items-center gap-3 border-t border-border px-4 py-2.5">
              <Skeleton className="size-7 rounded-md bg-surface-hover" />
              <Skeleton className="h-3 w-40 bg-surface-hover" />
            </li>
          ))}
        </ul>
      ) : summary.isError ? (
        <WidgetError onRetry={() => void summary.refetch()} className="border-t border-border px-4 py-4" />
      ) : (
        <AttentionList businessId={businessId} summary={summary.data} />
      )}
    </Card>
  );
}

function AttentionList({ businessId, summary }: { businessId: string; summary: Schemas["ReconciliationSummary"] }) {
  const rows = attentionRows(businessId, summary);
  if (rows.length === 0)
    return (
      <p className="flex min-h-12 items-center gap-3 border-t border-border px-4 py-2.5 text-[13px]/[18px]">
        <IconTile icon={CircleCheckIcon} className="bg-secondary text-primary" />
        Everything is matched
      </p>
    );

  return (
    <ul>
      {rows.map((row) => (
        <li key={row.one} className="border-t border-border">
          <Link
            to={row.to}
            className="flex min-h-12 items-center gap-3 px-4 py-2.5 text-[13px]/[18px] outline-none hover:bg-surface-hover focus-visible:bg-surface-hover focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
          >
            <IconTile
              icon={row.icon}
              className={row.alarm ? "bg-negative-tint text-negative-foreground" : "bg-surface-hover text-muted-foreground"}
            />
            <span className="min-w-0 flex-1">
              <span className="font-mono font-medium">{row.count}</span> {row.count === 1 ? row.one : row.many}
            </span>
            <ChevronRightIcon className="size-3.5 flex-none text-muted-foreground" aria-hidden="true" />
          </Link>
        </li>
      ))}
    </ul>
  );
}

function IconTile({ icon: Icon, className }: { icon: LucideIcon; className: string }) {
  return (
    <span className={cn("flex size-7 flex-none items-center justify-center rounded-md", className)} aria-hidden="true">
      <Icon className="size-4" />
    </span>
  );
}
