import { Link, useParams } from 'react-router'
import ConnectedAccountsList from '@/components/ConnectedAccountsList'
import { ArrowLeftIcon, ArrowRightIcon, LandmarkIcon, PlusIcon } from 'lucide-react'
import { OnboardingActions, OnboardingAside, OnboardingCard, OnboardingPage } from '@/components/Onboarding'
import PlaidLinkButton from '@/components/PlaidLinkButton'
import { buttonVariants } from '@/components/ui/button'

// `/b/:businessId/onboarding/accounts`.
// Connecting is optional: Continue is always enabled. The route's action is the shared
// plaidRouteAction, so connecting here works exactly as on the Connections page.
// The design's "Accounting software" block and "Import transactions from" select are omitted.

export default function OnboardingAccounts() {
  const businessId = useParams().businessId!

  return (
    <OnboardingPage
      step={2}
      title="Connect your accounts"
      subtitle="Bring your bank and accounting data together in one place."
      time="About 3 minutes"
      aside={
        <OnboardingAside
          title="A connected workspace"
          intro="Less manual work. More clarity."
          items={[
            { title: 'Stay up to date', text: 'Bring your bank activity into one place.' },
            { title: 'Keep your books aligned', text: 'Match transactions with invoices and bills.' },
            { title: 'Start with recent activity', text: 'Import the last 90 days to get started.' },
          ]}
          note={{ title: 'You’re in control', text: 'Review permissions before connecting. Manage access anytime in Connections.' }}
          support="Need help connecting an account?"
        />
      }
    >
      <OnboardingCard title="Your connected accounts" intro="Keep your books and bank activity in sync.">
        <div className="flex flex-col gap-3">
          <h3 className="text-xs/4 font-medium tracking-[.04em] text-muted-foreground uppercase">Bank accounts</h3>
          <ConnectedAccountsList
            businessId={businessId}
            variant="card"
            empty={
              <div className="flex flex-col items-center gap-2 rounded-lg border border-dashed border-input px-4 py-8 text-center">
                <LandmarkIcon className="size-5 text-muted-foreground" aria-hidden="true" />
                <p className="text-[13px] text-muted-foreground">No accounts connected yet. You can connect your bank later in Connections.</p>
              </div>
            }
          />
          <PlaidLinkButton
            key={businessId}
            businessId={businessId}
            actionPath={`/b/${businessId}/onboarding/accounts`}
            label="Connect an account"
            icon={<PlusIcon aria-hidden="true" className="size-3.5" />}
            className={buttonVariants({ variant: 'outline-primary' })}
            wrapperClassName="items-start"
          />
        </div>
        <OnboardingActions>
          <Link className={buttonVariants({ variant: 'outline', size: 'lg' })} to={`/b/${businessId}/onboarding/business`}>
            <ArrowLeftIcon data-icon="inline-start" aria-hidden="true" /> Back
          </Link>
          <Link className={buttonVariants({ variant: 'ghost', size: 'lg' })} to={`/b/${businessId}`}>Save and exit</Link>
          <Link className={buttonVariants({ size: 'lg', className: 'min-w-36' })} to={`/b/${businessId}/onboarding/review`}>
            Continue <ArrowRightIcon data-icon="inline-end" aria-hidden="true" />
          </Link>
        </OnboardingActions>
      </OnboardingCard>
    </OnboardingPage>
  )
}
