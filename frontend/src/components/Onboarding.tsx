import type { ReactNode } from 'react'
import { CheckIcon, ClockIcon, ShieldCheckIcon } from 'lucide-react'
import { Card } from '@/components/ui/card'
import { cn } from '@/lib/utils'

const steps = ['Business details', 'Connect accounts', 'Review & finish'] as const

/** The 3-step indicator. `current` is 1-based. */
export function OnboardingSteps({ current }: { current: 1 | 2 | 3 }) {
  return (
    <div>
      <ol className="flex items-center gap-3 max-sm:hidden" aria-label="Setup progress">
        {steps.map((label, index) => {
          const step = index + 1
          const state = step < current ? 'completed' : step === current ? 'current' : 'upcoming'
          return (
            <li
              key={label}
              className={cn('flex min-w-0 items-center gap-3', step < steps.length && 'flex-1')}
              aria-current={state === 'current' ? 'step' : undefined}
            >
              <span
                aria-hidden="true"
                className={cn(
                  'flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold',
                  state === 'completed' && 'bg-primary text-primary-foreground',
                  state === 'current' && 'border-2 border-primary text-primary',
                  state === 'upcoming' && 'border border-border text-muted-foreground',
                )}
              >
                {state === 'completed' ? <CheckIcon className="size-3.5" /> : step}
              </span>
              <span className="flex min-w-0 flex-col">
                <span className={cn('truncate text-[13px] font-medium', state === 'upcoming' ? 'text-muted-foreground' : 'text-foreground')}>
                  {label}
                </span>
                <span className="text-xs/4 text-muted-foreground">
                  {state === 'completed' ? 'Completed' : state === 'current' ? 'In progress' : 'Up next'}
                </span>
              </span>
              {step < steps.length && (
                <span aria-hidden="true" className={cn('h-px min-w-6 flex-1', step < current ? 'bg-primary' : 'bg-border')} />
              )}
            </li>
          )
        })}
      </ol>
      <div className="sm:hidden">
        <p className="text-[13px] font-medium text-foreground">
          Step {current} of {steps.length}: {steps[current - 1]}
        </p>
        <div
          className="mt-2 h-1 overflow-hidden rounded-full bg-muted"
          role="progressbar"
          aria-label="Setup progress"
          aria-valuemin={1}
          aria-valuemax={steps.length}
          aria-valuenow={current}
        >
          <div className="h-full rounded-full bg-primary" style={{ width: `${(current / steps.length) * 100}%` }} />
        </div>
      </div>
    </div>
  )
}

/** Page heading with the time chip, the step indicator, the two-column body and the footer. */
export function OnboardingPage({
  step,
  title,
  subtitle,
  time,
  aside,
  children,
}: {
  step: 1 | 2 | 3
  title: string
  subtitle: string
  time: string
  aside: ReactNode
  children: ReactNode
}) {
  return (
    <main className="mx-auto flex w-full max-w-[1080px] flex-col gap-6 px-8 pt-6 pb-10 max-md:px-4">
      <OnboardingHeading title={title} subtitle={subtitle} chip={time} />
      <OnboardingSteps current={step} />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0">{children}</div>
        <div className="flex flex-col gap-4">{aside}</div>
      </div>
      <OnboardingFooter left="AutoLedge · Business setup" right={`Step ${step} of 3`} />
    </main>
  )
}

export function OnboardingHeading({ title, subtitle, chip }: { title: string; subtitle: string; chip?: string }) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-2xl/8 font-semibold text-foreground">{title}</h1>
        <p className="mt-1 text-[13px] text-muted-foreground">{subtitle}</p>
      </div>
      {chip && (
        <p className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-2.5 py-1 text-xs text-muted-foreground">
          <ClockIcon className="size-3.5" aria-hidden="true" />
          {chip}
        </p>
      )}
    </header>
  )
}

/** The main card of a step: heading, intro and a divider above its content. */
export function OnboardingCard({
  title,
  intro,
  children,
}: {
  title: string
  intro: string
  children: ReactNode
}) {
  return (
    <Card className="gap-0">
      <section className="flex flex-col gap-5 p-6 max-sm:p-4">
        <div className="border-b border-border pb-4">
          <h2 className="text-base/6 font-semibold text-foreground">{title}</h2>
          <p className="mt-0.5 text-[13px] text-muted-foreground">{intro}</p>
        </div>
        {children}
      </section>
    </Card>
  )
}

/** Back, Save and exit and the primary action: stacked on phones, one row otherwise. */
export function OnboardingActions({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-3 border-t border-border pt-4 max-sm:flex-col-reverse max-sm:items-stretch [&>*:last-child]:sm:ml-auto">
      {children}
    </div>
  )
}

export function OnboardingFooter({ left, right }: { left: string; right: ReactNode }) {
  return (
    <footer className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-t border-border pt-4 text-xs/4 text-muted-foreground">
      <span>{left}</span>
      <span>{right}</span>
    </footer>
  )
}

type GuideItem = { title: string; text: string }

/** The right-hand guide card, the note below it and the support line. */
export function OnboardingAside({
  badge,
  title,
  intro,
  items,
  note,
  support,
}: {
  badge?: string
  title: string
  intro: string
  items: GuideItem[]
  note: { title: string; text: string }
  support: string
}) {
  return (
    <>
      <Card className="gap-0 p-5">
        <section>
          {badge && (
            <p className="mb-3 inline-flex items-center gap-1 rounded-sm bg-positive/15 px-1.5 py-px text-xs font-medium text-positive">
              <CheckIcon className="size-3" aria-hidden="true" />
              {badge}
            </p>
          )}
          <h2 className="text-sm/5 font-semibold text-foreground">{title}</h2>
          <p className="mt-0.5 text-xs/4 text-muted-foreground">{intro}</p>
          <ol className="mt-4 flex flex-col gap-3">
            {items.map((item, index) => (
              <li key={item.title} className="flex items-start gap-3">
                <span
                  aria-hidden="true"
                  className="flex size-6 shrink-0 items-center justify-center rounded-md bg-secondary font-mono text-[11px] font-semibold text-secondary-foreground"
                >
                  {index + 1}
                </span>
                <span className="flex min-w-0 flex-col">
                  <strong className="text-[13px] font-medium text-foreground">{item.title}</strong>
                  <span className="text-xs/4 text-muted-foreground">{item.text}</span>
                </span>
              </li>
            ))}
          </ol>
        </section>
      </Card>
      <OnboardingNote title={note.title} text={note.text} />
      <p className="px-1 text-xs/4 text-muted-foreground">
        {support} <span className="font-medium text-foreground">Contact support</span>
      </p>
    </>
  )
}

export function OnboardingNote({ title, text }: { title: string; text: string }) {
  return (
    <aside className="flex gap-3 rounded-lg border border-border bg-muted/60 p-4">
      <ShieldCheckIcon className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
      <div>
        <p className="text-[13px] font-medium text-foreground">{title}</p>
        <p className="mt-0.5 text-xs/4 text-muted-foreground">{text}</p>
      </div>
    </aside>
  )
}
