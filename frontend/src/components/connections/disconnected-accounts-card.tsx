import { Badge } from "@/components/ui/badge";
import type { Schemas } from "@/lib/api";
import { formatDate, formatMask } from "@/lib/format";

/** Accounts whose bank was removed or that Plaid stopped sharing. Their transactions are kept. */
export function DisconnectedAccountsCard({ accounts }: { accounts: Schemas["AccountResponse"][] }) {
  return (
    <section aria-labelledby="disconnected-heading" className="overflow-hidden rounded-lg border border-border bg-card">
      <header className="px-4 pt-4 pb-3">
        <h2 id="disconnected-heading" className="text-base/6 font-semibold text-foreground">
          Disconnected accounts
        </h2>
        <p className="text-[13px]/[18px] text-muted-foreground">Their transactions are kept.</p>
      </header>
      <ul>
        {accounts.map((account) => (
          <li
            key={account.id}
            className="flex min-h-14 flex-wrap items-center gap-x-3 gap-y-1 border-t border-border px-4 py-2 text-[13px]/[18px]"
          >
            <span className="min-w-0">
              <span className="block font-medium">{account.name}</span>
              {account.mask && (
                <span className="block font-mono text-xs/4 text-muted-foreground">{formatMask(account.mask)}</span>
              )}
            </span>
            <span className="ml-auto inline-flex items-center gap-2 text-muted-foreground">
              <Badge variant="secondary" className="bg-surface-hover text-muted-foreground">
                Disconnected
              </Badge>
              {account.inactive_since && <span>since {formatDate(new Date(account.inactive_since))}</span>}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
