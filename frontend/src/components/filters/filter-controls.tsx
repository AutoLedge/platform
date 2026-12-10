// Filter-row pieces shared by the list pages (Transactions, Invoices). Each writes to the URL
// through useFilterUrl, so back/forward, reloads and shared links restore the same list.
import { useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router";
import { CheckIcon, ChevronDownIcon, SearchIcon } from "lucide-react";
import type { DateRange as DayPickerRange } from "react-day-picker";
import { Button } from "@/components/ui/button";
import { Calendar } from "@/components/ui/calendar";
import { Input } from "@/components/ui/input";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/ui/input-group";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { formatRange, isISODate, matchPreset, toISODate, type DatePreset } from "@/lib/date-ranges";
import { parseLocalDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useFilterUrl } from "./filter-url";
import { activeFilterClass, filterButtonClass } from "./filter-styles";

/** SPEC → Filter button: label in muted-foreground, value in foreground, chevron 14. */
export function FilterButtonContent({ label, value }: { label: string; value: ReactNode }) {
  return (
    <>
      <span className="text-muted-foreground">{label}</span>
      <span className="max-w-[220px] truncate">{value}</span>
      <ChevronDownIcon data-icon="inline-end" className="size-3.5 text-muted-foreground" />
    </>
  );
}

// ── Table search → q ──

export function TableSearch({
  page,
  q,
  placeholder,
  label,
}: {
  page: string;
  q: string | undefined;
  placeholder: string;
  label: string;
}) {
  const { apply } = useFilterUrl(page);
  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = new FormData(event.currentTarget).get("q");
    apply({ q: typeof value === "string" ? value : undefined });
  }
  return (
    // Keyed by q so Back/Forward refill the field.
    <form key={q ?? ""} role="search" onSubmit={handleSubmit} className="shrink-0 max-md:w-full">
      <InputGroup className="w-[280px] max-md:w-full md:max-lg:h-11">
        <InputGroupAddon>
          <SearchIcon />
        </InputGroupAddon>
        <InputGroupInput
          type="search"
          name="q"
          maxLength={100}
          placeholder={placeholder}
          aria-label={label}
          defaultValue={q ?? ""}
        />
      </InputGroup>
    </form>
  );
}

// ── Date → from / to ──

type DateFilterProps = {
  page: string;
  label: string;
  from: string | undefined;
  to: string | undefined;
  presets: DatePreset[];
  /**
   * "list": presets, then "Custom range…" swaps to a two-month calendar (Transactions).
   * "two-pane": presets on the left, typed FROM/TO and a calendar on the right (SPEC-N23 §3).
   */
  layout?: "list" | "two-pane";
  /** Tint the button while a range is set (SPEC-N23 §2). */
  markActive?: boolean;
};

export function DateFilter({ page, label, from, to, presets, layout = "list", markActive = false }: DateFilterProps) {
  const { apply } = useFilterUrl(page);
  const [open, setOpen] = useState(false);
  // Bumped on each opening: the content remounts and starts from the URL's range.
  const [opening, setOpening] = useState(0);
  const anyTime = !from && !to;

  function choose(next: { from?: string; to?: string }) {
    apply({ from: next.from, to: next.to });
    setOpen(false);
  }

  function openChange(next: boolean) {
    setOpen(next);
    if (next) setOpening((n) => n + 1);
  }

  return (
    <Popover open={open} onOpenChange={openChange}>
      <PopoverTrigger
        render={
          <Button
            variant="outline"
            size="lg"
            className={cn(filterButtonClass, markActive && !anyTime && activeFilterClass)}
          />
        }
      >
        <FilterButtonContent label={label} value={formatRange(from, to)} />
      </PopoverTrigger>
      {layout === "two-pane" ? (
        <TwoPaneRange key={opening} label={label} from={from} to={to} presets={presets} onChoose={choose} />
      ) : (
        <ListRange key={opening} from={from} to={to} presets={presets} onChoose={choose} />
      )}
    </Popover>
  );
}

type RangeProps = {
  from: string | undefined;
  to: string | undefined;
  presets: DatePreset[];
  onChoose: (next: { from?: string; to?: string }) => void;
};

