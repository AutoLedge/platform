// The Vendor / Customer field (SPEC-N23 §5): free text with suggestions from the business's
// counterparties. Built on Base UI Autocomplete: the shadcn registry has no free-text combobox.
import { Autocomplete } from "@base-ui/react/autocomplete";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { PlusIcon } from "lucide-react";
import type { Schemas } from "@/lib/api";
import { cn } from "@/lib/utils";
import { counterpartiesQuery } from "@/queries/invoices";
import type { FieldControlProps } from "./form-field";
import { useDebouncedValue } from "./invoice-hooks";
import { fieldControlClass } from "./form-styles";

const itemClass =
  "flex min-h-8 cursor-default items-center gap-2.5 rounded-sm px-2 py-1.5 text-[13px] outline-hidden select-none data-highlighted:bg-accent data-highlighted:text-accent-foreground";

/** The name with the typed part in bold (first match, ignoring case). */
function Highlighted({ name, text }: { name: string; text: string }) {
  const at = text ? name.toLowerCase().indexOf(text.toLowerCase()) : -1;
  if (at < 0) return <>{name}</>;
  return (
    <>
      {name.slice(0, at)}
      <strong className="font-semibold">{name.slice(at, at + text.length)}</strong>
      {name.slice(at + text.length)}
    </>
  );
}

/** "1 invoice", "3 invoices", "0 invoices". */
function invoiceCount(count: number) {
  return `${count} ${count === 1 ? "invoice" : "invoices"}`;
}

export function CounterpartyField({
  businessId,
  control,
  party,
  direction,
  value,
  onChange,
}: {
  businessId: string;
  control: FieldControlProps;
  party: "vendor" | "customer";
  /** The form's direction: each suggestion counts that direction's invoices. */
  direction: Schemas["InvoiceDirection"];
  value: string;
  onChange: (value: string) => void;
}) {
  const text = value.trim();
  const q = useDebouncedValue(text.slice(0, 100));
  const { data: counterparties = [], isError } = useQuery({
    ...counterpartiesQuery(businessId, q, direction),
    placeholderData: keepPreviousData,
  });
  // The server reuses a counterparty with the same normalised name, so an exact match needs no "Add".
  const exact = counterparties.some((c) => c.name.toLowerCase() === text.toLowerCase());
  const showAdd = text !== "" && !exact;
  const hasContent = counterparties.length > 0 || showAdd || isError;

  return (
    <Autocomplete.Root value={value} onValueChange={onChange} filter={null} mode="list">
      <Autocomplete.Input
        {...control}
        placeholder="Search or type a name"
        autoComplete="off"
        className={cn(
          "w-full min-w-0 rounded-md border border-input bg-card px-2.5 text-[13px] text-foreground outline-none placeholder:text-muted-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-solid focus-visible:outline-ring",
          fieldControlClass,
        )}
      />
      {/* The form posts the text as typed; the server finds or creates the counterparty. */}
      <input type="hidden" name="counterparty_name" value={value} />
      <Autocomplete.Portal hidden={!hasContent}>
        <Autocomplete.Positioner className="isolate z-50 outline-hidden" sideOffset={4} align="start">
          <Autocomplete.Popup className="w-(--anchor-width) max-w-(--available-width) rounded-lg border border-border bg-popover p-1 text-popover-foreground shadow-popover">
            <Autocomplete.List className="max-h-[min(var(--available-height),18rem)] overflow-y-auto overscroll-contain">
              {isError && <p className="px-2 py-1.5 text-xs text-muted-foreground">Couldn't load existing {party}s.</p>}
              {counterparties.length > 0 && (
                <Autocomplete.Group>
                  <Autocomplete.GroupLabel className="px-2 pt-1.5 pb-0.5 text-xs/4 font-medium tracking-[.04em] text-muted-foreground uppercase">
                    Existing {party}s
                  </Autocomplete.GroupLabel>
                  {counterparties.map((counterparty) => (
                    <Autocomplete.Item key={counterparty.id} value={counterparty.name} className={itemClass}>
                      <span className="min-w-0 flex-1 truncate" title={counterparty.name}>
                        <Highlighted name={counterparty.name} text={text} />
                      </span>
                      <span className="flex-none text-xs text-muted-foreground tabular-nums">
                        {invoiceCount(counterparty.invoice_count)}
                      </span>
                    </Autocomplete.Item>
                  ))}
                </Autocomplete.Group>
              )}
              {showAdd && (
                <>
                  {counterparties.length > 0 && <Autocomplete.Separator className="-mx-1 my-1 h-px bg-border" />}
                  <Autocomplete.Item value={text} className={itemClass}>
                    <PlusIcon className="size-4 flex-none text-muted-foreground" aria-hidden="true" />
                    <span className="truncate">
                      Add “{text}” as a new {party}
                    </span>
                  </Autocomplete.Item>
                </>
              )}
            </Autocomplete.List>
          </Autocomplete.Popup>
        </Autocomplete.Positioner>
      </Autocomplete.Portal>
    </Autocomplete.Root>
  );
}
