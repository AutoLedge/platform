import type { ReactNode } from 'react'
import { Link } from 'react-router'
import LogoMark from '@/components/LogoMark'
import { cn, focusRing } from '@/lib/utils'

type AuthFrameProps = {
  children: ReactNode
  variant?: 'login' | 'signup'
}

/** The pre-login page: logo header and a centred card, outside the app shell (SPEC-AUTH → Layout). */
export default function AuthFrame({ children, variant = 'login' }: AuthFrameProps) {
  return (
    <div className="flex min-h-svh flex-col bg-background text-foreground">
      <header className="flex h-[72px] shrink-0 items-center px-8">
        <Link
          to="/"
          aria-label="AutoLedge home"
          className={cn('inline-flex items-center gap-2.5 rounded-sm text-base/6 font-semibold tracking-[-0.02em] text-foreground', focusRing)}
        >
          <LogoMark className="size-6" />
          <span>AutoLedge</span>
        </Link>
      </header>
      <main className="flex flex-1 items-center justify-center px-6 pt-6 pb-24">
        <section
          className={cn(
            'flex w-full flex-col gap-6 rounded-lg border border-border bg-card p-8',
            variant === 'signup' ? 'max-w-[460px]' : 'max-w-[420px]',
          )}
        >
          {children}
        </section>
      </main>
    </div>
  )
}
