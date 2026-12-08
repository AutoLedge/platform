import type { ReactNode } from 'react'
import { useSuspenseQuery } from '@tanstack/react-query'
import { formatMask, formatMoney } from '@/lib/format'
import { useBusinessCurrency } from '@/queries/businesses'
import { plaidItemsQuery } from '@/queries/plaid'

// The business's connected banks and their accounts, for onboarding step 2 and the review.
// Figma: 62:130 (bordered rows, `card`) and 62:242 (plain rows, `plain`). Display only:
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
    <div className={`connected-accounts is-${variant}`}>
      {items.map((item) => {
        const bank = item.institution_name || 'Bank'
        return (
          <section key={item.id} className="connected-bank" aria-label={bank}>
            <h4 className="connected-bank-name">{bank}</h4>
            {item.accounts.length === 0 ? (
              <p className="connected-bank-empty">No accounts shared from this bank.</p>
            ) : (
              <ul className="connected-account-list">
                {item.accounts.map((account) => (
                  <li key={account.id} className="connected-account">
                    <span className="connected-account-text">
                      <strong>{account.name}</strong>
                      <span>{[formatMask(account.mask), account.type].filter(Boolean).join(' · ')}</span>
                    </span>
                    <span className="connected-account-balance">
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
