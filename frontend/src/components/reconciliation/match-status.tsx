// A reconciliation status as an icon and a word (SPEC-N23 §2 → Cells), shared by invoices and
// transactions. `detail` is the short text after Partial ("$X left", "$X matched").
import { CheckIcon, CircleMinusIcon, ClockIcon } from "lucide-react";
import { Badge } from "@/components/ui/badge";

export type MatchStatusValue = "unmatched" | "partial" | "matched" | "no_invoice_needed" | "pending";

export function MatchStatus({ status, detail }: { status: MatchStatusValue; detail?: string }) {
  switch (status) {
    case "unmatched":
      return (
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden="true" className="flex size-4 flex-none items-center justify-center">
            <span className="size-2 rounded-full border-[1.5px] border-destructive" />
          </span>
          <Badge variant="negative-tint" className="rounded-xs">
            Unmatched
          </Badge>
        </span>
      );
    case "partial":
      return (
        <span className="inline-flex min-w-0 items-center gap-1.5">
          <svg viewBox="0 0 24 24" className="size-4 flex-none text-foreground" aria-hidden="true">
            <circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" strokeWidth="1.5" />
            <path d="M12 4a8 8 0 0 1 0 16Z" fill="currentColor" />
          </svg>
          <Badge className="rounded-xs bg-surface-hover text-foreground">Partial</Badge>
          {detail && <span className="truncate text-xs text-muted-foreground">{detail}</span>}
        </span>
      );
    case "matched":
      return (
        <span className="inline-flex items-center gap-1.5">
          <CheckIcon className="size-4 text-positive" strokeWidth={2} aria-hidden="true" />
          <span className="text-xs font-medium">Matched</span>
        </span>
      );
    case "no_invoice_needed":
      return (
        <span className="inline-flex min-w-0 items-center gap-1.5 text-muted-foreground">
          <CircleMinusIcon className="size-4 flex-none" aria-hidden="true" />
          <span className="truncate text-xs">No invoice needed</span>
        </span>
      );
    case "pending":
      return (
        <span className="inline-flex items-center gap-1.5 text-muted-foreground">
          <ClockIcon className="size-4" aria-hidden="true" />
          <span className="text-xs">Pending</span>
        </span>
      );
  }
}
