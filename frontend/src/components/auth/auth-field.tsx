import type { ReactNode } from 'react'
import { AuthFieldMessage } from '@/components/auth/auth-field-message'

/** What the control needs to point at its helper or error. */
export type AuthControlProps = {
  id: string
  'aria-invalid': true | undefined
  'aria-describedby': string | undefined
}

/** A labelled auth field: label, control, then the helper or the error in its place. */
export function AuthField({
  id,
  label,
  helper,
  error,
  children,
}: {
  id: string
  label: string
  helper?: string
  error?: string
  children: (control: AuthControlProps) => ReactNode
}) {
  const messageId = helper || error ? `${id}-message` : undefined
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={id} className="text-[13px]/[18px] font-medium text-foreground">
        {label}
      </label>
      {children({ id, 'aria-invalid': error ? true : undefined, 'aria-describedby': messageId })}
      {messageId && <AuthFieldMessage id={messageId} helper={helper} error={error} />}
    </div>
  )
}
