import type { ReactNode } from "react";
import { CircleAlertIcon, LockIcon } from "lucide-react";
import { cn } from "@/lib/utils";

/** What a control needs to point at its label's helper and error (SPEC-N23 §8). */
export type FieldControlProps = {
  id: string;
  "aria-invalid": true | undefined;
  "aria-describedby": string | undefined;
};

/**
 * A labelled field: uppercase label (with "(optional)" or a lock), the control, then the helper
 * and the error. `labelFor` false renders the label as text, for groups with their own label.
 */
export function FormField({
  id,
  label,
  optional = false,
  locked = false,
  helper,
  error,
  className,
  labelFor = true,
  children,
}: {
  id: string;
  label: ReactNode;
  optional?: boolean;
  locked?: boolean;
  helper?: ReactNode;
  error?: string;
  className?: string;
  labelFor?: boolean;
  children: (control: FieldControlProps) => ReactNode;
}) {
  const helperId = helper ? `${id}-help` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [errorId, helperId].filter(Boolean).join(" ") || undefined;
  const labelContent = (
    <>
      {locked && <LockIcon className="size-3.5" aria-hidden="true" />}
      {label}
      {optional && <span className="tracking-normal normal-case font-normal">(optional)</span>}
    </>
  );
  const labelClass = "flex items-center gap-1.5 text-xs/4 font-medium tracking-[.04em] text-muted-foreground uppercase";
  return (
    <div className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      {labelFor ? (
        <label htmlFor={id} className={labelClass}>
          {labelContent}
        </label>
      ) : (
        <span id={`${id}-label`} className={labelClass}>
          {labelContent}
        </span>
      )}
      {children({ id, "aria-invalid": error ? true : undefined, "aria-describedby": describedBy })}
      {error && (
        <p id={errorId} className="flex items-start gap-1.5 text-xs/4 text-negative-foreground">
          <CircleAlertIcon className="mt-px size-3.5 flex-none" aria-hidden="true" />
          {error}
        </p>
      )}
      {helper && (
        <p id={helperId} className="text-xs/4 text-muted-foreground">
          {helper}
        </p>
      )}
    </div>
  );
}
