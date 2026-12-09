// A transaction's ⋯ menu (N24.2): Find match, No invoice needed, Unmatch. Writes go through the
// page's reconciliationRouteAction; a refusal shows the server's message in a toast.
import { useEffect, useRef, useState } from "react";
import { useFetcher } from "react-router";
import { CircleMinusIcon, EllipsisIcon, SearchIcon, UnlinkIcon, Undo2Icon } from "lucide-react";
import { FindMatchDialog } from "@/components/reconciliation/find-match-dialog";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { toast } from "@/components/ui/toast";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { Schemas } from "@/lib/api";
import type { ReconciliationActionResult, ReconciliationIntent } from "@/routes/reconciliation/reconciliation-actions";

type Transaction = Schemas["TransactionResponse"];

const PENDING_NOTE = "Pending transactions can't be matched until they post.";

const SUCCESS_TITLES: Partial<Record<ReconciliationIntent["intent"], string>> = {
  "mark-no-invoice": "Marked as no invoice needed",
  "unmark-no-invoice": "No longer marked as no invoice needed",
};

export function TransactionRowMenu({ transaction, businessId }: { transaction: Transaction; businessId: string }) {
  const fetcher = useFetcher<ReconciliationActionResult>();
  const busy = fetcher.state !== "idle";
  const result = !busy ? fetcher.data : undefined;
  const [finding, setFinding] = useState(false);
  const actionPath = `/b/${businessId}/transactions`;
  const name = transaction.merchant_name || transaction.description;
  const status = transaction.reconciliation_status;

  function submit(payload: ReconciliationIntent) {
    void fetcher.submit(payload, { method: "post", action: actionPath, encType: "application/json" });
  }

  // Each result is announced once (StrictMode and re-renders reuse the same object).
  const announced = useRef<ReconciliationActionResult | undefined>(undefined);
  useEffect(() => {
    if (!result || announced.current === result) return;
    announced.current = result;
    if (!result.ok) {
      toast.add({ type: "error", title: "That change was refused", description: result.error });
      return;
    }
    const request = result.request;
    const title =
      request.intent === "unmatch"
        ? `Unmatched from ${transaction.invoices.find((i) => i.match_id === request.match_id)?.invoice_number ?? "the invoice"}`
        : SUCCESS_TITLES[request.intent];
    if (title) toast.add({ type: "success", title });
  }, [result, transaction.invoices]);

  // Pending: nothing can be done yet. aria-disabled (not disabled) keeps the tooltip reachable.
  if (transaction.pending || status === null) {
    return (
      <Tooltip>
        <TooltipTrigger
          render={
            <Button
              variant="ghost"
              size="icon"
              aria-disabled="true"
              className="text-muted-foreground opacity-50"
              aria-label={`No actions for ${name}: ${PENDING_NOTE}`}
            />
          }
        >
          <EllipsisIcon />
        </TooltipTrigger>
        <TooltipContent side="left">{PENDING_NOTE}</TooltipContent>
      </Tooltip>
    );
  }

  const canFind = status === "unmatched" || status === "partial";

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger
          render={
            <Button
              variant="ghost"
              size="icon"
              className="text-muted-foreground"
              disabled={busy}
              aria-label={`Actions for ${name}`}
            />
          }
        >
          <EllipsisIcon />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-60">
          {canFind && (
            <DropdownMenuItem onClick={() => setFinding(true)}>
              <SearchIcon />
              Find match…
            </DropdownMenuItem>
          )}
          {status === "unmatched" && (
            <DropdownMenuItem onClick={() => submit({ intent: "mark-no-invoice", transaction_id: transaction.id })}>
              <CircleMinusIcon />
              Mark as no invoice needed
            </DropdownMenuItem>
          )}
          {status === "no_invoice_needed" && (
            <DropdownMenuItem onClick={() => submit({ intent: "unmark-no-invoice", transaction_id: transaction.id })}>
              <Undo2Icon />
              Unmark no invoice needed
            </DropdownMenuItem>
          )}
          {transaction.invoices.length > 0 && (canFind || status === "no_invoice_needed") && <DropdownMenuSeparator />}
          {transaction.invoices.map((invoice) => (
            <DropdownMenuItem key={invoice.match_id} onClick={() => submit({ intent: "unmatch", match_id: invoice.match_id })}>
              <UnlinkIcon />
              <span className="truncate">Unmatch from {invoice.invoice_number}</span>
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
      <FindMatchDialog
        subject={{ kind: "transaction", transaction }}
        open={finding}
        onOpenChange={setFinding}
        actionPath={actionPath}
      />
    </>
  );
}
