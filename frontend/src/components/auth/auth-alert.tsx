import { CircleAlertIcon } from 'lucide-react'

/** A form-level error above the fields (wrong credentials, server errors). */
export function AuthAlert({ children }: { children: string }) {
  return (
    <div role="alert" className="flex items-start gap-2 rounded-md bg-negative-tint px-3 py-2.5 text-[13px]/[18px] text-negative-foreground">
      <CircleAlertIcon className="mt-px size-4 flex-none" aria-hidden="true" />
      <p>{children}</p>
    </div>
  )
}
