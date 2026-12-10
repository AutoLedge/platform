import { Suspense, type ReactNode } from "react";
import { Link, useLoaderData, useParams } from "react-router";
import { useSuspenseInfiniteQuery } from "@tanstack/react-query";
import { LinkIcon, SearchXIcon, ArrowLeftRightIcon } from "lucide-react";
import { MatchStatus } from "@/components/reconciliation/match-status";
import { FilterRow, TransactionStatusTabs } from "@/components/transactions/transaction-filters";
import {
  transactionFiltersActive,
  useTransactionTabCounts,
  type TransactionTabCounts,
} from "@/components/transactions/transaction-hooks";
import { TransactionRowMenu } from "@/components/transactions/transaction-row-menu";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/api";
import { formatAccount, formatMoney, formatShortDate, parseLocalDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useMediaQuery } from "@/hooks/use-media-query";
import { useIsMobile } from "@/hooks/use-mobile";
import { useBusinessCurrency } from "@/queries/businesses";
import { transactionsQuery, type TransactionFilters } from "@/queries/transactions";
import type { transactionsLoader } from "@/routes/transactions/transactions-loaders";

type Transaction = Schemas["TransactionResponse"];

// Plaid's primary categories. The API sends the detailed one (e.g. FOOD_AND_DRINK_COFFEE),
// whose prefix is one of these.
const PRIMARY_CATEGORIES = [
  "INCOME", "TRANSFER_IN", "TRANSFER_OUT", "LOAN_PAYMENTS", "LOAN_DISBURSEMENTS", "BANK_FEES",
  "ENTERTAINMENT", "FOOD_AND_DRINK", "GENERAL_MERCHANDISE", "HOME_IMPROVEMENT", "MEDICAL",
  "PERSONAL_CARE", "GENERAL_SERVICES", "GOVERNMENT_AND_NON_PROFIT", "TRANSPORTATION", "TRAVEL",
  "RENT_AND_UTILITIES",
];

