import { Link, useParams } from 'react-router'
import ConnectedAccountsList from '@/components/ConnectedAccountsList'
import { OnboardingAside, OnboardingPage } from '@/components/Onboarding'
import PlaidLinkButton from '@/components/PlaidLinkButton'

// Figma: AutoLedge / Onboarding · Connect accounts (62:130). `/b/:businessId/onboarding/accounts`.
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
      <section className="onboarding-card onboarding-form">
        <h2>Your connected accounts</h2>
        <p className="onboarding-card-intro">Keep your books and bank activity in sync.</p>
        <hr className="onboarding-divider" />
        <h3 className="onboarding-label">Bank accounts</h3>
        <ConnectedAccountsList
          businessId={businessId}
          variant="card"
          empty={
            <div className="onboarding-empty">
              <p>No accounts connected yet. You can connect your bank later in Connections.</p>
            </div>
          }
        />
        <div className="onboarding-connect">
          <PlaidLinkButton
            key={businessId}
            businessId={businessId}
            actionPath={`/b/${businessId}/onboarding/accounts`}
            label="+ Connect an account"
            className="onboarding-button is-link"
          />
        </div>
        <hr className="onboarding-divider" />
        <div className="onboarding-actions">
          <Link className="onboarding-button is-secondary" to={`/b/${businessId}/onboarding/business`}>← Back</Link>
          <Link className="onboarding-button is-text" to={`/b/${businessId}`}>Save and exit</Link>
          <Link className="onboarding-button is-primary onboarding-actions-end" to={`/b/${businessId}/onboarding/review`}>Continue →</Link>
        </div>
      </section>
    </OnboardingPage>
  )
}
