import { useState, type FormEvent, type ReactNode } from "react";
import { Form, Link, useActionData, useNavigation, useParams } from "react-router";
import { CheckIcon, LockIcon, MonitorIcon, MoonIcon, SunIcon } from "lucide-react";
import { FormField } from "@/components/invoices/form-field";
import { fieldControlClass, selectClass } from "@/components/invoices/form-styles";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { currencyLabel, currencyOptions } from "@/lib/currencies";
import { getTheme, setTheme, type Theme } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { useBusiness } from "@/queries/businesses";
import { MAX_BUSINESS_NAME } from "@/routes/onboarding/onboarding-loaders";
import type { SettingsActionData } from "@/routes/settings/settings-actions";

export default function Settings() {
  const businessId = useParams().businessId!;
  const business = useBusiness(businessId);

  return (
    <main className="mx-auto flex w-full max-w-[960px] flex-col gap-8 px-8 pt-6 pb-10 max-md:px-4">
      <header>
        <h1 className="text-2xl/8 font-semibold text-foreground">Settings</h1>
        <p className="mt-1 text-[13px] text-muted-foreground">Manage {business.name} and how AutoLedge looks for you.</p>
      </header>

      <SettingsSection title="Business details" description="The name your team sees and the currency amounts are shown in.">
        <BusinessDetailsForm
          key={`${business.name}|${business.currency}`}
          businessId={businessId}
          name={business.name}
          currency={business.currency}
          canEdit={business.role === "owner"}
        />
      </SettingsSection>

      <SettingsSection title="Appearance" description="Saved on this device only.">
        <AppearanceCard />
      </SettingsSection>

      <SettingsSection title="Workspace" description="Your access and where to manage the rest of the setup.">
        <WorkspaceCard businessId={businessId} role={business.role} />
      </SettingsSection>
    </main>
  );
}

function SettingsSection({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  const id = `settings-${title.toLowerCase().replace(/\s+/g, "-")}`;
  return (
    <section aria-labelledby={id} className="grid gap-3 md:grid-cols-[220px_minmax(0,1fr)] md:gap-8">
      <div>
        <h2 id={id} className="text-sm/5 font-semibold text-foreground">
          {title}
        </h2>
        <p className="mt-0.5 text-xs/4 text-muted-foreground">{description}</p>
      </div>
      {children}
    </section>
  );
}

function BusinessDetailsForm({
  businessId,
  name: savedName,
  currency: savedCurrency,
  canEdit,
}: {
  businessId: string;
  name: string;
  currency: string;
  canEdit: boolean;
}) {
  const navigation = useNavigation();
  const actionData = useActionData<SettingsActionData>();
  const [name, setName] = useState(savedName);
  const [currency, setCurrency] = useState(savedCurrency);
  const [clientError, setClientError] = useState<string | null>(null);
  const [dismissed, setDismissed] = useState<SettingsActionData | undefined>(undefined);

  const submitting = navigation.state !== "idle" && navigation.formAction === `/b/${businessId}/settings`;
  const dirty = name.trim() !== savedName || currency !== savedCurrency;
  const serverError = actionData && actionData !== dismissed && "error" in actionData ? actionData.error : null;
  const error = clientError ?? serverError;

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    const trimmed = name.trim();
    const problem = !trimmed
      ? "Enter a business name"
      : trimmed.length > MAX_BUSINESS_NAME
        ? `Use ${MAX_BUSINESS_NAME} characters or fewer`
        : null;
    if (problem) {
      event.preventDefault();
      setClientError(problem);
    }
  };

  const reset = () => {
    setName(savedName);
    setCurrency(savedCurrency);
    setClientError(null);
    setDismissed(actionData);
  };

  return (
    <Card>
      <Form method="post" noValidate onSubmit={onSubmit} className="contents">
        <CardContent className="flex flex-col gap-5 pt-4">
          <FormField
            id="settings-name"
            label="Business name"
            locked={!canEdit}
            error={error}
            helper="Shown in the sidebar, the business switcher and on every page."
          >
            {(control) => (
              <Input
                {...control}
                name="name"
                autoComplete="organization"
                maxLength={MAX_BUSINESS_NAME}
                className={fieldControlClass}
                value={name}
                disabled={!canEdit}
                onChange={(event) => {
                  setName(event.target.value);
                  setClientError(null);
                  setDismissed(actionData);
                }}
              />
            )}
          </FormField>
          <FormField
            id="settings-currency"
            label="Currency"
            locked={!canEdit}
            helper="Amounts are shown in this currency. Changing it doesn’t convert anything."
          >
            {(control) => (
              <select
                {...control}
                name="currency"
                className={cn(selectClass, "sm:max-w-[280px]")}
                value={currency}
                disabled={!canEdit}
                onChange={(event) => setCurrency(event.target.value)}
              >
                {currencyOptions(savedCurrency).map((code) => (
                  <option key={code} value={code}>
                    {currencyLabel(code)}
                  </option>
                ))}
              </select>
            )}
          </FormField>
        </CardContent>
        <CardFooter className="flex-wrap justify-between gap-3 bg-muted/40">
          {canEdit ? (
            <>
              <p className="text-xs/4 text-muted-foreground" aria-live="polite">
                {dirty ? "You have unsaved changes." : "All changes saved."}
              </p>
              <div className="ml-auto flex gap-2">
                <Button type="button" variant="ghost" onClick={reset} disabled={!dirty || submitting}>
                  Discard
                </Button>
                <Button type="submit" disabled={!dirty || submitting}>
                  {submitting ? "Saving…" : "Save changes"}
                </Button>
              </div>
            </>
          ) : (
            <p className="flex items-center gap-1.5 text-xs/4 text-muted-foreground">
              <LockIcon className="size-3.5" aria-hidden="true" />
              Only owners can change the business details.
            </p>
          )}
        </CardFooter>
      </Form>
    </Card>
  );
}