function sentenceCase(code: string) {
  const words = code.toLowerCase().replace(/_/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** "FOOD_AND_DRINK_COFFEE" → "Food and drink · Coffee". */
function formatCategory(category: string | null) {
  if (!category) return "—";
  const primary = PRIMARY_CATEGORIES.find((prefix) => category.startsWith(`${prefix}_`));
  if (!primary) return sentenceCase(category);
  return `${sentenceCase(primary)} · ${sentenceCase(category.slice(primary.length + 1))}`;
}

// ── Route component ──

export default function Transactions() {
  const businessId = useParams().businessId!;
  const { filters, invalidRange } = useLoaderData<typeof transactionsLoader>();
  // Here, not in the tabs: this component stays mounted across filter changes (the cards below
  // remount with each Suspense key), so the previous counts stay on screen while new ones load.
  const tabCounts = useTransactionTabCounts(businessId, filters, !invalidRange);
  const card = {
    reconciliation: filters.reconciliation,
    tabCounts,
    filtered: transactionFiltersActive(filters),
  };

  return (
    // SPEC.md → Transactions page: no visible title (the breadcrumb names the page).
    // The frame renders at once; the accounts picker and the table suspend on their own data.
    <main className="mx-auto flex w-full max-w-[1240px] flex-col gap-4 px-8 pt-6 pb-10 max-md:px-4">
      <h1 className="sr-only">Transactions</h1>
      <FilterRow filters={filters} businessId={businessId} />
      {invalidRange ? (
        <TableCard {...card}>
          <p role="alert" className="px-4 py-10 text-center text-[13px] text-destructive">
            'From' must be on or before 'To'.
          </p>
        </TableCard>
      ) : (
        // Keyed by the filters: each filter change mounts a NEW boundary, which shows the skeleton
        // (React would otherwise keep the old rows on screen during the router's transition).
        // Load more keeps the same key; filters cached in the last 30 s render without a skeleton.
        <Suspense
          key={JSON.stringify(filters)}
          fallback={
            <TableCard {...card}>
              <TableSkeleton />
            </TableCard>
          }
        >
          <TransactionTable businessId={businessId} filters={filters} card={card} />
        </Suspense>
      )}
    </main>
  );
}

const COLUMN_COUNT = 8;

/**
 * Date · Vendor · Account · Category · Status · Invoices · Amount · Actions. Below 1536 Account is
 * hidden and below 1280 Category too (it moves under the vendor); below 1280 the rest
 * narrows the rest, so Vendor keeps room. Phones get a list.
 */
function TransactionTableFrame({ children }: { children: ReactNode }) {
  return (
    <Table className="min-w-[960px] table-fixed md:min-w-0">
      <colgroup>
        <col className="w-[112px] md:max-xl:w-[88px]" />
        <col />
        <col className="w-[170px] md:max-2xl:hidden" />
        <col className="w-[180px] md:max-xl:hidden" />
        <col className="w-[160px] md:max-xl:w-[136px]" />
        <col className="w-[150px] md:max-xl:w-[112px]" />
        <col className="w-[130px] md:max-xl:w-[112px]" />
        <col className="w-[48px]" />
      </colgroup>
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead>Date</TableHead>
          <TableHead>Vendor</TableHead>
          <TableHead className="md:max-2xl:hidden">Account</TableHead>
          <TableHead className="md:max-xl:hidden">Category</TableHead>
          <TableHead>Status</TableHead>
          <TableHead>Invoices</TableHead>
          <TableHead className="text-right">Amount</TableHead>
          <TableHead>
            <span className="sr-only">Actions</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>{children}</TableBody>
    </Table>
  );
}

const SKELETON_WIDTHS = ["w-3/4", "w-1/2", "w-2/3", "w-3/5", "w-4/5", "w-1/2", "w-2/3", "w-3/4"];

function TableSkeleton() {
  return useIsMobile() ? <ListSkeleton /> : <DesktopTableSkeleton />;
}

/** The phone layout's skeleton: the same card rows as the list. */
function ListSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading transactions">
      <ul className="divide-y divide-border">
        {SKELETON_WIDTHS.map((width, i) => (
          <li key={i} className="flex flex-col gap-2 px-4 py-3">
            <span className="flex items-center justify-between gap-4">
              <Skeleton className={cn("h-3.5", width)} />
              <Skeleton className="h-3.5 w-16" />
            </span>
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

/** Same columns and row height as the table, so nothing jumps when the rows arrive. */
function DesktopTableSkeleton() {
  const widths = SKELETON_WIDTHS;
  return (
    <div aria-busy="true" aria-label="Loading transactions">
      <TransactionTableFrame>
          {widths.map((width, i) => (
            <TableRow key={i} className="hover:bg-transparent">
              <TableCell>
                <Skeleton className="h-3.5 w-12" />
              </TableCell>
              {/* Two lines like a real vendor cell: merchant (18px line) + description (16px line). */}
              <TableCell>
                <span className="flex h-[18px] items-center">
                  <Skeleton className={cn("h-3.5", width)} />
                </span>
                <span className="flex h-4 items-center">
                  <Skeleton className="h-3 w-2/5" />
                </span>
              </TableCell>
              <TableCell className="md:max-2xl:hidden">
                <Skeleton className="h-3.5 w-28" />
              </TableCell>
              <TableCell className="md:max-xl:hidden">
                <Skeleton className="h-3.5 w-32" />
              </TableCell>
              <TableCell>
                <Skeleton className="h-3.5 w-20" />
              </TableCell>
              <TableCell>
                <Skeleton className="h-3.5 w-16" />
              </TableCell>
              <TableCell>
                <Skeleton className="ml-auto h-3.5 w-16" />
              </TableCell>
              <TableCell />
            </TableRow>
          ))}
      </TransactionTableFrame>
      <div className="flex min-h-[53px] items-center border-t border-border px-4">
        <Skeleton className="h-3.5 w-40" />
      </div>
    </div>
  );
}

/** What the card's header needs: the current tab, the tab counts and whether a filter is on. */
type CardProps = {
  reconciliation: TransactionFilters["reconciliation"];
  tabCounts: TransactionTabCounts;
  filtered: boolean;
};

function TableCard({
  reconciliation,
  tabCounts,
  filtered,
  aside,
  children,
}: CardProps & {
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-label="Bank transactions" className="overflow-hidden rounded-lg border border-border bg-card">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border p-2">
        <TransactionStatusTabs reconciliation={reconciliation} tabCounts={tabCounts} />
        <span className="flex-1" />
        <span className="pr-2 text-xs text-muted-foreground">
          {filtered ? "Counts match your filters, not just this page" : "Counts cover every transaction, not just this page"}
          {aside}
        </span>
      </div>
      {children}
    </section>
  );
}

// ── Results ──

function TransactionTable({
  businessId,
  filters,
  card,
}: {
  businessId: string;
  filters: TransactionFilters;
  card: CardProps;
}) {
  const { data, hasNextPage, fetchNextPage, isFetchingNextPage, isFetchNextPageError } = useSuspenseInfiniteQuery(
    transactionsQuery(businessId, filters),
  );
  const rows = data.pages.flatMap((page) => page.items);
  const filtered = Object.keys(filters).length > 0;
  const businessCurrency = useBusinessCurrency(businessId);
  const allInBusinessCurrency = rows.length > 0 && rows.every((row) => row.currency === businessCurrency);

  // "All" tab: loaded pending rows first under PENDING, the rest under CLEARED (SPEC → Pending).
  const pendingRows = filters.reconciliation === undefined ? rows.filter((row) => row.pending) : [];
  const grouped = pendingRows.length > 0;
  const clearedRows = grouped ? rows.filter((row) => !row.pending) : rows;

  const pagePath = `/b/${businessId}/transactions`;

  return (
    <TableCard {...card} aside={allInBusinessCurrency && ` · All amounts in ${businessCurrency}`}>
      {rows.length === 0 ? (
        filtered ? (
          <Empty className="py-12">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <SearchXIcon />
              </EmptyMedia>
              <EmptyTitle>No transactions match these filters</EmptyTitle>
              <EmptyDescription>Try a wider date range or another account, or clear the filters.</EmptyDescription>
            </EmptyHeader>
            <EmptyContent>
              <Button variant="outline" render={<Link to={pagePath} />} nativeButton={false}>
                Clear filters
              </Button>
            </EmptyContent>
          </Empty>
        ) : (
          <Empty className="py-12">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <ArrowLeftRightIcon />
              </EmptyMedia>
              <EmptyTitle>No transactions yet</EmptyTitle>
              <EmptyDescription>Connect a bank account and its transactions show up here.</EmptyDescription>
            </EmptyHeader>
            <EmptyContent>
              <Button render={<Link to={`/b/${businessId}/connections`} />} nativeButton={false}>
                <LinkIcon data-icon="inline-start" />
                Go to Connections
              </Button>
            </EmptyContent>
          </Empty>
        )
      ) : (
        <TransactionRows
          businessId={businessId}
          businessCurrency={businessCurrency}
          groups={
            grouped
              ? [
                  { label: `Pending · ${pendingRows.length}`, rows: pendingRows },
                  ...(clearedRows.length > 0 ? [{ label: "Cleared", rows: clearedRows }] : []),
                ]
              : [{ label: null, rows: clearedRows }]
          }
        />
      )}

      {/* Same height with or without "Load more" (and as the skeleton footer): no shift. */}
      <div className="flex min-h-[53px] flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-border px-4 py-2.5">
        <p className="text-[13px] text-muted-foreground">
          Showing {rows.length} {rows.length === 1 ? "transaction" : "transactions"}
        </p>
        <div className="flex items-center gap-3">
          {isFetchNextPageError && !isFetchingNextPage && (
            <span role="alert" className="text-[13px] text-destructive">
              Couldn't load more transactions.
            </span>
          )}
          {hasNextPage && (
            <Button variant="outline" disabled={isFetchingNextPage} onClick={() => fetchNextPage()}>
              {isFetchingNextPage ? "Loading…" : "Load more"}
            </Button>
          )}
        </div>
      </div>
    </TableCard>
  );
}

type RowGroup = { label: string | null; rows: Transaction[] };

function TransactionRows({
  businessId,
  businessCurrency,
  groups,
}: {
  businessId: string;
  businessCurrency: string;
  groups: RowGroup[];
}) {
  const isMobile = useIsMobile();
  if (isMobile) {
    return (
      <ul className="divide-y divide-border">
        {groups.map((group) => [
          group.label && (
            <li key={`group-${group.label}`} className="bg-background px-4 py-1.5 text-xs/4 font-medium text-muted-foreground uppercase">
              {group.label}
            </li>
          ),
          ...group.rows.map((transaction) => (
            <TransactionListItem
              key={transaction.id}
              businessId={businessId}
              transaction={transaction}
              businessCurrency={businessCurrency}
            />
          )),
        ])}
      </ul>
    );
  }
  return (
    <TransactionTableFrame>
      {groups.map((group) => [
        group.label && <GroupHeader key={`group-${group.label}`}>{group.label}</GroupHeader>,
        ...group.rows.map((transaction) => (
          <TransactionRow
            key={transaction.id}
            businessId={businessId}
            transaction={transaction}
            businessCurrency={businessCurrency}
          />
        )),
      ])}
    </TransactionTableFrame>
  );
}

/** What a row shows, worked out once for both the table row and the phone card. */
function rowDisplay(transaction: Transaction, businessCurrency: string) {
  // Plaid's sign: positive is money out of the account, negative is money in.
  const outflow = !transaction.amount.startsWith("-");
  const money = (value: string) => formatMoney(value, transaction.currency, { unsigned: true, businessCurrency });
  const status = transaction.reconciliation_status ?? "pending";
  const partial = status === "partial";
  return {
    outflow,
    money,
    status: status as typeof status,
    partial,
    category: formatCategory(transaction.category),
    amountClass: transaction.pending ? "text-muted-foreground" : outflow ? "text-foreground" : "text-positive",
    amount: (
      <>
        <span className="sr-only">{outflow ? "Money out" : "Money in"} </span>
        {outflow ? "−" : "+"}
        {money(transaction.amount)}
      </>
    ),
  };
}

/** A phone row: vendor and amount, then date and account, then status and invoices. */
function TransactionListItem({
  businessId,
  transaction,
  businessCurrency,
}: {
  businessId: string;
  transaction: Transaction;
  businessCurrency: string;
}) {
  const { money, status, partial, category, amount, amountClass } = rowDisplay(transaction, businessCurrency);
  return (
    <li className="flex items-start gap-1 py-3 pr-2 pl-4">
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <div className="flex items-baseline justify-between gap-3">
          <span className="min-w-0 truncate text-[13px] font-medium text-foreground">
            {transaction.merchant_name || transaction.description}
          </span>
          <span className={cn("shrink-0 text-[13px] font-medium tabular-nums", amountClass)}>{amount}</span>
        </div>
        <p className="truncate text-xs/4 text-muted-foreground">
          {[
            formatShortDate(parseLocalDate(transaction.date)),
            formatAccount(transaction.account_name, transaction.account_mask),
            category !== "—" ? category : null,
          ]
            .filter(Boolean)
            .join(" · ")}
        </p>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <MatchStatus status={status} detail={partial ? `${money(transaction.matched_amount)} matched` : undefined} />
          {transaction.invoices.length > 0 && (
            <InvoiceChips
              businessId={businessId}
              invoices={transaction.invoices}
              withAmounts={partial || transaction.invoices.length > 1}
              money={money}
            />
          )}
        </div>
      </div>
      <TransactionRowMenu transaction={transaction} businessId={businessId} />
    </li>
  );
}

/** Spans the columns on screen: a span over hidden ones would add empty columns that take room. */
function GroupHeader({ children }: { children: string }) {
  const showsCategory = useMediaQuery("(min-width: 1280px)");
  const showsAccount = useMediaQuery("(min-width: 1536px)");
  const columns = COLUMN_COUNT - (showsCategory ? 0 : 1) - (showsAccount ? 0 : 1);
  return (
    <TableRow className="hover:bg-background">
      <TableCell colSpan={columns} className="h-auto bg-background py-1.5 text-xs/4 font-medium text-muted-foreground uppercase">
        {children}
      </TableCell>
    </TableRow>
  );
}

function TransactionRow({
  businessId,
  transaction,
  businessCurrency,
}: {
  businessId: string;
  transaction: Transaction;
  businessCurrency: string;
}) {
  const { money, status, partial, category, amount, amountClass } = rowDisplay(transaction, businessCurrency);

  return (
    <TableRow>
      <TableCell>{formatShortDate(parseLocalDate(transaction.date))}</TableCell>
      <TableCell>
        <span className="block truncate font-medium">{transaction.merchant_name || transaction.description}</span>
        {transaction.merchant_name && (
          <span className="block truncate text-xs text-muted-foreground">{transaction.description}</span>
        )}
        {/* Tablet: the Category column is hidden, so the category moves under the vendor. */}
        <span className="hidden truncate text-xs text-muted-foreground md:max-xl:block">{category}</span>
      </TableCell>
      <TableCell className="md:max-2xl:hidden">
        <span className="block truncate">{formatAccount(transaction.account_name, transaction.account_mask)}</span>
      </TableCell>
      <TableCell className="md:max-xl:hidden">
        <span className="block truncate">{category}</span>
      </TableCell>
      <TableCell>
        <MatchStatus status={status} detail={partial ? `${money(transaction.matched_amount)} matched` : undefined} />
      </TableCell>
      <TableCell>
        <InvoiceChips
          businessId={businessId}
          invoices={transaction.invoices}
          withAmounts={partial || transaction.invoices.length > 1}
          money={money}
        />
      </TableCell>
      <TableCell className={cn("text-right font-medium tabular-nums", amountClass)}>{amount}</TableCell>
      <TableCell className="py-0 pr-2 pl-0">
        <TransactionRowMenu transaction={transaction} businessId={businessId} />
      </TableCell>
    </TableRow>
  );
}

/** One brand chip per invoice the transaction pays; each opens that invoice's sheet. */
function InvoiceChips({
  businessId,
  invoices,
  withAmounts,
  money,
}: {
  businessId: string;
  invoices: Transaction["invoices"];
  withAmounts: boolean;
  money: (value: string) => string;
}) {
  if (invoices.length === 0) return <span className="text-muted-foreground">–</span>;
  return (
    <ul className="flex flex-col items-start gap-1">
      {invoices.map((invoice) => (
        <li key={invoice.match_id} className="flex max-w-full min-w-0 items-center gap-1.5">
          <Badge
            variant="brand"
            className="max-w-full min-w-0 rounded-xs no-underline hover:bg-secondary"
            render={
              <Link
                to={`/b/${businessId}/invoices/${encodeURIComponent(invoice.invoice_id)}`}
                aria-label={`Invoice ${invoice.invoice_number} · ${invoice.counterparty_name}`}
              />
            }
          >
            <span className="truncate">{invoice.invoice_number}</span>
          </Badge>
          {withAmounts && <span className="text-xs whitespace-nowrap text-muted-foreground">{money(invoice.amount)}</span>}
        </li>
      ))}
    </ul>
  );
}
