import { Suspense, type ReactNode } from "react";
import { Link, Outlet, useLoaderData, useParams } from "react-router";
import { TemplateLink } from "@/components/invoices/file-dropzone";
import { useQuery, useSuspenseInfiniteQuery } from "@tanstack/react-query";
import { CircleCheckIcon, FileTextIcon, SearchXIcon, TriangleAlertIcon } from "lucide-react";
import { useFilterUrl } from "@/components/filters/filter-url";
import {
  DirectionCell,
  DueCell,
  FileCell,
  InvoiceNumberLink,
  StatusCell,
} from "@/components/invoices/invoice-cells";
import { InvoiceRow } from "@/components/invoices/invoice-row";
import {
  ImportButton,
  InvoiceFilterRow,
  InvoiceStatusTabs,
  NewInvoiceButton,
} from "@/components/invoices/invoice-filters";
import {
  invoiceFiltersActive,
  useCounterpartyLabel,
  useInvoiceTabCounts,
  type InvoiceTabCounts,
} from "@/components/invoices/invoice-hooks";
import { OutstandingBand } from "@/components/invoices/outstanding-band";
import { QueryErrorBoundary } from "@/components/query-error-boundary";
import { Button } from "@/components/ui/button";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/api";
import { formatRange } from "@/lib/date-ranges";
import { formatInvoiceMoney, formatShortDate, parseLocalDate } from "@/lib/format";
import { useIsMobile } from "@/hooks/use-mobile";
import { useBusinessCurrency } from "@/queries/businesses";
import { invoicesQuery, type InvoiceFilters } from "@/queries/invoices";
import { reconciliationSummaryQuery } from "@/queries/reconciliation";
import type { invoicesLoader } from "@/routes/invoices/invoices-loaders";

const PAGE = "invoices";
const RANGE_ORDER_MESSAGE = "'from' must be on or before 'to'";

// ── Route component ──

export default function Invoices() {
  const businessId = useParams().businessId!;
  const { filters, invalidRange } = useLoaderData<typeof invoicesLoader>();
  // Here, not in the tabs: this component stays mounted across filter changes (the cards below
  // remount with each boundary key), so the previous counts stay on screen while new ones load.
  const tabCounts = useInvoiceTabCounts(businessId, filters, !invalidRange);
  const card = { businessId, status: filters.status, tabCounts, filtered: invoiceFiltersActive(filters) };

  return (
    // Same frame as Transactions: no visible title (the breadcrumb names the page).
    <main className="mx-auto flex w-full max-w-[1240px] flex-col gap-4 px-8 pt-6 pb-10 max-md:px-4">
      <h1 className="sr-only">Invoices</h1>
      <InvoiceFilterRow businessId={businessId} filters={filters} />
      {invalidRange ? (
        <InvoiceCard {...card}>
          <p role="alert" className="px-4 py-10 text-center text-[13px] text-destructive">
            {RANGE_ORDER_MESSAGE}
          </p>
        </InvoiceCard>
      ) : (
        // Keyed by the filters too: a new filter clears a load error and tries again.
        <QueryErrorBoundary
          key={JSON.stringify(filters)}
          fallback={(retry) => (
            <InvoiceCard {...card}>
              <LoadError onRetry={retry} />
            </InvoiceCard>
          )}
        >
          {/* Keyed by the filters: each change mounts a new boundary and shows the skeleton. */}
          <Suspense
            key={JSON.stringify(filters)}
            fallback={
              <InvoiceCard {...card}>
                <TableSkeleton />
              </InvoiceCard>
            }
          >
            <InvoiceTable businessId={businessId} filters={filters} card={card} />
          </Suspense>
        </QueryErrorBoundary>
      )}
      {/* The create and edit sheets (N23.3) open here, over the list. */}
      <Outlet />
    </main>
  );
}

/** What the card needs: the current tab, the tab counts and whether a filter is on. */
type CardProps = {
  businessId: string;
  status: InvoiceFilters["status"];
  tabCounts: InvoiceTabCounts;
  filtered: boolean;
};

