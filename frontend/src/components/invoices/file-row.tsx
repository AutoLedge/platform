import type { ReactNode } from "react";
import { FileSpreadsheetIcon } from "lucide-react";
import { cn } from "@/lib/utils";

/** One file in the sheet's File section: icon, name, a muted detail line, then its buttons. */
export function FileRow({
  name,
  detail,
  failed = false,
  children,
}: {
  name: string;
  detail: ReactNode;
  failed?: boolean;
  children?: ReactNode;
}) {
  return (
    <div
      className={cn(
        "flex items-center gap-2.5 rounded-md border bg-card px-2.5 py-2",
        failed ? "border-destructive" : "border-border",
      )}
    >
      <FileSpreadsheetIcon
        className={cn("size-4 flex-none", failed ? "text-destructive" : "text-positive")}
        aria-hidden="true"
      />
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium" title={name}>
          {name}
        </p>
        <p className={cn("text-xs/4", failed ? "text-negative-foreground" : "text-muted-foreground")}>{detail}</p>
      </div>
      <div className="flex flex-none items-center gap-1.5">{children}</div>
    </div>
  );
}

/** A refused file, in a red-bordered note under the File section or in the drop area. */
export function FileProblemNote({ title, detail, children }: { title: string; detail?: ReactNode; children?: ReactNode }) {
  return (
    <div role="alert" className="flex items-start gap-2 rounded-md border border-destructive px-3 py-2 text-xs/4">
      <div className="min-w-0 flex-1">
        <p className="font-medium text-negative-foreground">{title}</p>
        {detail && <p className="text-muted-foreground">{detail}</p>}
      </div>
      {children}
    </div>
  );
}
