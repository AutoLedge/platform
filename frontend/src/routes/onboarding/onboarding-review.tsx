import type { ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import { ArrowLeftIcon, ArrowRightIcon } from 'lucide-react'
import { useSuspenseQuery } from '@tanstack/react-query'
import ConnectedAccountsList from '@/components/ConnectedAccountsList'
import { OnboardingActions, OnboardingAside, OnboardingCard, OnboardingPage } from '@/components/Onboarding'
import { buttonVariants } from '@/components/ui/button'
import { currencyLabel } from '@/lib/currencies'
import { businessQuery } from '@/queries/businesses'

// `/b/:businessId/onboarding/review`.
// The business already exists (created at step 1), so Finish setup simply opens it.

export default function OnboardingReview() {
  const businessId = useParams().businessId!
  const { data: business } = useSuspenseQuery(businessQuery(businessId))

  return (
    <OnboardingPage
      step={3}
      title="Review & finish"
      subtitle="One last look before your workspace is ready."
      time="Almost there"
      aside={
        <OnboardingAside
          badge="Ready to launch"
          title="Your next chapter starts here"
          intro="Here’s what happens after setup."
          items={[
            { title: 'Your data starts syncing', text: 'We’ll import the last 90 days of activity.' },
            { title: 'See your business clearly', text: 'Explore cash flow, bills and invoices.' },
            { title: 'Make it your own', text: 'Invite your team from Settings.' },
          ]}
          note={{ title: 'Nothing is set in stone', text: 'Update your business details and manage connections anytime in Settings.' }}
          support="Questions before you get started?"
        />
      }
    >
      <OnboardingCard title="Everything in one place" intro="Review your details, then finish setting up AutoLedge.">
        <ReviewSection title="Business details" link={{ to: `/b/${businessId}/onboarding/business?next=review`, label: 'Edit details' }}>
          <dl className="grid gap-3 sm:grid-cols-2">
            <div>
              <dt className="text-xs/4 text-muted-foreground">Business name</dt>
              <dd className="text-[13px] font-medium break-words text-foreground">{business.name}</dd>
            </div>
            <div>
              <dt className="text-xs/4 text-muted-foreground">Currency</dt>
              <dd className="text-[13px] font-medium text-foreground">{currencyLabel(business.currency)}</dd>
            </div>
          </dl>
        </ReviewSection>
        <ReviewSection title="Connected accounts" link={{ to: `/b/${businessId}/connections`, label: 'Manage' }}>
          <ConnectedAccountsList
            businessId={businessId}
            variant="plain"
            empty={<p className="text-[13px] text-muted-foreground">None yet: connect your bank later in Connections.</p>}
          />
        </ReviewSection>
        <OnboardingActions>
          <Link className={buttonVariants({ variant: 'outline', size: 'lg' })} to={`/b/${businessId}/onboarding/accounts`}>
            <ArrowLeftIcon data-icon="inline-start" aria-hidden="true" /> Back
          </Link>
          <Link className={buttonVariants({ variant: 'ghost', size: 'lg' })} to={`/b/${businessId}`}>Save and exit</Link>
          <Link className={buttonVariants({ size: 'lg', className: 'min-w-36' })} to={`/b/${businessId}`}>
            Finish setup <ArrowRightIcon data-icon="inline-end" aria-hidden="true" />
          </Link>
        </OnboardingActions>
      </OnboardingCard>
    </OnboardingPage>
  )
}

function ReviewSection({ title, link, children }: { title: string; link: { to: string; label: string }; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3 rounded-lg border border-border p-4">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-[13px] font-semibold text-foreground">{title}</h3>
        <Link className={buttonVariants({ variant: 'link', size: 'sm', className: 'h-auto px-0' })} to={link.to}>
          {link.label}
        </Link>
      </div>
      {children}
    </section>
  )
}