/** Tabs with counts, the Outstanding band, then the table or its state. */
function InvoiceCard({ businessId, status, tabCounts, filtered, children }: CardProps & { children: ReactNode }) {
  // The Outstanding band stays whole-business: it comes from the summary, not the filtered counts.
  const { data: summary } = useQuery(reconciliationSummaryQuery(businessId));
  return (
    <section aria-label="Invoices" className="overflow-hidden rounded-lg border border-border bg-card">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border p-2">
        <InvoiceStatusTabs status={status} tabCounts={tabCounts} />
        <span className="pr-2 text-xs text-muted-foreground">
          {filtered ? "Counts match your filters, not just this page" : "Counts cover every invoice, not just this page"}
        </span>
      </div>
      {summary && <OutstandingBand amounts={summary.amounts} />}
      {children}
    </section>
  );
}

// ── Table ──

// SPEC-N23 §2: Invoice 150 · Counterparty · Direction 120 · Issued 90 · Due 190 · Total 110 ·
// Status 220 · File 44 · Actions 48. Below 1060 the card scrolls sideways; phones get a list.
function InvoiceTableFrame({ children }: { children: ReactNode }) {
  return (
    <Table className="min-w-[1060px] table-fixed">
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead className="w-[150px]">Invoice</TableHead>
          <TableHead>Counterparty</TableHead>
          <TableHead className="w-[120px]">Direction</TableHead>
          <TableHead className="w-[90px]">
            Issued <span aria-hidden="true">↓</span>
            <span className="sr-only">, newest first</span>
          </TableHead>
          <TableHead className="w-[190px]">Due</TableHead>
          <TableHead className="w-[110px] text-right">Total</TableHead>
          <TableHead className="w-[220px]">Status</TableHead>
          <TableHead className="w-[44px]">
            <span className="sr-only">File</span>
          </TableHead>
          <TableHead className="w-[48px]">
            <span className="sr-only">Actions</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>{children}</TableBody>
    </Table>
  );
}

/** A phone row: number, direction and total, then counterparty, dates and status. */
function InvoiceListContent({ invoice, businessCurrency }: { invoice: Schemas["InvoiceResponse"]; businessCurrency: string }) {
  return (
    <div className="flex min-w-0 flex-1 flex-col gap-1.5">
      <div className="flex items-center justify-between gap-3">
        <span className="flex min-w-0 items-center gap-2">
          <InvoiceNumberLink invoice={invoice} />
          <span className="text-xs">
            <DirectionCell direction={invoice.direction} />
          </span>
        </span>
        <span className="shrink-0 text-[13px] font-medium tabular-nums">
          {formatInvoiceMoney(invoice.total, invoice.currency, businessCurrency)}
        </span>
      </div>
      <span className="truncate text-[13px] font-medium text-foreground">{invoice.counterparty_name}</span>
      <p className="flex flex-wrap items-center gap-x-1.5 text-xs/4 text-muted-foreground">
        <span>Issued {formatShortDate(parseLocalDate(invoice.issue_date))}</span>
        {invoice.due_date && (
          <>
            <span aria-hidden="true">·</span>
            <span className="inline-flex items-center gap-1">
              Due <DueCell due={invoice.due_date} overdue={invoice.overdue} />
            </span>
          </>
        )}
      </p>
      <div className="flex items-center justify-between gap-3">
        <StatusCell invoice={invoice} />
        {invoice.has_file && (
          <span className="-my-1.5">
            <FileCell invoice={invoice} />
          </span>
        )}
      </div>
    </div>
  );
}

function TableSkeleton() {
  return useIsMobile() ? <ListSkeleton /> : <DesktopTableSkeleton />;
}

function ListSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading invoices">
      <ul className="divide-y divide-border">
        {["w-1/2", "w-2/3", "w-3/5", "w-3/4", "w-1/2", "w-2/3"].map((width, i) => (
          <li key={i} className="flex flex-col gap-2 px-4 py-3">
            <span className="flex items-center justify-between gap-4">
              <Skeleton className="h-4 w-24" />
              <Skeleton className="h-3.5 w-16" />
            </span>
            <Skeleton className={`h-3.5 ${width}`} />
            <Skeleton className="h-3 w-2/5" />
            <Skeleton className="h-4 w-20" />
          </li>
        ))}
      </ul>
      <div className="flex min-h-[53px] items-center border-t border-border px-4">
        <Skeleton className="h-3.5 w-40" />
      </div>
    </div>
  );
}

