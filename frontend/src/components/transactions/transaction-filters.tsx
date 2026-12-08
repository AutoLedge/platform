import { Suspense } from "react";
import { useSuspenseQuery } from "@tanstack/react-query";
import { DateFilter, FilterButtonContent, StatusTabLinks, TableSearch } from "@/components/filters/filter-controls";
import { filterButtonClass } from "@/components/filters/filter-styles";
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
import { accountsQuery } from "@/queries/plaid";
import type { TransactionFilters } from "@/queries/transactions";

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

// ── Status tabs → pending ──

export function StatusTabs({ pending }: { pending: TransactionFilters["pending"] }) {
  return (
    <StatusTabLinks
      page={PAGE}
      param="pending"
      current={pending}
      label="Status"
      tabs={[
        { label: "All", value: undefined },
        { label: "Pending", value: "true" },
        { label: "Posted", value: "false" },
      ]}
    />
  );
}

/** Filter row: search, Date, spacer, Accounts. One horizontally scrolling row on tablet. */
export function FilterRow({ filters, businessId }: { filters: TransactionFilters; businessId: string }) {
  return (
    <div className="flex flex-wrap items-center gap-2 md:max-lg:-mx-1 md:max-lg:flex-nowrap md:max-lg:overflow-x-auto md:max-lg:px-1 md:max-lg:py-1">
      <TableSearch page={PAGE} q={filters.q} placeholder="Search transactions" label="Search transactions" />
      <DateFilter page={PAGE} label="Date" from={filters.from} to={filters.to} presets={DATE_PRESETS} />
      <span className="flex-1" />
      <Suspense fallback={<Skeleton className={cn(filterButtonClass, "w-[200px]")} aria-label="Loading accounts" />}>
        <AccountsFilter businessId={businessId} accountId={filters.account_id} />
      </Suspense>
    </div>
  );
}
