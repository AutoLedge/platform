import type { ReactNode } from "react";
import { Landmark } from "lucide-react";

/** No banks yet: one centred card carrying the page's only "Connect a bank" (or the owner note). */
export function ConnectionsEmpty({ action }: { action: ReactNode }) {
  return (
    <section
      aria-labelledby="connections-empty-heading"
      className="flex flex-col items-center gap-2 rounded-lg border border-border bg-card px-6 py-12 text-center"
    >
      <span aria-hidden className="mb-2 flex size-10 items-center justify-center rounded-sm bg-secondary">
        <Landmark className="size-5 text-primary" />
      </span>
      <h2 id="connections-empty-heading" className="text-base/6 font-semibold text-foreground">
        No banks connected
      </h2>
      <p className="max-w-xs text-[13px]/[18px] text-muted-foreground">
        Connect a bank and AutoLedge imports your transactions automatically.
      </p>
      <div className="mt-2">{action}</div>
    </section>
  );
}
