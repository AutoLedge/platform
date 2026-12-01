import { Link, useParams } from 'react-router'
import { useSuspenseQuery } from '@tanstack/react-query'
import ConnectedAccountsList from '@/components/ConnectedAccountsList'
import { OnboardingAside, OnboardingPage } from '@/components/Onboarding'
import { businessQuery } from '@/queries/businesses'

// Figma: AutoLedge / Onboarding · Review & finish (62:242). `/b/:businessId/onboarding/review`.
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
          numbered="plain"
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
      <section className="onboarding-card onboarding-form">
        <h2>Everything in one place</h2>
        <p className="onboarding-card-intro">Review your details, then finish setting up AutoLedge.</p>
        <hr className="onboarding-divider" />

        <div className="review-section-heading">
          <h3>Business details</h3>
          <Link className="review-link" to={`/b/${businessId}/onboarding/business?next=review`}>Edit details</Link>
        </div>
        <dl className="review-details">
          <dt>Business name</dt>
          <dd>{business.name}</dd>
        </dl>
        <hr className="onboarding-divider" />

        <div className="review-section-heading">
          <h3>Connected accounts</h3>
          <Link className="review-link" to={`/b/${businessId}/connections`}>Manage</Link>
        </div>
        <ConnectedAccountsList
          businessId={businessId}
          variant="plain"
          empty={<p className="onboarding-hint">None yet: connect your bank later in Connections.</p>}
        />

        <hr className="onboarding-divider" />
        <div className="onboarding-actions">
          <Link className="onboarding-button is-secondary" to={`/b/${businessId}/onboarding/accounts`}>← Back</Link>
          <Link className="onboarding-button is-text" to={`/b/${businessId}`}>Save and exit</Link>
          <Link className="onboarding-button is-primary onboarding-actions-end" to={`/b/${businessId}`}>Finish setup →</Link>
        </div>
      </section>
    </OnboardingPage>
  )
}
