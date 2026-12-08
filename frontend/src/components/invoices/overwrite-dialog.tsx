import { Fragment } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { FIELD_LABELS, type InvoiceField } from "./invoice-form-model";

/** "Total and Due date", "Total, Notes and Due date". */
function FieldList({ fields }: { fields: readonly InvoiceField[] }) {
  return fields.map((field, index) => (
    <Fragment key={field}>
      {index > 0 && (index === fields.length - 1 ? " and " : ", ")}
      <strong className="font-semibold text-foreground">{FIELD_LABELS[field]}</strong>
    </Fragment>
  ));
}

/**
 * Asked before an import changes values already in the form (SPEC-N23 §6, InvDialogs). With typed
 * edits it's the spec's "Replace the details you've changed?"; over values that came from the
 * invoice or an earlier file, it asks whether to update the form.
 */
export function OverwriteDialog({
  fileName,
  fields,
  typed,
  onKeep,
  onReplace,
}: {
  fileName: string;
  fields: readonly InvoiceField[];
  typed: boolean;
  onKeep: () => void;
  onReplace: () => void;
}) {
  return (
    <Dialog open onOpenChange={(open) => !open && onKeep()}>
      <DialogContent showCloseButton={false}>
        <DialogHeader>
          <DialogTitle>{typed ? "Replace the details you've changed?" : `Update the form from ${fileName}?`}</DialogTitle>
          <DialogDescription>
            Importing {fileName} will overwrite what's in <FieldList fields={fields} />. Nothing is saved yet.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" onClick={onKeep}>
            {typed ? "Keep my edits" : "Keep the form"}
          </Button>
          <Button onClick={onReplace}>{typed ? "Import and replace" : "Update fields"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
