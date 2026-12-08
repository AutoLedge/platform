// The sheet's File section (SPEC-N23 §6, InvFormNew 4, InvFormEdit A and C). A chosen file waits
// in the browser until Save; Download and Remove act on the stored file straight away.
import { useRef, useState } from "react";
import { DownloadIcon, PaperclipIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { Schemas } from "@/lib/api";
import { formatFileSize, formatShortDate } from "@/lib/format";
import type { FileProblem } from "@/queries/invoice-files";
import { FileProblemNote, FileRow } from "./file-row";
import { TemplateLink } from "./file-dropzone";
import { retryAttach, startDownload } from "./invoice-file-actions";
import { setPendingFile, type PendingFile } from "./pending-files";
import { RemoveFileDialog } from "./remove-file-dialog";

const labelClass = "text-xs/4 font-medium tracking-[.04em] text-muted-foreground uppercase";

export function FileSection({
  businessId,
  invoice,
  pendingKey,
  pending,
  readingName,
  problem,
  notTemplate,
  onChoose,
}: {
  businessId: string;
  invoice?: Schemas["InvoiceDetail"];
  pendingKey: string;
  pending: PendingFile | undefined;
  /** A file chosen here is being read. */
  readingName?: string;
  problem?: FileProblem | null;
  /** The kept file isn't the template: nothing was read from it. */
  notTemplate: boolean;
  onChoose: (file: File) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [removing, setRemoving] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [retryProblem, setRetryProblem] = useState<FileProblem | null>(null);
  const stored = invoice?.file ?? null;
  const choose = () => input.current?.click();
  const shownProblem = problem ?? retryProblem;

  async function retry() {
    if (!invoice) return;
    setRetrying(true);
    setRetryProblem(await retryAttach(businessId, invoice.id, invoice.invoice_number));
    setRetrying(false);
  }

  let body;
  if (pending?.kind === "attach-failed") {
    body = (
      <FileRow name={pending.file.name} detail={`Not attached · ${formatFileSize(pending.file.size)}`} failed>
        <Button type="button" variant="outline" size="sm" onClick={retry} disabled={retrying}>
          {retrying ? "Retrying…" : "Retry"}
        </Button>
        <Button type="button" variant="outline" size="sm" onClick={() => setPendingFile(pendingKey, undefined)}>
          Remove
        </Button>
      </FileRow>
    );
  } else if (pending && pending.kind !== "incoming") {
    const size = formatFileSize(pending.file.size);
    body = (
      <>
        <FileRow
          name={pending.file.name}
          detail={stored ? `${size} · replaces ${stored.filename} when you save` : `${size} · attached when you save`}
        >
          <Button type="button" variant="outline" size="sm" onClick={choose}>
            Replace
          </Button>
          <Button type="button" variant="outline" size="sm" onClick={() => setPendingFile(pendingKey, undefined)}>
            {stored ? "Undo" : "Remove"}
          </Button>
        </FileRow>
        <p className="text-xs/4 text-muted-foreground">
          Replace reads the new file and asks before changing fields. {stored ? "Undo keeps the current file." : "Remove only takes the file off."}
        </p>
      </>
    );
  } else if (stored && invoice) {
    body = (
      <FileRow
        name={stored.filename}
        detail={`${formatFileSize(stored.size_bytes)} · attached ${formatShortDate(new Date(stored.uploaded_at))}`}
      >
        <Button type="button" variant="outline" size="sm" onClick={() => void startDownload(businessId, invoice.id)}>
          <DownloadIcon data-icon="inline-start" />
          Download
        </Button>
        <Button type="button" variant="outline" size="sm" onClick={choose}>
          Replace
        </Button>
        <Button type="button" variant="outline" size="sm" onClick={() => setRemoving(true)}>
          Remove
        </Button>
      </FileRow>
    );
  } else {
    body = (
      <div className="flex items-center gap-2.5">
        <Button type="button" variant="outline" size="lg" onClick={choose}>
          <PaperclipIcon data-icon="inline-start" />
          Attach a file
        </Button>
        <span className="text-xs text-muted-foreground">{invoice ? "No file yet. .xlsx, up to 5 MB" : ".xlsx, up to 5 MB"}</span>
      </div>
    );
  }

  return (
    <section aria-label="File" className="flex flex-col gap-1.5">
      <span className={labelClass}>
        File{" "}
        {!invoice && !pending && <span className="font-normal tracking-normal normal-case">(optional)</span>}
      </span>
      <input
        ref={input}
        type="file"
        accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        className="hidden"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) onChoose(file);
        }}
      />
      {body}
      {readingName && (
        <p aria-live="polite" className="text-xs text-muted-foreground">
          Reading {readingName}…
        </p>
      )}
      {notTemplate && pending && !readingName && (
        <p className="text-xs/4 text-muted-foreground">Not the AutoLedge template, so no details were read.</p>
      )}
      {shownProblem && (
        <FileProblemNote title={shownProblem.title} detail={shownProblem.detail}>
          {shownProblem.template && <TemplateLink />}
        </FileProblemNote>
      )}
      {invoice && stored && (
        <RemoveFileDialog
          businessId={businessId}
          invoice={{ id: invoice.id, invoice_number: invoice.invoice_number, fileName: stored.filename }}
          open={removing}
          onOpenChange={setRemoving}
        />
      )}
    </section>
  );
}
