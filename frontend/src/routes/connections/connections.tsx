import { Suspense } from 'react'
import { useParams } from 'react-router'
import { useSuspenseQuery } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { businessQuery } from '@/queries/businesses'
import { accountsQuery, plaidItemsQuery } from '@/queries/plaid'
import PlaidLinkButton from '@/components/PlaidLinkButton'
import { buttonVariants } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { ConnectionCard } from '@/components/connections/connection-card'
import { ConnectionsEmpty } from '@/components/connections/connections-empty'
import { ConnectionsSkeleton } from '@/components/connections/connections-skeleton'
import { DisconnectedAccountsCard } from '@/components/connections/disconnected-accounts-card'

// ── Route component ──

// SPEC-CONNECTIONS: no visible title (the breadcrumb names the page). The toolbar renders at once;
// its action and the list suspend until the loader's prefetches resolve (see connections-loaders.ts).
export default function Connections() {
  const businessId = useParams().businessId!

  return (
    <main className="mx-auto flex w-full max-w-[1240px] flex-col gap-4 px-8 pt-6 pb-10 max-md:px-4">
      <h1 className="sr-only">Connections</h1>
      <div className="flex min-h-8 flex-wrap items-center justify-between gap-4">
        <p className="text-[13px]/[18px] text-muted-foreground">The bank accounts AutoLedge imports transactions from</p>
        <Suspense fallback={<Skeleton className="h-8 w-36" />}>
          <HeaderAction businessId={businessId} />
        </Suspense>
      </div>
      <Suspense fallback={<ConnectionsSkeleton />}>
        <ConnectionsList businessId={businessId} />
      </Suspense>
    </main>
  )
}

function ConnectButton({ businessId, align }: { businessId: string; align: 'end' | 'center' }) {
  return (
    <PlaidLinkButton
      key={businessId}
      businessId={businessId}
      actionPath={`/b/${businessId}/connections`}
      className={buttonVariants()}
      icon={<Plus aria-hidden className="size-3.5" />}
      wrapperClassName={align === 'end' ? 'items-end' : 'items-center'}
    />
  )
}

/** "Connect a bank" in the toolbar, only once a bank exists: the empty card carries it otherwise. */
function HeaderAction({ businessId }: { businessId: string }) {
  const { data: business } = useSuspenseQuery(businessQuery(businessId))
  const { data: items } = useSuspenseQuery(plaidItemsQuery(businessId))
  if (business.role !== 'owner') {
    return <p className="text-[13px]/[18px] text-muted-foreground">Only owners can connect or remove banks.</p>
  }
  return items.length > 0 ? <ConnectButton businessId={businessId} align="end" /> : null
}

function ConnectionsList({ businessId }: { businessId: string }) {
  const { data: business } = useSuspenseQuery(businessQuery(businessId))
  const { data: items } = useSuspenseQuery(plaidItemsQuery(businessId))
  const { data: accounts } = useSuspenseQuery(accountsQuery(businessId))

  const isOwner = business.role === 'owner'
  const disconnected = accounts.filter((account) => !account.connected)

  return (
    <>
      {items.length === 0 ? (
        <ConnectionsEmpty
          action={
            isOwner ? (
              <ConnectButton businessId={businessId} align="center" />
            ) : (
              <p className="text-[13px]/[18px] text-muted-foreground">Ask an owner to connect a bank.</p>
            )
          }
        />
      ) : (
        <ul className="flex flex-col gap-4">
          {items.map((item) => (
            <li key={item.id}>
              <ConnectionCard businessId={businessId} item={item} isOwner={isOwner} />
            </li>
          ))}
        </ul>
      )}

      {disconnected.length > 0 && <DisconnectedAccountsCard accounts={disconnected} />}
    </>
  )
}
