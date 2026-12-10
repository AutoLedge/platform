import { useState, type FormEvent, type ReactNode } from 'react'
import { Link } from 'react-router'
import { ArrowRightIcon, Building2Icon, InfoIcon, UsersIcon } from 'lucide-react'
import { FormField } from '@/components/invoices/form-field'
import { fieldControlClass } from '@/components/invoices/form-styles'
import { OnboardingFooter, OnboardingHeading, OnboardingNote } from '@/components/Onboarding'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'

// Rendered by Home when the user has no business.

const createSteps = ['Add your business details', 'Connect your financial accounts', 'Review and finish setup']

export default function ChooseBusiness() {
  const [joinNote, setJoinNote] = useState(false)

  // Invitations don't exist yet: say so, and make no API call.
  const onJoin = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setJoinNote(true)
  }

  return (
    <main className="mx-auto flex w-full max-w-[1080px] flex-col gap-6 px-8 pt-6 pb-10 max-md:px-4">
      <OnboardingHeading title="Overview" subtitle="Welcome to AutoLedge. Your business journey starts here." />

      <div>
        <h2 className="text-lg/7 font-semibold text-foreground">You’re not a member of a business yet</h2>
        <p className="mt-0.5 text-[13px] text-muted-foreground">
          Create your own workspace or join an existing business to see your overview.
        </p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <ChoiceCard
          id="create-business-title"
          eyebrow="Start something new"
          title="Create a business"
          description="Set up a workspace for your business and bring your finances into one place."
          icon={<Building2Icon className="size-4" aria-hidden="true" />}
        >
          <ol className="flex flex-col gap-2.5">
            {createSteps.map((step, index) => (
              <li key={step} className="flex items-center gap-3 text-[13px] text-foreground">
                <span
                  aria-hidden="true"
                  className="flex size-6 shrink-0 items-center justify-center rounded-md bg-muted font-mono text-[11px] font-semibold text-muted-foreground"
                >
                  {index + 1}
                </span>
                {step}
              </li>
            ))}
          </ol>
          <p className="mt-auto text-xs/4 text-muted-foreground">About 5 minutes · You’ll manage the business</p>
          <Link className={buttonVariants({ size: 'lg', className: 'w-full' })} to="/onboarding/business">
            Create a business <ArrowRightIcon data-icon="inline-end" aria-hidden="true" />
          </Link>
        </ChoiceCard>

        <ChoiceCard
          id="join-business-title"
          eyebrow="Work with your team"
          title="Join a business"
          description="Already part of a team? Use an invitation from your business administrator to get access."
          icon={<UsersIcon className="size-4" aria-hidden="true" />}
        >
          <form className="flex flex-1 flex-col gap-4" onSubmit={onJoin}>
            <FormField
              id="invitation"
              label="Invitation link or code"
              helper="Don’t have an invitation? Ask your business administrator to send you one."
            >
              {(control) => (
                <Input
                  {...control}
                  name="invitation"
                  className={fieldControlClass}
                  placeholder="Paste your invitation link or code"
                  autoComplete="off"
                  aria-describedby={[control['aria-describedby'], joinNote ? 'join-note' : null].filter(Boolean).join(' ') || undefined}
                />
              )}
            </FormField>
            {joinNote && (
              <p
                className="flex items-start gap-2 rounded-md border border-border bg-muted px-3 py-2 text-xs/4 text-foreground"
                id="join-note"
                role="status"
              >
                <InfoIcon className="mt-px size-3.5 shrink-0 text-primary" aria-hidden="true" />
                Joining with an invitation isn’t available yet.
              </p>
            )}
            <Button className="mt-auto w-full" variant="outline" size="lg" type="submit">
              Join a business
            </Button>
          </form>
        </ChoiceCard>
      </div>

      <OnboardingNote
        title="Your overview appears once you belong to a business."
        text="Joining uses your team’s existing workspace. Creating starts the three-step business onboarding."
      />

      <OnboardingFooter left="AutoLedge · Overview" right="Need help? Contact support" />
    </main>
  )
}

function ChoiceCard({
  id,
  eyebrow,
  title,
  description,
  icon,
  children,
}: {
  id: string
  eyebrow: string
  title: string
  description: string
  icon: ReactNode
  children: ReactNode
}) {
  return (
    <Card className="gap-0">
      <section aria-labelledby={id} className="flex flex-1 flex-col gap-5 p-6 max-sm:p-4">
        <div className="flex flex-col gap-1 border-b border-border pb-4">
          <span className="mb-2 flex size-8 items-center justify-center rounded-md bg-secondary text-secondary-foreground">{icon}</span>
          <p className="text-xs/4 font-medium tracking-[.04em] text-muted-foreground uppercase">{eyebrow}</p>
          <h3 id={id} className="text-base/6 font-semibold text-foreground">
            {title}
          </h3>
          <p className="text-[13px] text-muted-foreground">{description}</p>
        </div>
        {children}
      </section>
    </Card>
  )
}
