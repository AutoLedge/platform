import { Loader2Icon } from 'lucide-react'
import { Button } from '@/components/ui/button'

/** The full-width primary submit, with the spinner and pending label while submitting. */
export function AuthSubmitButton({
  label,
  pendingLabel,
  pending,
  disabled,
}: {
  label: string
  pendingLabel: string
  pending: boolean
  disabled?: boolean
}) {
  return (
    <Button type="submit" size="lg" className="w-full disabled:opacity-65" disabled={disabled || pending} aria-busy={pending || undefined}>
      {pending && <Loader2Icon className="motion-safe:animate-spin" aria-hidden="true" />}
      {pending ? pendingLabel : label}
    </Button>
  )
}
