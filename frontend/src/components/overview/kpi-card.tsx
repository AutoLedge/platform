import type { ReactNode } from "react";
import { Link } from "react-router";
import { ChevronRightIcon } from "lucide-react";
import { WidgetError } from "@/components/overview/widget-error";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

type KpiState =
  | { status: "loading" }
  | { status: "error"; message?: string; onRetry: () => void }
  | {
      status: "ready";
      value: ReactNode;
      /** One or more help lines (12/16 muted); amounts inside them use <KpiAmount>. */
      help: ReactNode;
      link?: { to: string; label: string };
    };

/**
 * SPEC-OVERVIEW → KPI card: caption · value · help · link. Padding 16, gap 6, no shadow.
 * Loading shows skeleton bars; an error shows "Couldn't load." (or the given message) + Try again.
 */
export function KpiCard({ caption, state }: { caption: string; state: KpiState }) {
  return (
    <Card className="gap-1.5 p-4" aria-busy={state.status === "loading" || undefined}>
      <h2 className="text-xs/4 font-medium tracking-[.04em] text-muted-foreground uppercase">{caption}</h2>
      {state.status === "loading" ? (
        <>
          <Skeleton className="my-2.5 h-3 w-28 bg-surface-hover" />
          <Skeleton className="h-3 w-20 bg-surface-hover" />
        </>
      ) : state.status === "error" ? (
        <WidgetError message={state.message} onRetry={state.onRetry} className="mt-1" />
      ) : (
        <>
          <p className="font-mono text-2xl/8 font-medium tabular-nums">{state.value}</p>
          <div className="flex flex-col text-xs/4 text-muted-foreground">{state.help}</div>
          {state.link && (
            <Link
              to={state.link.to}
              className="mt-1 inline-flex items-center gap-0.5 self-start rounded-xs text-[13px] text-primary underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              {state.link.label}
              <ChevronRightIcon className="size-3.5" aria-hidden="true" />
            </Link>
          )}
        </>
      )}
    </Card>
  );
}

/** An amount inside a help line: mono, foreground. */
export function KpiAmount({ children }: { children: ReactNode }) {
  return <span className="font-mono text-foreground">{children}</span>;
}
