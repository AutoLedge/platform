// Invoices filter row and status tabs (SPEC-N23 §2–§3). Every filter is a URL parameter.
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowDownLeftIcon, ArrowUpRightIcon, FileSpreadsheetIcon, PlusIcon } from "lucide-react";
import { DateFilter, FilterButtonContent, StatusTabLinks, TableSearch } from "@/components/filters/filter-controls";
import { activeFilterClass, filterButtonClass } from "@/components/filters/filter-styles";
import { useFilterUrl } from "@/components/filters/filter-url";
import { Button } from "@/components/ui/button";
import { Command, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { INVOICE_DATE_PRESETS } from "@/lib/date-ranges";
import { cn } from "@/lib/utils";
import { counterpartiesQuery, type InvoiceFilters } from "@/queries/invoices";
import { reconciliationSummaryQuery } from "@/queries/reconciliation";
import { useCounterpartyName, useDebouncedValue } from "./invoice-hooks";

const PAGE = "invoices";

// ── Counterparty → counterparty_id ──

function CounterpartyFilter({ businessId, filters }: { businessId: string; filters: InvoiceFilters }) {
  const { apply } = useFilterUrl(PAGE);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const q = useDebouncedValue(text.trim().slice(0, 100));
  const selectedId = filters.counterparty_id;
  const selectedName = useCounterpartyName(businessId, filters);
  const { data: counterparties, isPending, isError } = useQuery({
    ...counterpartiesQuery(businessId, q),
    enabled: open,
    placeholderData: keepPreviousData,
  });

  function choose(id: string | undefined) {
    apply({ counterparty_id: id });
    setOpen(false);
  }

  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) setText("");
      }}
    >
      <PopoverTrigger
        render={
          <Button variant="outline" size="lg" className={cn(filterButtonClass, selectedId && activeFilterClass)} />
        }
      >
        <FilterButtonContent label="Counterparty" value={selectedId ? (selectedName ?? "Selected") : "All"} />
      </PopoverTrigger>
      <PopoverContent align="start" className="w-[300px] p-0">
        {/* The API searches; cmdk only handles the keyboard. */}
        <Command shouldFilter={false}>
          <CommandInput value={text} onValueChange={setText} placeholder="Search counterparties" aria-label="Search counterparties" />
          <CommandList>
            <CommandItem value="all" data-checked={!selectedId} onSelect={() => choose(undefined)}>
              All counterparties
            </CommandItem>
            {counterparties?.map((counterparty) => (
              <CommandItem
                key={counterparty.id}
                value={counterparty.id}
                data-checked={counterparty.id === selectedId}
                onSelect={() => choose(counterparty.id)}
              >
                <span className="truncate" title={counterparty.name}>
                  {counterparty.name}
                </span>
              </CommandItem>
            ))}
            {isPending ? (
              <p className="px-2 py-3 text-[13px] text-muted-foreground">Loading…</p>
            ) : isError ? (
              <p role="alert" className="px-2 py-3 text-[13px] text-destructive">
                Couldn't load counterparties.
              </p>
            ) : (
              q &&
              counterparties?.length === 0 && (
                <p className="px-2 py-3 text-[13px] text-muted-foreground">No counterparty matches “{q}”.</p>
              )
            )}
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}

// ── Direction → direction ──

function DirectionFilter({ direction }: { direction: InvoiceFilters["direction"] }) {
  const { apply } = useFilterUrl(PAGE);
  const label = direction === "payable" ? "Payable" : direction === "receivable" ? "Receivable" : "All";
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button variant="outline" size="lg" className={cn(filterButtonClass, direction && activeFilterClass)} />
        }
      >
        <FilterButtonContent label="Direction" value={label} />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-[248px]">
        <DropdownMenuRadioGroup value={direction ?? ""} onValueChange={(value: string) => apply({ direction: value })}>
          <DropdownMenuRadioItem value="">All directions</DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="payable">
            <ArrowUpRightIcon className="text-muted-foreground" />
            Payable
          </DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="receivable">
            <ArrowDownLeftIcon className="text-positive" />
            Receivable
          </DropdownMenuRadioItem>
        </DropdownMenuRadioGroup>
        <DropdownMenuSeparator />
        <p className="px-2 py-1.5 text-xs text-muted-foreground">
          Payable is a bill the business pays; Receivable is an invoice it issues.
        </p>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

// ── Create buttons (wired in N23.3 and N23.4) ──

/** A disabled button with a tooltip saying why. The span takes focus and hover; a disabled button can't. */
function NotYet({ children }: { children: ReactNode }) {
  return (
    <Tooltip>
      <TooltipTrigger render={<span tabIndex={0} className="inline-flex rounded-md" />}>{children}</TooltipTrigger>
      <TooltipContent side="bottom">Coming in the next step</TooltipContent>
    </Tooltip>
  );
}

export function ImportButton() {
  return (
    <NotYet>
      <Button variant="outline" size="lg" disabled>
        <FileSpreadsheetIcon data-icon="inline-start" className="text-muted-foreground" />
        Import from Excel
      </Button>
    </NotYet>
  );
}

export function NewInvoiceButton() {
  return (
    <NotYet>
      <Button size="lg" disabled>
        <PlusIcon data-icon="inline-start" />
        New invoice
      </Button>
    </NotYet>
  );
}

/** Search, Issued, Counterparty, Direction, Reset; then Import and New invoice on the right. */
export function InvoiceFilterRow({ businessId, filters }: { businessId: string; filters: InvoiceFilters }) {
  const { href } = useFilterUrl(PAGE);
  const filtered = Boolean(filters.q || filters.from || filters.to || filters.direction || filters.counterparty_id);
  return (
    <div className="flex flex-wrap items-center gap-2 md:max-lg:-mx-1 md:max-lg:flex-nowrap md:max-lg:overflow-x-auto md:max-lg:px-1 md:max-lg:py-1">
      <TableSearch
        page={PAGE}
        q={filters.q}
        placeholder="Search number or counterparty"
        label="Search invoices by number or counterparty"
      />
      <DateFilter
        page={PAGE}
        label="Issued"
        from={filters.from}
        to={filters.to}
        presets={INVOICE_DATE_PRESETS}
        layout="two-pane"
        markActive
      />
      <CounterpartyFilter businessId={businessId} filters={filters} />
      <DirectionFilter direction={filters.direction} />
      {filtered && (
        <Button
          variant="link"
          className="px-2 underline"
          render={<Link to={href({ q: undefined, from: undefined, to: undefined, direction: undefined, counterparty_id: undefined })} />}
          nativeButton={false}
        >
          Reset
        </Button>
      )}
      <span className="flex-1" />
      <ImportButton />
      <NewInvoiceButton />
    </div>
  );
}

// ── Status tabs → status ──

export function InvoiceStatusTabs({ businessId, status }: { businessId: string; status: InvoiceFilters["status"] }) {
  // Counts cover the whole business, so they come from the summary, not from the loaded rows.
  const { data, isPending } = useQuery(reconciliationSummaryQuery(businessId));
  const count = (n: number | undefined) => (isPending ? ("loading" as const) : n);
  return (
    <StatusTabLinks
      page={PAGE}
      param="status"
      current={status}
      label="Payment status"
      tabs={[
        { label: "All", value: undefined, count: count(data?.invoices.total) },
        { label: "Unmatched", value: "unmatched", count: count(data?.invoices.unmatched) },
        { label: "Partial", value: "partial", count: count(data?.invoices.partial) },
        { label: "Matched", value: "matched", count: count(data?.invoices.matched) },
      ]}
    />
  );
}