function DesktopTableSkeleton() {
  const widths = ["w-3/4", "w-1/2", "w-2/3", "w-3/5", "w-4/5", "w-1/2", "w-2/3", "w-3/4"];
  return (
    <div aria-busy="true" aria-label="Loading invoices">
      <InvoiceTableFrame>
        {widths.map((width, i) => (
          <TableRow key={i} className="h-[37px] hover:bg-transparent">
            <TableCell>
              <Skeleton className="h-3.5 w-24" />
            </TableCell>
            <TableCell>
              <Skeleton className={`h-3.5 ${width}`} />
            </TableCell>
            <TableCell>
              <Skeleton className="h-3.5 w-16" />
            </TableCell>
            <TableCell>
              <Skeleton className="h-3.5 w-12" />
            </TableCell>
            <TableCell>
              <Skeleton className="h-3.5 w-12" />
            </TableCell>
            <TableCell>
              <Skeleton className="ml-auto h-3.5 w-16" />
            </TableCell>
            <TableCell>
              <Skeleton className="h-3.5 w-24" />
            </TableCell>
            <TableCell />
            <TableCell />
          </TableRow>
        ))}
      </InvoiceTableFrame>
      <div className="flex min-h-[53px] items-center border-t border-border px-4">
        <Skeleton className="h-3.5 w-40" />
      </div>
    </div>
  );
}

function InvoiceTable({
  businessId,
  filters,
  card,
}: {
  businessId: string;
  filters: InvoiceFilters;
  card: CardProps;
}) {
  const { data, hasNextPage, fetchNextPage, isFetchingNextPage, isFetchNextPageError } = useSuspenseInfiniteQuery(
    invoicesQuery(businessId, filters),
  );
  const rows = data.pages.flatMap((page) => page.items);
  const businessCurrency = useBusinessCurrency(businessId);
  const isMobile = useIsMobile();

  return (
    <InvoiceCard {...card}>
      {rows.length === 0 ? (
        <NoInvoices businessId={businessId} filters={filters} />
      ) : (
        isMobile ? (
          <ul className="divide-y divide-border">
            {rows.map((invoice) => (
              <InvoiceRow key={invoice.id} invoice={invoice} layout="list">
                <InvoiceListContent invoice={invoice} businessCurrency={businessCurrency} />
              </InvoiceRow>
            ))}
          </ul>
        ) : (
          <InvoiceTableFrame>
            {rows.map((invoice) => (
              <InvoiceRow key={invoice.id} invoice={invoice}>
                <TableCell>
                  <InvoiceNumberLink invoice={invoice} />
                </TableCell>
                <TableCell>
                  <span className="block truncate font-medium" title={invoice.counterparty_name}>
                    {invoice.counterparty_name}
                  </span>
                </TableCell>
                <TableCell>
                  <DirectionCell direction={invoice.direction} />
                </TableCell>
                <TableCell className="text-muted-foreground">
                  {formatShortDate(parseLocalDate(invoice.issue_date))}
                </TableCell>
                <TableCell>
                  <DueCell due={invoice.due_date} overdue={invoice.overdue} />
                </TableCell>
                <TableCell className="text-right font-medium tabular-nums">
                  {formatInvoiceMoney(invoice.total, invoice.currency, businessCurrency)}
                </TableCell>
                <TableCell>
                  <StatusCell invoice={invoice} />
                </TableCell>
                <TableCell className="px-1 py-0">
                  <FileCell invoice={invoice} />
                </TableCell>
              </InvoiceRow>
            ))}
          </InvoiceTableFrame>
        )
      )}

      {rows.length > 0 && (
        // Same height with or without "Load more" (and as the skeleton footer): no shift.
        <div className="flex min-h-[53px] flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-border px-4 py-2.5">
          <p className="text-[13px] text-muted-foreground">
            Showing {rows.length} {rows.length === 1 ? "invoice" : "invoices"}
          </p>
          <div className="flex items-center gap-3">
            {isFetchNextPageError && !isFetchingNextPage && (
              <span role="alert" className="text-[13px] text-destructive">
                Couldn't load more invoices.
              </span>
            )}
            {hasNextPage && (
              <Button variant="outline" disabled={isFetchingNextPage} onClick={() => fetchNextPage()}>
                {isFetchingNextPage ? "Loading…" : "Load more"}
              </Button>
            )}
          </div>
        </div>
      )}
    </InvoiceCard>
  );
}