const THEMES: { value: Theme; label: string; icon: typeof SunIcon }[] = [
  { value: "light", label: "Light", icon: SunIcon },
  { value: "dark", label: "Dark", icon: MoonIcon },
  { value: "system", label: "System", icon: MonitorIcon },
];

function AppearanceCard() {
  const [theme, setThemeState] = useState<Theme>(getTheme);

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h3 id="settings-theme">Theme</h3>
        </CardTitle>
        <CardDescription>System follows your device’s light or dark setting.</CardDescription>
      </CardHeader>
      <CardContent>
        <div role="radiogroup" aria-labelledby="settings-theme" className="grid grid-cols-3 gap-3 max-sm:gap-2">
          {THEMES.map(({ value, label, icon: Icon }) => {
            const selected = theme === value;
            return (
              <button
                key={value}
                type="button"
                role="radio"
                aria-checked={selected}
                onClick={() => {
                  setTheme(value);
                  setThemeState(value);
                }}
                className={cn(
                  "group flex flex-col overflow-hidden rounded-lg border bg-card text-left transition-colors",
                  selected ? "border-primary ring-1 ring-primary" : "border-border hover:border-input",
                )}
              >
                <ThemePreview theme={value} />
                <span className="flex items-center gap-1.5 border-t border-border px-3 py-2 text-[13px] font-medium text-foreground">
                  <Icon className="size-3.5 text-muted-foreground" aria-hidden="true" />
                  {label}
                  {selected && <CheckIcon className="ml-auto size-3.5 text-primary" aria-hidden="true" />}
                </span>
              </button>
            );
          })}
        </div>
      </CardContent>
    </Card>
  );
}

function ThemePreview({ theme }: { theme: Theme }) {
  const pane = (mode: "light" | "dark") => (
    <div className={cn(mode, "flex h-full flex-1 gap-1 bg-background p-1.5")}>
      <div className="w-3 rounded-sm bg-sidebar" />
      <div className="flex flex-1 flex-col gap-1">
        <div className="h-1.5 w-2/3 rounded-full bg-muted-foreground/40" />
        <div className="flex-1 rounded-sm border border-border bg-card p-1">
          <div className="h-1.5 w-1/2 rounded-full bg-primary" />
        </div>
      </div>
    </div>
  );
  return (
    <div aria-hidden="true" className="flex h-16 sm:h-20">
      {theme === "system" ? (
        <>
          {pane("light")}
          {pane("dark")}
        </>
      ) : (
        pane(theme)
      )}
    </div>
  );
}

function WorkspaceCard({ businessId, role }: { businessId: string; role: string }) {
  const isOwner = role === "owner";
  return (
    <Card>
      <dl className="divide-y divide-border">
        <WorkspaceRow
          term="Your role"
          detail={isOwner ? "Owner: you can change business details and bank connections." : "Member: you can view and reconcile."}
          value={<span className="rounded-sm bg-secondary px-1.5 py-px text-xs font-medium text-secondary-foreground capitalize">{role}</span>}
        />
        <WorkspaceRow
          term="Bank connections"
          detail="Connect, refresh or remove the banks AutoLedge imports from."
          value={
            <Link to={`/b/${businessId}/connections`} className={buttonVariants({ variant: "outline", size: "sm" })}>
              Manage
            </Link>
          }
        />
        {isOwner && (
          <WorkspaceRow
            term="Setup guide"
            detail="Walk through the business setup steps again."
            value={
              <Link to={`/b/${businessId}/onboarding/business`} className={buttonVariants({ variant: "outline", size: "sm" })}>
                Open
              </Link>
            }
          />
        )}
      </dl>
    </Card>
  );
}

function WorkspaceRow({ term, detail, value }: { term: string; detail: string; value: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 px-4 py-3">
      <div className="min-w-0">
        <dt className="text-[13px] font-medium text-foreground">{term}</dt>
        <dd className="mt-0.5 text-xs/4 text-muted-foreground">{detail}</dd>
      </div>
      <dd className="shrink-0">{value}</dd>
    </div>
  );
}
