import { Link } from 'react-router'
import { cn, focusRing } from '@/lib/utils'

/** The divider and the link to the other auth page. */
export function AuthFooter({ prompt, linkText, to }: { prompt?: string; linkText: string; to: string }) {
  return (
    <div className="border-t border-border pt-4 text-center text-[13px]/[18px] text-muted-foreground">
      {prompt && <>{prompt} </>}
      <Link to={to} className={cn('rounded-sm font-medium text-primary hover:underline', focusRing)}>
        {linkText}
      </Link>
    </div>
  )
}
