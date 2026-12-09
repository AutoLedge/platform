import { CircleAlertIcon } from 'lucide-react'

/** Helper text under a control, or the error in its place (never both). */
export function AuthFieldMessage({ id, helper, error }: { id: string; helper?: string; error?: string }) {
  if (error) {
    return (
      <p id={id} className="flex items-start gap-1.5 text-xs/4 text-negative-foreground">
        <CircleAlertIcon className="size-3.5 flex-none" aria-hidden="true" />
        {error}
      </p>
    )
  }
  if (!helper) return null
  return (
    <p id={id} className="text-xs/4 text-muted-foreground">
      {helper}
    </p>
  )
}