function ListRange({ from, to, presets, onChoose }: RangeProps) {
  const [custom, setCustom] = useState(false);
  const [range, setRange] = useState<DayPickerRange | undefined>(
    from || to ? { from: from ? parseLocalDate(from) : undefined, to: to ? parseLocalDate(to) : undefined } : undefined,
  );
  const today = new Date();
  const active = matchPreset(from, to, today, presets);
  const anyTime = !from && !to;

  return (
    <PopoverContent align="start" className={cn(custom ? "w-auto" : "w-[240px]")}>
      {custom ? (
        <div className="flex flex-col">
          <Calendar
            mode="range"
            numberOfMonths={2}
            defaultMonth={range?.from ?? new Date(today.getFullYear(), today.getMonth() - 1, 1)}
            selected={range}
            onSelect={setRange}
          />
          <div className="flex justify-end gap-2 border-t border-border p-2">
            <Button variant="ghost" size="sm" onClick={() => setCustom(false)}>
              Back
            </Button>
            <Button
              size="sm"
              disabled={!range?.from}
              onClick={() =>
                range?.from && onChoose({ from: toISODate(range.from), to: toISODate(range.to ?? range.from) })
              }
            >
              Apply
            </Button>
          </div>
        </div>
      ) : (
        <>
          <PresetButton label="Any time" selected={anyTime} onClick={() => onChoose({})} />
          {presets.map((preset) => {
            const r = preset.range(today);
            const selected = active?.id === preset.id;
            return (
              <PresetButton
                key={preset.id}
                label={preset.label}
                detail={selected ? formatRange(r.from, r.to) : undefined}
                selected={selected}
                onClick={() => onChoose(r)}
              />
            );
          })}
          <Separator className="my-1" />
          <PresetButton
            label="Custom range…"
            detail={!anyTime && !active ? formatRange(from, to) : undefined}
            selected={!anyTime && !active}
            onClick={() => setCustom(true)}
          />
        </>
      )}
    </PopoverContent>
  );
}

// The API's own wording for a start after the end (422), shown before asking it.
const RANGE_ORDER_MESSAGE = "'from' must be on or before 'to'";

function TwoPaneRange({ label, from, to, presets, onChoose }: RangeProps & { label: string }) {
  const today = new Date();
  const active = matchPreset(from, to, today, presets);
  const [fromText, setFromText] = useState(from ?? "");
  const [toText, setToText] = useState(to ?? "");
  const [error, setError] = useState<string | null>(null);

  const fromValid = isISODate(fromText);
  const toValid = isISODate(toText);
  const selected: DayPickerRange | undefined = fromValid
    ? { from: parseLocalDate(fromText), to: toValid ? parseLocalDate(toText) : undefined }
    : undefined;

  function selectRange(range: DayPickerRange | undefined) {
    setFromText(range?.from ? toISODate(range.from) : "");
    setToText(range?.to ? toISODate(range.to) : "");
    setError(null);
  }

  function applyTyped() {
    const nextFrom = fromText.trim();
    const nextTo = toText.trim();
    if ((nextFrom && !isISODate(nextFrom)) || (nextTo && !isISODate(nextTo))) {
      setError("Enter dates as YYYY-MM-DD.");
      return;
    }
    if (nextFrom && nextTo && nextFrom > nextTo) {
      // Nothing is applied, so the list keeps its last good results.
      setError(RANGE_ORDER_MESSAGE);
      return;
    }
    onChoose({ from: nextFrom || undefined, to: nextTo || undefined });
  }

  const errorId = "date-range-error";

  return (
    <PopoverContent
      align="start"
      aria-label={`${label} date range`}
      className="w-[560px] max-w-[calc(100vw-2rem)] flex-row gap-0 overflow-hidden p-0"
    >
      <div className="flex w-[168px] flex-none flex-col gap-0.5 border-r border-border px-1 py-2">
        {presets.map((preset) => {
          const r = preset.range(today);
          return (
            <Button
              key={preset.id}
              variant="ghost"
              aria-pressed={active?.id === preset.id}
              className={cn(
                "justify-start px-2 font-normal",
                active?.id === preset.id && "bg-secondary font-medium hover:bg-secondary",
              )}
              onClick={() => onChoose(r)}
            >
              {preset.label}
            </Button>
          );
        })}
        <Button
          variant="ghost"
          aria-pressed={!active}
          className={cn("justify-start px-2 font-normal", !active && "bg-secondary font-medium hover:bg-secondary")}
          onClick={() => document.getElementById("date-range-from")?.focus()}
        >
          Custom range
        </Button>
      </div>
      <form
        className="flex min-w-0 flex-1 flex-col gap-2.5 p-3"
        onSubmit={(event) => {
          event.preventDefault();
          applyTyped();
        }}
      >
        <div className="flex gap-2">
          <DateField id="date-range-from" label="From" value={fromText} errorId={error ? errorId : undefined} onChange={(v) => { setFromText(v); setError(null); }} />
          <DateField id="date-range-to" label="To" value={toText} errorId={error ? errorId : undefined} onChange={(v) => { setToText(v); setError(null); }} />
        </div>
        {error && (
          <p id={errorId} role="alert" className="text-xs text-destructive">
            {error}
          </p>
        )}
        <Calendar
          mode="range"
          className="p-0 [--cell-size:--spacing(9)]"
          defaultMonth={selected?.to ?? selected?.from ?? today}
          selected={selected}
          onSelect={selectRange}
        />
        <div className="flex items-center justify-between border-t border-border pt-2.5">
          <Button type="button" variant="ghost" size="sm" onClick={() => onChoose({})}>
            Clear
          </Button>
          <Button type="submit" size="sm">
            Apply
          </Button>
        </div>
      </form>
    </PopoverContent>
  );
}

