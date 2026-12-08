// The new invoice's import area (SPEC-N23 §6, InvFormNew 1): the whole box is the file input,
// and a file can also be dropped on it. Nothing is saved until the person reviews the form.
import { useState } from "react";
import { CircleAlertIcon, DownloadIcon, UploadIcon } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { TEMPLATE_URL, type FileProblem } from "@/queries/invoice-files";

export function TemplateLink({ children = "Download template" }: { children?: string }) {
  return (
    <a
      href={TEMPLATE_URL}
      download="AutoLedge Invoice Template v1.xlsx"
      className="inline-flex items-center gap-1 text-xs text-primary underline underline-offset-2"
    >
      <DownloadIcon className="size-3" aria-hidden="true" />
      {children}
    </a>
  );
}

export function FileDropzone({
  onFile,
  readingName,
  problem,
}: {
  onFile: (file: File) => void;
  /** The file being read, while the parse runs. */
  readingName?: string;
  problem?: FileProblem | null;
}) {
  const [over, setOver] = useState(false);
  const reading = readingName !== undefined;

  return (
    <div className="flex flex-col gap-2">
      <label
        className={cn(
          "relative flex cursor-pointer flex-col items-center gap-1 rounded-lg border-[1.5px] border-dashed bg-background p-4 text-center transition-colors hover:bg-surface-hover focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-ring",
          problem ? "border-destructive bg-negative-tint hover:bg-negative-tint" : "border-input",
          over && "bg-surface-hover",
          reading && "pointer-events-none",
        )}
        onDragOver={(event) => {
          event.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(event) => {
          event.preventDefault();
          setOver(false);
          const file = event.dataTransfer.files[0];
          if (file && !reading) onFile(file);
        }}
      >
        <input
          type="file"
          accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          aria-label="Import from Excel: choose a .xlsx file"
          className="absolute inset-0 cursor-pointer opacity-0"
          disabled={reading}
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = ""; // choosing the same file again still fires
            if (file) onFile(file);
          }}
        />
        {reading ? (
          <div aria-live="polite" className="flex w-full flex-col items-center gap-1">
            <p className="font-medium">Reading {readingName}…</p>
            <p className="text-xs text-muted-foreground">This takes a moment. The form is filled in when it's done.</p>
            <Skeleton className="mt-1 h-1.5 w-40" />
          </div>
        ) : problem ? (
          <>
            <CircleAlertIcon className="size-5 text-destructive" aria-hidden="true" />
            <p role="alert" className="font-medium text-negative-foreground">
              {problem.title}
            </p>
            {problem.detail && <p className="text-xs text-negative-foreground">{problem.detail}</p>}
          </>
        ) : (
          <>
            <UploadIcon className="size-5 text-primary" aria-hidden="true" />
            <p className="font-medium">Import from Excel</p>
            <p className="text-xs text-muted-foreground">
              Drop a .xlsx here or <span className="text-primary underline underline-offset-2">choose a file</span>.
              Nothing is saved until you review it.
            </p>
          </>
        )}
      </label>
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs/4 text-muted-foreground">AutoLedge invoice template only · 5 MB max</span>
        <TemplateLink />
      </div>
      <div role="separator" className="flex items-center gap-3 text-xs text-muted-foreground">
        <span className="h-px flex-1 bg-border" />
        or enter the details
        <span className="h-px flex-1 bg-border" />
      </div>
    </div>
  );
}