// ── States (SPEC-N23 §4) ──

const STATUS_LABELS = { unmatched: "Unmatched", partial: "Partial", matched: "Matched" } as const;

const EMPTY_TABS = {
  matched: { title: "No matched invoices yet", description: "An invoice shows up here once a bank transaction is matched to it." },
  unmatched: { title: "No unmatched invoices", description: "Every invoice has a payment." },
  partial: { title: "No partial invoices", description: "No invoice is part-paid." },
} as const;

function NoInvoices({ businessId, filters }: { businessId: string; filters: InvoiceFilters }) {
  const { href } = useFilterUrl(PAGE);
  const counterpartyName = useCounterpartyLabel(businessId, filters.counterparty_id);
  const { status, direction, q, from, to, counterparty_id } = filters;
  const filtered = Boolean(direction || q || from || to || counterparty_id);

  if (filtered) {
    const active = [
      status && STATUS_LABELS[status],
      direction && (direction === "payable" ? "Payable" : "Receivable"),
      counterparty_id && (counterpartyName ?? "Selected counterparty"),
      q && `“${q}”`,
      (from || to) && formatRange(from, to),
    ].filter(Boolean);
    return (
      <Empty className="py-12">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <SearchXIcon />
          </EmptyMedia>
          <EmptyTitle>No invoices match these filters</EmptyTitle>
          <EmptyDescription>{active.join(" · ")}</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          {/* Clears the filters but keeps the tab, like Reset. */}
          <Button
            variant="outline"
            render={<Link to={href({ q: undefined, from: undefined, to: undefined, direction: undefined, counterparty_id: undefined })} />}
            nativeButton={false}
          >
            Clear filters
          </Button>
        </EmptyContent>
      </Empty>
    );
  }

  if (status) {
    const copy = EMPTY_TABS[status];
    return (
      <Empty className="py-12">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <CircleCheckIcon />
          </EmptyMedia>
          <EmptyTitle>{copy.title}</EmptyTitle>
          <EmptyDescription>{copy.description}</EmptyDescription>
        </EmptyHeader>
        {status === "matched" && (
          <EmptyContent>
            <Button variant="link" className="underline" render={<Link to={`/b/${businessId}/reconciliation`} />} nativeButton={false}>
              Go to Reconciliation
            </Button>
          </EmptyContent>
        )}
      </Empty>
    );
  }

  return (
    <Empty className="py-12">
      <EmptyHeader>
        <EmptyMedia variant="icon" className="bg-secondary text-secondary-foreground">
          <FileTextIcon />
        </EmptyMedia>
        <EmptyTitle>No invoices yet</EmptyTitle>
        <EmptyDescription>
          Record the bills you pay and the invoices you issue, then AutoLedge can find the bank transactions that paid
          them.
        </EmptyDescription>
      </EmptyHeader>
      <EmptyContent>
        <div className="flex flex-row justify-center gap-2">
          <ImportButton />
          <NewInvoiceButton />
        </div>
        <TemplateLink>Download the Excel template</TemplateLink>
      </EmptyContent>
    </Empty>
  );
}

function LoadError({ onRetry }: { onRetry: () => void }) {
  return (
    <Empty className="py-12">
      <EmptyHeader>
        <EmptyMedia variant="icon" className="bg-negative-tint text-destructive">
          <TriangleAlertIcon />
        </EmptyMedia>
        <EmptyTitle>Couldn't load your invoices</EmptyTitle>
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
