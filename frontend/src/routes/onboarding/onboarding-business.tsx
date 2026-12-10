import { useState, type FormEvent } from 'react'
import { Form, useActionData, useNavigate, useNavigation, useParams, useSubmit } from 'react-router'
import { useSuspenseQuery } from '@tanstack/react-query'
import { ArrowRightIcon } from 'lucide-react'
import { FormField } from '@/components/invoices/form-field'
import { fieldControlClass, selectClass } from '@/components/invoices/form-styles'
import { OnboardingActions, OnboardingAside, OnboardingCard, OnboardingPage } from '@/components/Onboarding'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { DEFAULT_BUSINESS_CURRENCY, currencyLabel, currencyOptions } from '@/lib/currencies'
import { businessQuery } from '@/queries/businesses'
import {
  MAX_BUSINESS_NAME,
  type createBusinessAction,
  type updateBusinessAction,
} from '@/routes/onboarding/onboarding-loaders'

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
      <OnboardingCard title="What’s your business called?" intro="Start with a name for your business workspace.">
        {/* replace (create mode): after the business exists, Back must not return to a form that creates another. */}
        <Form method="post" replace={isCreate} className="flex flex-col gap-5" onSubmit={onContinue} noValidate>
          <FormField id="business-name" label="Business name" error={shownError} helper="This is the name your team sees across AutoLedge.">
            {(control) => (
              <Input
                {...control}
                name="name"
                className={fieldControlClass}
                placeholder="Enter your business name"
                autoComplete="organization"
                required
                maxLength={MAX_BUSINESS_NAME}
                value={name}
                onChange={(event) => { setName(event.target.value); setError(null); setDismissed(actionData) }}
              />
            )}
          </FormField>
          <FormField id="business-currency" label="Currency" helper="Amounts are shown in this currency. Changing it later doesn’t convert anything.">
            {(control) => (
              <select
                {...control}
                name="currency"
                className={cn(selectClass, 'sm:max-w-[280px]')}
                value={currency}
                onChange={(event) => setCurrency(event.target.value)}
              >
                {currencyOptions(initialCurrency).map((code) => (
                  <option key={code} value={code}>{currencyLabel(code)}</option>
                ))}
              </select>
            )}
          </FormField>
          <OnboardingActions>
            <Button variant="ghost" size="lg" type="button" onClick={onSaveAndExit} disabled={isSubmitting}>Save and exit</Button>
            <Button size="lg" className="min-w-36" type="submit" disabled={isSubmitting}>
              {isSubmitting ? (isCreate ? 'Setting up…' : 'Saving…') : <>Continue <ArrowRightIcon data-icon="inline-end" aria-hidden="true" /></>}
            </Button>
          </OnboardingActions>
        </Form>
      </OnboardingCard>
    </OnboardingPage>
  )
}
