import { useEffect, useRef } from "react";
import { useFetcher, useNavigate } from "react-router";
import { Landmark, LoaderCircle, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { toast } from "@/components/ui/toast";
import { ConnectionAccountsTable } from "@/components/connections/connection-accounts-table";
import { ConnectionAlert } from "@/components/connections/connection-alert";
import { ConnectionStatusBadge } from "@/components/connections/connection-status-badge";
import { RemoveConnectionDialog } from "@/components/connections/remove-connection-dialog";
import type { Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { needsAttentionCountText, reconciliationPath } from "@/lib/reconciliation";
import type { PlaidActionResult, PlaidIntent } from "@/routes/connections/plaid-actions";

type PlaidItem = Schemas["PlaidItemResponse"];

const NEEDS_ATTENTION_COPY: Record<string, string> = {
  ITEM_LOGIN_REQUIRED: "The bank needs you to sign in again.",
  ITEM_LOCKED: "The bank has locked this account. Unlock it with your bank.",
  USER_SETUP_REQUIRED: "Finish setting up online banking with your bank.",
  INSUFFICIENT_CREDENTIALS: "The bank didn't grant access.",
  ACCESS_NOT_GRANTED: "The bank didn't grant access.",
  NO_ACCOUNTS: "The bank reports no eligible accounts.",
};

function needsAttentionSentence(reason: string | null) {
  return (reason && NEEDS_ATTENTION_COPY[reason]) || "This connection needs attention.";
}

// SPEC-CONNECTIONS → Connection card: one bank, its status, Refresh / Remove and its accounts.
export function ConnectionCard({ businessId, item, isOwner }: { businessId: string; item: PlaidItem; isOwner: boolean }) {
  const navigate = useNavigate();
  const refresh = useFetcher<PlaidActionResult>();
  const syncing = refresh.state !== "idle";
  const result = !syncing ? refresh.data : undefined;
  const name = item.institution_name || "Bank";
  const headingId = `connection-${item.id}`;

  // A finished refresh is announced as a toast (errors stay inline below). The ref keeps one
  // result from being announced twice (StrictMode, re-renders).
  const announced = useRef<PlaidActionResult | undefined>(undefined);
  useEffect(() => {
    if (!result?.ok || result.intent !== "refresh" || announced.current === result) return;
    announced.current = result;
    const upToDate = result.added === 0 && result.modified === 0 && result.removed === 0;
    const title = upToDate
      ? `${name} is up to date`
      : `${name} synced: ${result.added} new, ${result.modified} updated, ${result.removed} removed`;
    const flagged = result.needsAttention?.new ?? 0;
    if (flagged === 0) {
      toast.add({ type: "success", title });
      return;
    }
    // The sync made some confirmed matches untrue: point to where they can be unmatched.
    const id = toast.add({
      type: "warning",
      title,
      description: needsAttentionCountText(flagged),
      actionProps: {
        children: "Review",
        onClick: () => {
          toast.close(id);
          navigate(reconciliationPath(businessId, "discrepancies"));
        },
      },
    });
  }, [result, name, businessId, navigate]);

  function startRefresh() {
    const payload: PlaidIntent = { intent: "refresh", item_id: item.id };
    refresh.submit(payload, { method: "post", encType: "application/json" });
  }

  return (
    <article aria-labelledby={headingId} className="overflow-hidden rounded-lg border border-border bg-card">
      <header className="flex flex-wrap items-center gap-3 px-4 pt-4 pb-3">
        <span aria-hidden className="flex size-8 shrink-0 items-center justify-center rounded-sm bg-secondary">
          <Landmark className="size-4 text-primary" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h2 id={headingId} className="text-base/6 font-semibold text-foreground">
              {name}
            </h2>
            <ConnectionStatusBadge status={item.status} syncing={syncing} />
          </div>
          <p className="text-[13px]/[18px] text-muted-foreground">
            {syncing
              ? "Syncing now…"
              : `Last synced: ${item.last_synced_at ? formatDateTime(item.last_synced_at) : "Not synced yet"}`}
          </p>
          {!item.history_complete && (
            <p className="text-[13px]/[18px] text-muted-foreground">
              Plaid may still be importing older transactions. Refresh in a little while.
            </p>
          )}
        </div>
        <div className="ml-auto flex gap-2">
          <Button variant="outline" size="sm" disabled={syncing} aria-busy={syncing || undefined} onClick={startRefresh}>
            {syncing ? <LoaderCircle aria-hidden className="motion-safe:animate-spin" /> : <RefreshCw aria-hidden />}
            {syncing ? "Refreshing…" : "Refresh"}
          </Button>
          {isOwner && <RemoveConnectionDialog itemId={item.id} bankName={name} />}
        </div>
      </header>

      {item.status === "needs_attention" && !syncing && (
        <ConnectionAlert>
          {needsAttentionSentence(item.needs_update_reason)} Reconnecting isn't available yet. Refresh to check again.
        </ConnectionAlert>
      )}
      {result && !result.ok && <ConnectionAlert live>{result.error}</ConnectionAlert>}

      <ConnectionAccountsTable businessId={businessId} accounts={item.accounts} caption={`${name} accounts`} />
    </article>
  );
}
