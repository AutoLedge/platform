// Pieces both Reconciliation views share: the invoice line, the loading, error and footer states.
import type { ReactNode } from "react";
import { Link } from "react-router";
import { ArrowDownLeftIcon, ArrowUpRightIcon, TriangleAlertIcon } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import type { Schemas } from "@/lib/api";
import { cn } from "@/lib/utils";

type InvoiceSummary = Pick<Schemas["SuggestionInvoice"], "invoice_number" | "counterparty_name" | "direction">;

/** Receivable (money comes in) or Payable (money goes out), with its arrow. */
export function DirectionLabel({ direction }: { direction: Schemas["InvoiceDirection"] }) {
  const receivable = direction === "receivable";
  const Icon = receivable ? ArrowDownLeftIcon : ArrowUpRightIcon;
  return (
    <span className={cn("inline-flex items-center gap-1", receivable ? "text-positive" : "text-foreground")}>
      <Icon className="size-3.5" aria-hidden="true" />
      {receivable ? "Receivable" : "Payable"}
    </span>
  );
}

/** "INV-… Counterparty" then "Receivable · {detail}". The number links to the invoice when `to` is set. */
export function InvoiceLine({
  invoice,
  detail,
  to,
  className,
}: {
  invoice: InvoiceSummary;
  detail: ReactNode;
  to?: string;
  className?: string;
}) {
  return (
    <div className={className}>
      <p className="flex min-w-0 items-center gap-2 text-sm">
        {to ? (
          <Badge
            variant="brand"
            className="flex-none rounded-xs hover:bg-secondary"
            render={<Link to={to} aria-label={`Invoice ${invoice.invoice_number}`} />}
          >
            {invoice.invoice_number}
          </Badge>
        ) : (
          <Badge variant="brand" className="flex-none rounded-xs">
            {invoice.invoice_number}
          </Badge>
        )}
        <span className="truncate font-medium">{invoice.counterparty_name}</span>
      </p>
      <p className="mt-1 truncate text-[13px] text-muted-foreground">
        <DirectionLabel direction={invoice.direction} /> · {detail}
      </p>
    </div>
  );
}

/** Skeleton rows that keep the row grid, and the footer at its real height. */
export function ListSkeleton({ label, footer }: { label: string; footer?: string }) {
  return (
    <div aria-busy="true" aria-label={label}>
      {[0, 1, 2].map((i) => (
        <div key={i} className="flex items-center gap-6 border-b border-border px-4 py-5">
          <div className="flex flex-1 flex-col gap-2">
            <Skeleton className="h-3.5 w-3/5" />
            <Skeleton className="h-3 w-2/5" />
          </div>
          <div className="flex flex-1 flex-col gap-2">
            <Skeleton className="h-3.5 w-3/5" />
            <Skeleton className="h-3 w-2/5" />
          </div>
          <Skeleton className="h-3.5 w-16" />
          <Skeleton className="h-8 w-24" />
        </div>
      ))}
      {footer && (
        <div className="flex min-h-[53px] items-center justify-between gap-4 px-4 py-2.5">
          <span className="text-[13px] text-muted-foreground">{footer}</span>
          <Button variant="outline" disabled>
            Loading…
          </Button>
        </div>
      )}
    </div>
  );
}

/** Plain wording and one action; the tab bar above stays, so the page isn't blank. */
export function LoadError({ title, onRetry }: { title: string; onRetry: () => void }) {
  return (
    <Empty className="py-12">
      <EmptyHeader>
        <EmptyMedia variant="icon">
          <TriangleAlertIcon />
        </EmptyMedia>
        <EmptyTitle>{title}</EmptyTitle>
        <EmptyDescription>Check your connection and try again. Nothing has been changed.</EmptyDescription>
      </EmptyHeader>
      <EmptyContent>
        <Button variant="outline" onClick={onRetry}>
          Try again
        </Button>
      </EmptyContent>
    </Empty>
  );
}

/** "Showing …" and, when there is more, Load more. Same height with or without the button. */
export function ListFooter({
  text,
  hasMore = false,
  loadingMore = false,
  loadMoreFailed = false,
  failedText,
  onLoadMore,
}: {
  text: string;
  hasMore?: boolean;
  loadingMore?: boolean;
  loadMoreFailed?: boolean;
  failedText?: string;
  onLoadMore?: () => void;
}) {
  return (
    <div className="flex min-h-[53px] items-center justify-between gap-4 border-t border-border px-4 py-2.5">
      <p className="text-[13px] text-muted-foreground">{text}</p>
      <div className="flex items-center gap-3">
        {loadMoreFailed && !loadingMore && (
          <span role="alert" className="text-[13px] text-destructive">
            {failedText}
          </span>
        )}
        {hasMore && (
          <Button variant="outline" disabled={loadingMore} onClick={onLoadMore}>
            {loadingMore ? "Loading…" : "Load more"}
          </Button>
        )}
      </div>
    </div>
  );
}
