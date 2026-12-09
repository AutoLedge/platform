import { Form, redirect, useActionData, useNavigation, useSearchParams, type ActionFunctionArgs } from 'react-router'
import AuthFrame from '@/components/AuthFrame'
import { AuthAlert } from '@/components/auth/auth-alert'
import { AuthCardHeader } from '@/components/auth/auth-card-header'
import { AuthField } from '@/components/auth/auth-field'
import { AuthFieldMessage } from '@/components/auth/auth-field-message'
import { AuthFooter } from '@/components/auth/auth-footer'
import { AuthNotice } from '@/components/auth/auth-notice'
import { authInputClass } from '@/components/auth/auth-styles'
import { AuthSubmitButton } from '@/components/auth/auth-submit-button'
import { PasswordInput } from '@/components/auth/password-input'
import { Input } from '@/components/ui/input'
import { safeRedirect } from '@/lib/auth'
import { queryClient } from '@/lib/query-client'
import { supabase, SUPABASE_CONFIG_MESSAGE } from '@/lib/supabase'
import { cn, focusRing } from '@/lib/utils'

const MIN_PASSWORD_LENGTH = 12

type FieldErrors = Partial<Record<'firstName' | 'lastName' | 'email' | 'password' | 'terms', string>>
type SignupResult = { error: string | null; checkEmail: boolean; fieldErrors?: FieldErrors }

export async function signupAction({ request }: ActionFunctionArgs): Promise<SignupResult> {
  const form = await request.formData()
  if (!supabase) return { error: SUPABASE_CONFIG_MESSAGE, checkEmail: false }

  const firstName = String(form.get('firstName') ?? '').trim()
  const lastName = String(form.get('lastName') ?? '').trim()
  const email = String(form.get('email') ?? '').trim()
  const password = String(form.get('password') ?? '')

  const fieldErrors: FieldErrors = {}
  if (!firstName) fieldErrors.firstName = 'Enter your first name.'
  if (!lastName) fieldErrors.lastName = 'Enter your last name.'
  if (!email) fieldErrors.email = 'Enter your work email.'
  if (password.length < MIN_PASSWORD_LENGTH) fieldErrors.password = `Password must be at least ${MIN_PASSWORD_LENGTH} characters.`
  if (form.get('terms') !== 'on') fieldErrors.terms = 'Accept the terms to continue.'
  if (Object.keys(fieldErrors).length > 0) return { error: null, checkEmail: false, fieldErrors }

  const { data, error } = await supabase.auth.signUp({
    email,
    password,
    options: {
      emailRedirectTo: `${window.location.origin}/`,
      data: {
        first_name: firstName,
        last_name: lastName,
        full_name: `${firstName} ${lastName}`,
      },
    },
  })
  if (error) return { error: error.message, checkEmail: false }

  if (data.session) {
    queryClient.clear()
    throw redirect(safeRedirect(form.get('from')))
  }

  return { error: null, checkEmail: true }
}

export default function Signup() {
  const actionData = useActionData<typeof signupAction>()
  const navigation = useNavigation()
  const [searchParams] = useSearchParams()
  const fieldErrors = actionData?.fieldErrors ?? {}

  if (actionData?.checkEmail) {
    return (
      <AuthFrame variant="signup">
        <AuthCardHeader title="Check your email" subtitle="We sent a confirmation link to finish creating your account." />
        <AuthFooter linkText="Return to sign in" to="/login" />
      </AuthFrame>
    )
  }

  return (
    <AuthFrame variant="signup">
      <AuthCardHeader title="Create your account" subtitle="You’ll set up or join a business next." />
      <Form method="post" noValidate className="flex flex-col gap-6">
        <input type="hidden" name="from" value={searchParams.get('from') ?? '/'} />
        {actionData?.error && <AuthAlert>{actionData.error}</AuthAlert>}
        <div className="flex flex-col gap-4">
          <div className="grid grid-cols-2 gap-3">
            <AuthField id="signup-first-name" label="First name" error={fieldErrors.firstName}>
              {(control) => <Input {...control} name="firstName" autoComplete="given-name" required className={authInputClass} />}
            </AuthField>
            <AuthField id="signup-last-name" label="Last name" error={fieldErrors.lastName}>
              {(control) => <Input {...control} name="lastName" autoComplete="family-name" required className={authInputClass} />}
            </AuthField>
          </div>
          <AuthField
            id="signup-email"
            label="Work email"
            helper="Use the address your business invitations are sent to."
            error={fieldErrors.email}
          >
            {(control) => (
              <Input {...control} name="email" type="email" autoComplete="email" placeholder="you@business.com" required className={authInputClass} />
            )}
          </AuthField>
          <AuthField
            id="signup-password"
            label="Password"
            helper={`Use at least ${MIN_PASSWORD_LENGTH} characters.`}
            error={fieldErrors.password}
          >
            {(control) => (
              <PasswordInput {...control} name="password" autoComplete="new-password" minLength={MIN_PASSWORD_LENGTH} required />
            )}
          </AuthField>
          <div className="flex flex-col gap-1.5">
            <label htmlFor="signup-terms" className="flex cursor-pointer items-start gap-2.5 text-[13px]/[18px] text-foreground">
              <input
                id="signup-terms"
                name="terms"
                type="checkbox"
                required
                aria-invalid={fieldErrors.terms ? true : undefined}
                aria-describedby={fieldErrors.terms ? 'signup-terms-message' : undefined}
                className={cn('mt-px size-4 flex-none cursor-pointer accent-primary', focusRing)}
              />
              <span>I agree to the Terms of Service and Privacy Policy.</span>
            </label>
            <AuthFieldMessage id="signup-terms-message" error={fieldErrors.terms} />
          </div>
        </div>
        <AuthSubmitButton
          label="Create account"
          pendingLabel="Creating account…"
          pending={navigation.state === 'submitting'}
          disabled={!supabase}
        />
      </Form>
      {!supabase && <AuthNotice>{SUPABASE_CONFIG_MESSAGE}</AuthNotice>}
      <AuthFooter prompt="Already have an account?" linkText="Sign in" to="/login" />
    </AuthFrame>
  )
}
