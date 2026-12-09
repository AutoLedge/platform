import { Form, redirect, useActionData, useNavigation, useSearchParams, type ActionFunctionArgs } from 'react-router'
import AuthFrame from '@/components/AuthFrame'
import { AuthAlert } from '@/components/auth/auth-alert'
import { AuthCardHeader } from '@/components/auth/auth-card-header'
import { AuthField } from '@/components/auth/auth-field'
import { AuthFooter } from '@/components/auth/auth-footer'
import { AuthNotice } from '@/components/auth/auth-notice'
import { authInputClass } from '@/components/auth/auth-styles'
import { AuthSubmitButton } from '@/components/auth/auth-submit-button'
import { PasswordInput } from '@/components/auth/password-input'
import { Input } from '@/components/ui/input'
import { safeRedirect } from '@/lib/auth'
import { queryClient } from '@/lib/query-client'
import { supabase, SUPABASE_CONFIG_MESSAGE } from '@/lib/supabase'

export async function loginAction({ request }: ActionFunctionArgs) {
  const form = await request.formData()
  if (!supabase) return { error: SUPABASE_CONFIG_MESSAGE }

  const { error } = await supabase.auth.signInWithPassword({
    email: String(form.get('email')).trim(),
    password: String(form.get('password')),
  })
  if (error) return { error: error.message }

  queryClient.clear()
  throw redirect(safeRedirect(form.get('from')))
}

export default function Login() {
  const actionData = useActionData<typeof loginAction>()
  const navigation = useNavigation()
  const [searchParams] = useSearchParams()

  return (
    <AuthFrame>
      <AuthCardHeader title="Welcome back" subtitle="Sign in to your workspace" />
      <Form method="post" className="flex flex-col gap-6">
        <input type="hidden" name="from" value={searchParams.get('from') ?? '/'} />
        {actionData?.error && <AuthAlert>{actionData.error}</AuthAlert>}
        <div className="flex flex-col gap-4">
          <AuthField id="login-email" label="Work email">
            {(control) => (
              <Input {...control} name="email" type="email" autoComplete="email" placeholder="you@business.com" required className={authInputClass} />
            )}
          </AuthField>
          <AuthField id="login-password" label="Password">
            {(control) => (
              <PasswordInput {...control} name="password" autoComplete="current-password" placeholder="Enter your password" required />
            )}
          </AuthField>
        </div>
        <AuthSubmitButton label="Sign in" pendingLabel="Signing in…" pending={navigation.state === 'submitting'} disabled={!supabase} />
      </Form>
      {!supabase && <AuthNotice>{SUPABASE_CONFIG_MESSAGE}</AuthNotice>}
      <AuthFooter prompt="New to AutoLedge?" linkText="Create account" to="/signup" />
    </AuthFrame>
  )
}
