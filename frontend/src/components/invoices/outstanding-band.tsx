import { Fragment } from "react";
import { useParams } from "react-router";
import type { Schemas } from "@/lib/api";
import { formatInvoiceMoney } from "@/lib/format";
import { useBusinessCurrency } from "@/queries/businesses";

// A comparison only: amounts are shown as the API sends them, never added up here.
const isZero = (amount: string) => Number(amount) === 0;

/**
 * SPEC-N23 §2 → Outstanding band: what is still owed, per currency, from the reconciliation summary.
 * A side with nothing outstanding is hidden; so is the band when no currency has anything.
 */
export function OutstandingBand({ amounts }: { amounts: Schemas["CurrencyAmounts"][] }) {
  const businessCurrency = useBusinessCurrency(useParams().businessId!);
  const rows = amounts
    .map((row) => ({
      currency: row.currency,
      sides: [
        { label: "Payable", amount: row.payables_outstanding },
        { label: "Receivable", amount: row.receivables_outstanding },
      ].filter((side) => !isZero(side.amount)),
    }))
    .filter((row) => row.sides.length > 0);
  if (rows.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-border bg-background px-4 py-2.5 text-[13px]">
      <span className="text-xs/4 font-medium tracking-[.04em] text-muted-foreground uppercase">Outstanding</span>
      {rows.map((row) => (
        <span key={row.currency} className="inline-flex items-center gap-2">
          <span className="font-mono text-xs text-muted-foreground">{row.currency}</span>
          {row.sides.map((side, i) => (
            <Fragment key={side.label}>
              {i > 0 && (
                <span aria-hidden="true" className="text-input">
                  ·
                </span>
              )}
              <span className="text-muted-foreground">{side.label}</span>
              <strong className="font-semibold tabular-nums">{formatInvoiceMoney(side.amount, row.currency, businessCurrency)}</strong>
            </Fragment>
          ))}
        </span>
      ))}
    </div>
  );
}