function DateField({
  id,
  label,
  value,
  errorId,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  errorId: string | undefined;
  onChange: (value: string) => void;
}) {
  return (
    <label htmlFor={id} className="flex flex-1 flex-col gap-1">
      <span className="text-xs/4 font-medium text-muted-foreground uppercase">{label}</span>
      <Input
        id={id}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder="YYYY-MM-DD"
        inputMode="numeric"
        maxLength={10}
        autoComplete="off"
        aria-invalid={errorId ? true : undefined}
        aria-describedby={errorId}
        className="font-mono"
      />
    </label>
  );
}

export function PresetButton({
  label,
  detail,
  selected,
  onClick,
}: {
  label: string;
  detail?: string;
  selected: boolean;
  onClick: () => void;
}) {
  return (
    <Button
      variant="ghost"
      className="h-auto min-h-8 justify-between gap-2 px-2 py-1.5 font-normal"
      aria-pressed={selected}
      onClick={onClick}
    >
      <span className="flex items-center gap-2.5">
        <CheckIcon className={cn("text-primary", !selected && "invisible")} />
        {label}
      </span>
      {detail && <span className="truncate text-xs text-muted-foreground">{detail}</span>}
    </Button>
  );
}

// ── Status tabs ──

export type StatusTab = {
  label: string;
  /** The URL value; undefined is the "All" tab (parameter omitted). */
  value: string | undefined;
  /** A number, "loading" for a skeleton bar, or undefined for no count. */
  count?: number | "loading";
};

/** Links, not tabs: each keeps the other filters and works with back/forward and shared links. */
export function StatusTabLinks({
  page,
  param,
  current,
  tabs,
  label,
}: {
  page: string;
  param: string;
  current: string | undefined;
  tabs: StatusTab[];
  label: string;
}) {
  const { href } = useFilterUrl(page);
  return (
    <nav aria-label={label} className="flex items-center gap-1 max-md:w-full max-md:overflow-x-auto max-md:[scrollbar-width:none]">
      {tabs.map((tab) => {
        const selected = tab.value === current;
        return (
          <Button
            key={tab.label}
            variant="ghost"
            className={cn(
              "gap-1.5 px-3 text-muted-foreground",
              selected && "bg-primary text-primary-foreground hover:bg-primary hover:text-primary-foreground",
            )}
            render={<Link to={href({ [param]: tab.value })} aria-current={selected ? "page" : undefined} />}
            nativeButton={false}
          >
            {tab.label}
            {tab.count === "loading" ? (
              <Skeleton className="h-3 w-4" aria-hidden="true" />
            ) : (
              tab.count !== undefined && <span className="font-mono text-xs">{tab.count}</span>
            )}
          </Button>
        );
      })}
    </nav>
  );
}
