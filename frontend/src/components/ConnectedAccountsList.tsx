import type { ReactNode } from 'react'
import { useSuspenseQuery } from '@tanstack/react-query'
import { LandmarkIcon } from 'lucide-react'
import { cn } from '@/lib/utils'
import { formatMask, formatMoney } from '@/lib/format'
import { useBusinessCurrency } from '@/queries/businesses'
import { plaidItemsQuery } from '@/queries/plaid'

// The business's connected banks and their accounts, for onboarding step 2 and the review.
// Bordered rows (`card`) or a plain list (`plain`). Display only:
// refresh, remove and connection status stay on the Connections page.

type ConnectedAccountsListProps = {
  businessId: string
  variant: 'card' | 'plain'
  /** Shown when the business has no connections yet. */
  empty: ReactNode
}

export default function ConnectedAccountsList({ businessId, variant, empty }: ConnectedAccountsListProps) {
  const { data: items } = useSuspenseQuery(plaidItemsQuery(businessId))
  const businessCurrency = useBusinessCurrency(businessId)
  if (items.length === 0) return <>{empty}</>

  return (
    <div className="flex flex-col gap-4">
      {items.map((item) => {
        const bank = item.institution_name || 'Bank'
        return (
          <section key={item.id} className="flex flex-col gap-2" aria-label={bank}>
            <h4 className="text-xs/4 font-medium text-muted-foreground">{bank}</h4>
            {item.accounts.length === 0 ? (
              <p className="text-xs/4 text-muted-foreground">No accounts shared from this bank.</p>
            ) : (
              <ul className={cn('flex flex-col', variant === 'card' ? 'gap-2' : 'divide-y divide-border')}>
                {item.accounts.map((account) => (
                  <li
                    key={account.id}
                    className={cn(
                      'flex items-center justify-between gap-4',
                      variant === 'card' ? 'rounded-lg border border-border bg-card px-4 py-3' : 'py-2 first:pt-0 last:pb-0',
                    )}
                  >
                    <span className="flex min-w-0 items-center gap-3">
                      {variant === 'card' && (
                        <span className="flex size-8 shrink-0 items-center justify-center rounded-md bg-secondary text-secondary-foreground">
                          <LandmarkIcon className="size-4" aria-hidden="true" />
                        </span>
                      )}
                      <span className="flex min-w-0 flex-col">
                        <strong className="text-[13px] font-medium break-words text-foreground">{account.name}</strong>
                        <span className="text-xs/4 text-muted-foreground capitalize">
                          {[formatMask(account.mask), account.type].filter(Boolean).join(' · ')}
                        </span>
                      </span>
                    </span>
                    <span className="shrink-0 font-mono text-[13px] font-medium text-foreground tabular-nums">
                      {account.current_balance === null ? '—' : formatMoney(account.current_balance, account.currency, { businessCurrency })}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )
      })}
    </div>
  )
}
