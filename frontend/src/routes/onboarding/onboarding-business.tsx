import { useState, type FormEvent } from 'react'
import { Form, useActionData, useNavigate, useNavigation, useParams, useSubmit } from 'react-router'
import { useSuspenseQuery } from '@tanstack/react-query'
import { OnboardingAside, OnboardingPage } from '@/components/Onboarding'
import { DEFAULT_BUSINESS_CURRENCY, currencyLabel, currencyOptions } from '@/lib/currencies'
import { businessQuery } from '@/queries/businesses'
import {
  MAX_BUSINESS_NAME,
  type createBusinessAction,
  type updateBusinessAction,
} from '@/routes/onboarding/onboarding-loaders'

// Figma: AutoLedge / Business onboarding (62:16).
// Two modes, decided by the route: `/onboarding/business` creates the business (POST);
// `/b/:businessId/onboarding/business` updates an existing one's name and currency (PATCH, only
// what changed). The currency is display and defaults only: changing it converts nothing.

export default function OnboardingBusiness() {
  const { businessId } = useParams()
  return businessId ? (
    <EditBusiness businessId={businessId} />
  ) : (
    <BusinessForm initialName="" initialCurrency={DEFAULT_BUSINESS_CURRENCY} />
  )
}

function EditBusiness({ businessId }: { businessId: string }) {
  const { data: business } = useSuspenseQuery(businessQuery(businessId))
  return (
    <BusinessForm
      key={businessId}
      businessId={businessId}
      initialName={business.name}
      initialCurrency={business.currency}
    />
  )
}

function BusinessForm({
  businessId,
  initialName,
  initialCurrency,
}: {
  businessId?: string
  initialName: string
  initialCurrency: string
}) {
  const navigate = useNavigate()
  const submit = useSubmit()
  const navigation = useNavigation()
  const actionData = useActionData<typeof createBusinessAction | typeof updateBusinessAction>()
  const [name, setName] = useState(initialName)
  const [currency, setCurrency] = useState(initialCurrency)
  const [error, setError] = useState<string | null>(null)
  // The action's error stays until the name is edited.
  const [dismissed, setDismissed] = useState<typeof actionData>(undefined)

  const isCreate = !businessId
  const isSubmitting = navigation.state !== 'idle' && navigation.formMethod?.toLowerCase() === 'post'
  const shownError = error ?? (actionData && actionData !== dismissed ? actionData.error : null)

  const validate = (): string | null => {
    const trimmed = name.trim()
    if (!trimmed) {
      setError('Enter a business name')
      return null
    }
    if (trimmed.length > MAX_BUSINESS_NAME) {
      setError(`Use ${MAX_BUSINESS_NAME} characters or fewer`)
      return null
    }
    return trimmed
  }

  // Continue: Form submits to this route's action unless validation fails.
  const onContinue = (event: FormEvent<HTMLFormElement>) => {
    if (!validate()) event.preventDefault()
  }

  // Save and exit: a plain button (so Enter in the field still means Continue). With no name
  // there is nothing to save: leave without a request.
  const onSaveAndExit = () => {
    if (!name.trim()) {
      navigate(isCreate ? '/' : `/b/${businessId}`)
      return
    }
    const trimmed = validate()
    if (trimmed) submit({ name: trimmed, currency, intent: 'exit' }, { method: 'post', replace: isCreate })
  }

  return (
    <OnboardingPage
      step={1}
      title="Let’s set up your business"
      subtitle="Start with your business name. Connect your accounts next."
      time="About 5 minutes"
      aside={
        <OnboardingAside
          title="Your business, connected"
          intro="Bring your finances into one place."
          items={[
            { title: 'Add your business name', text: 'Make AutoLedge work for you.' },
            { title: 'Connect your accounts', text: 'Sync your bank and accounting tools.' },
            { title: 'Get a clear financial picture', text: 'Track cash flow and reconcile faster.' },
          ]}
          note={{ title: 'Your data stays yours', text: 'Your financial information is private and only accessible to your team.' }}
          support="Need a hand getting started?"
        />
      }
    >
      {/* replace (create mode): after the business exists, Back must not return to a form that creates another. */}
      <Form method="post" replace={isCreate} className="onboarding-card onboarding-form" onSubmit={onContinue} noValidate>
        <h2>What’s your business called?</h2>
        <p className="onboarding-card-intro">Start with a name for your business workspace.</p>
        <hr className="onboarding-divider" />
        <div className="onboarding-field">
          <label className="onboarding-label" htmlFor="business-name">Business name</label>
          <input
            id="business-name"
            name="name"
            className="onboarding-input"
            placeholder="Enter your business name"
            autoComplete="organization"
            required
            maxLength={MAX_BUSINESS_NAME}
            value={name}
            onChange={(event) => { setName(event.target.value); setError(null); setDismissed(actionData) }}
            aria-invalid={shownError ? true : undefined}
            aria-describedby={shownError ? 'business-name-error business-name-hint' : 'business-name-hint'}
          />
          {shownError && <p className="onboarding-error" id="business-name-error" role="alert">{shownError}</p>}
        </div>
        <p className="onboarding-hint" id="business-name-hint">You can change your business name later in Settings.</p>
        <div className="onboarding-field">
          <label className="onboarding-label" htmlFor="business-currency">Currency</label>
          <select
            id="business-currency"
            name="currency"
            className="onboarding-input"
            value={currency}
            onChange={(event) => setCurrency(event.target.value)}
            aria-describedby="business-currency-hint"
          >
            {currencyOptions(initialCurrency).map((code) => (
              <option key={code} value={code}>{currencyLabel(code)}</option>
            ))}
          </select>
        </div>
        <p className="onboarding-hint" id="business-currency-hint">
          Amounts are shown in this currency. Changing it later doesn’t convert anything.
        </p>
        <hr className="onboarding-divider" />
        <div className="onboarding-actions">
          <button className="onboarding-button is-text" type="button" onClick={onSaveAndExit} disabled={isSubmitting}>Save and exit</button>
          <button className="onboarding-button is-primary onboarding-actions-end" type="submit" disabled={isSubmitting}>
            {isSubmitting ? (isCreate ? 'Setting up…' : 'Saving…') : 'Continue →'}
          </button>
        </div>
      </Form>
    </OnboardingPage>
  )
}
