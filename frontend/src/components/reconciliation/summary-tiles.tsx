import type { ReactNode } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { ArrowRightIcon, ExternalLinkIcon, TriangleAlertIcon } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import {
  reconciliationPath,
  unmatchedInvoicesPath,
  unmatchedTransactionsPath,
  type ReconciliationView,
} from "@/lib/reconciliation";
import { cn } from "@/lib/utils";
import { reconciliationSummaryQuery } from "@/queries/reconciliation";

/**
 * The Reconciliation page's four counts. The first two switch this page's view; the last two open
 * the Invoices and Transactions pages on their Unmatched tabs (those pages are the lists).
 */
export function SummaryTiles({ businessId, view }: { businessId: string; view: ReconciliationView }) {
  const { data, isPending, isError } = useQuery(reconciliationSummaryQuery(businessId));
  const count = (pick: (summary: NonNullable<typeof data>) => number) =>
    isPending ? undefined : isError || !data ? "–" : pick(data);
  const discrepancies = (data?.open_discrepancies ?? 0) + (data?.needs_attention ?? 0);

  return (
    <nav aria-label="Reconciliation summary" className="grid grid-cols-4 gap-3 max-lg:grid-cols-2">
      <Tile
        to={reconciliationPath(businessId, "suggestions")}
        selected={view === "suggestions"}
        label="Suggested matches"
        value={count((s) => s.open_suggestions)}
        caption="Ready to confirm or reject"
        icon={<ArrowRightIcon />}
      />
      <Tile
        to={reconciliationPath(businessId, "discrepancies")}
        selected={view === "discrepancies" || view === "resolved"}
        label="Discrepancies"
        value={count((s) => s.open_discrepancies + s.needs_attention)}
        caption="Payments that don't add up"
        flag={discrepancies > 0}
        icon={<ArrowRightIcon />}
      />
      {/* Counts of rows (integers), not money: adding them is safe. */}
      <Tile
        to={unmatchedInvoicesPath(businessId)}
        label="Unmatched invoices"
        value={count((s) => s.invoices.unmatched + s.invoices.partial)}
        caption="Opens Invoices"
        icon={<ExternalLinkIcon />}
      />
      <Tile
        to={unmatchedTransactionsPath(businessId)}
        label="Unmatched transactions"
        value={count((s) => s.transactions.unmatched + s.transactions.partial)}
        caption="Opens Transactions"
        icon={<ExternalLinkIcon />}
      />
    </nav>
  );
}

function Tile({
  to,
  selected = false,
  label,
  value,
  caption,
  flag = false,
  icon,
}: {
  to: string;
  selected?: boolean;
  label: string;
  /** undefined while loading. */
  value: number | string | undefined;
  caption: string;
  flag?: boolean;
  icon: ReactNode;
}) {
  return (
    <Link
      to={to}
      aria-current={selected ? "page" : undefined}
      className={cn(
        "flex min-h-[124px] flex-col gap-1 rounded-lg border border-border bg-card px-4 py-4 transition-colors outline-none",
        "hover:bg-surface-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring focus-visible:outline-solid",
        selected && "border-primary bg-secondary hover:bg-secondary",
      )}
    >
      <span className="flex items-center gap-1.5 text-xs font-medium tracking-wide text-muted-foreground uppercase">
        <span className="truncate">{label}</span>
        {flag && <TriangleAlertIcon className="size-3.5 flex-none text-destructive" aria-label="Needs a look" />}
        <span className="ml-auto flex-none text-muted-foreground [&_svg]:size-3.5" aria-hidden="true">
          {icon}
        </span>
      </span>
      <span className="text-[28px]/9 font-semibold tabular-nums">
        {value === undefined ? <Skeleton className="my-1.5 h-6 w-10" aria-hidden="true" /> : value}
      </span>
      <span className="text-[13px] text-muted-foreground">{caption}</span>
    </Link>
  );
}
