import { Suspense } from "react";
import { Link } from "react-router";
import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { XIcon } from "lucide-react";
import { DateFilter, FilterButtonContent, StatusTabLinks, TableSearch } from "@/components/filters/filter-controls";
import { activeFilterClass, filterButtonClass } from "@/components/filters/filter-styles";
import { useFilterUrl } from "@/components/filters/filter-url";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Skeleton } from "@/components/ui/skeleton";
import { DATE_PRESETS } from "@/lib/date-ranges";
import { formatAccount } from "@/lib/format";
import { cn } from "@/lib/utils";
import { invoiceQuery } from "@/queries/invoices";
import { accountsQuery } from "@/queries/plaid";
import type { TransactionFilters } from "@/queries/transactions";
import { transactionFiltersActive, type TransactionTabCounts } from "./transaction-hooks";

const PAGE = "transactions";

// ── Accounts → account_id ──

export function AccountsFilter({ businessId, accountId }: { businessId: string; accountId: string | undefined }) {
  const { apply } = useFilterUrl(PAGE);
  // Suspends until the loader's prefetch resolves; FilterRow shows a skeleton button meanwhile.
  const { data: accounts } = useSuspenseQuery(accountsQuery(businessId));
  const current = accounts.find((a) => a.id === accountId);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button variant="outline" size="lg" className={filterButtonClass} />}>
        <FilterButtonContent
          label="Accounts"
          value={current ? formatAccount(current.name, current.mask) : "All accounts"}
        />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-[272px]">
        <DropdownMenuRadioGroup value={accountId ?? ""} onValueChange={(value: string) => apply({ account_id: value })}>
          <DropdownMenuRadioItem value="">All accounts</DropdownMenuRadioItem>
          {accounts.length > 0 && <DropdownMenuSeparator />}
          {accounts.map((account) => (
            <DropdownMenuRadioItem key={account.id} value={account.id}>
              <span className="truncate">
                {account.name}
                {account.mask && <span className="font-mono text-muted-foreground"> ••{account.mask}</span>}
                {!account.connected && <span className="text-muted-foreground"> (disconnected)</span>}
              </span>
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

// ── Status tabs → reconciliation ──

export function TransactionStatusTabs({
  reconciliation,
  tabCounts,
}: {
  reconciliation: TransactionFilters["reconciliation"];
  /** From useTransactionTabCounts: each tab's number with the other filters applied. */
  tabCounts: TransactionTabCounts;
}) {
  const { counts, loading } = tabCounts;
  const count = (n: number | undefined) => (loading ? ("loading" as const) : n);
  return (
    <StatusTabLinks
      page={PAGE}
      param="reconciliation"
      current={reconciliation}
      label="Match status"
      tabs={[
        { label: "All", value: undefined, count: count(counts?.total) },
        { label: "Unmatched", value: "unmatched", count: count(counts?.unmatched) },
        { label: "Partial", value: "partial", count: count(counts?.partial) },
        { label: "Matched", value: "matched", count: count(counts?.matched) },
        { label: "No invoice needed", value: "no_invoice_needed", count: count(counts?.no_invoice_needed) },
        { label: "Pending", value: "pending", count: count(counts?.pending) },
      ]}
    />
  );
}

// ── Invoice → invoice_id (from an invoice's "View in Transactions") ──

/** "Invoice INV-1 · Acme Ltd", removable. Removing it keeps every other filter. */
function InvoiceChip({ businessId, invoiceId }: { businessId: string; invoiceId: string }) {
  const { href } = useFilterUrl(PAGE);
  // Not Suspense: an unknown or stale id (404) still shows a chip that can be removed.
  const { data: invoice } = useQuery(invoiceQuery(businessId, invoiceId));
  const label = invoice ? `Invoice ${invoice.invoice_number} · ${invoice.counterparty_name}` : "Invoice";
  return (
    <Button
      variant="outline"
      size="lg"
      className={cn(filterButtonClass, activeFilterClass, "max-w-[320px]")}
      render={<Link to={href({ invoice_id: undefined })} aria-label={`Remove the filter: ${label}`} />}
      nativeButton={false}
    >
      <span className="truncate">{label}</span>
      <XIcon aria-hidden="true" />
    </Button>
  );
}

/**
 * Filter row: search, Date, the invoice chip, Reset, spacer, Accounts. One horizontally scrolling
 * row on tablet. Reset clears every filter but keeps the status tab, as on Invoices.
 */
export function FilterRow({ filters, businessId }: { filters: TransactionFilters; businessId: string }) {
  const { href } = useFilterUrl(PAGE);
  const filtered = transactionFiltersActive(filters);
  return (
    <div className="flex flex-wrap items-center gap-2 md:max-lg:-mx-1 md:max-lg:flex-nowrap md:max-lg:overflow-x-auto md:max-lg:px-1 md:max-lg:py-1">
      <TableSearch page={PAGE} q={filters.q} placeholder="Search transactions" label="Search transactions" />
      <DateFilter page={PAGE} label="Date" from={filters.from} to={filters.to} presets={DATE_PRESETS} />
      {filters.invoice_id && <InvoiceChip businessId={businessId} invoiceId={filters.invoice_id} />}
      {filtered && (
        <Button
          variant="link"
          className="px-2 underline"
          render={
            <Link
              to={href({
                q: undefined,
                from: undefined,
                to: undefined,
                account_id: undefined,
                invoice_id: undefined,
              })}
            />
          }
          nativeButton={false}
        >
          Reset
        </Button>
      )}
      <span className="flex-1" />
      <Suspense fallback={<Skeleton className={cn(filterButtonClass, "w-[200px]")} aria-label="Loading accounts" />}>
        <AccountsFilter businessId={businessId} accountId={filters.account_id} />
      </Suspense>
    </div>
  );
}
