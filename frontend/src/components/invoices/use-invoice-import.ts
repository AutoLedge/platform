// Reading an Excel file into the invoice form (SPEC-N23 §6). Every chosen file is parsed (Sebastian,
// 2026-12-07): from the new invoice's drop area, and from Attach / Replace in either sheet. Values
// already in the form are only overwritten after the overwrite prompt. The file itself waits in the
// pending-files store and goes up with Save.
import { useState, type Dispatch, type SetStateAction } from "react";
import { useMutation } from "@tanstack/react-query";
import { useBusinessCurrency } from "@/queries/businesses";
import { checkXlsx, parseInvoiceFile, type FileProblem } from "@/queries/invoice-files";
import { describeFileError } from "./invoice-file-actions";
import {
  applyParsed,
  conflictingFields,
  emptyInvoiceValues,
  parsedValues,
  warningsByField,
  type InvoiceField,
  type InvoiceFormValues,
} from "./invoice-form-model";
import { setPendingFile } from "./pending-files";

/** Where the file was chosen: the drop area only takes the template; Attach / Replace take any .xlsx. */
export type FileSource = "dropzone" | "file";

/** What the last import read, shown as the info banner and the "Check:" lines. */
export type ImportReview = {
  fileName: string;
  /** Not the template: the file is kept, but nothing was read from it. */
  notTemplate: boolean;
  warnings: Partial<Record<InvoiceField, string>>;
  totalNotes: string[];
  general: string[];
  counterpartyFromFile: boolean;
};

type Prompt = {
  file: File;
  parsed: Partial<InvoiceFormValues>;
  review: ImportReview;
  conflicts: InvoiceField[];
  typed: boolean;
};

export function useInvoiceImport({
  businessId,
  pendingKey,
  isEdit,
  values,
  setValues,
  typed,
  locked = [],
  onApplied,
}: {
  businessId: string;
  /** "new" or the invoice id: where the chosen file waits until Save. */
  pendingKey: string;
  isEdit: boolean;
  values: InvoiceFormValues;
  setValues: Dispatch<SetStateAction<InvoiceFormValues>>;
  /** Fields the person typed in since the form opened or the last import. */
  typed: ReadonlySet<InvoiceField>;
  /** Fields the import must not change (direction and currency once the invoice is matched). */
  locked?: readonly InvoiceField[];
  /** After the form takes the file's values: clear "typed" and the fields' old errors. */
  onApplied: (filled: InvoiceField[]) => void;
}) {
  // A new invoice's untouched form, so the default currency doesn't count as typed in.
  const businessCurrency = useBusinessCurrency(businessId);
  const [reading, setReading] = useState<{ name: string; source: FileSource } | null>(null);
  const [problem, setProblem] = useState<(FileProblem & { source: FileSource }) | null>(null);
  const [review, setReview] = useState<ImportReview | null>(null);
  const [prompt, setPrompt] = useState<Prompt | null>(null);
  const parse = useMutation({ mutationFn: (file: File) => parseInvoiceFile(businessId, file) });

  function keep(file: File, nextReview: ImportReview) {
    setPendingFile(pendingKey, { file, kind: isEdit ? "replace" : "import" });
    setReview(nextReview);
  }

  function apply(file: File, parsed: Partial<InvoiceFormValues>, nextReview: ImportReview, keepFields: InvoiceField[]) {
    setValues((current) => applyParsed(current, parsed, keepFields));
    keep(file, nextReview);
    onApplied((Object.keys(parsed) as InvoiceField[]).filter((name) => !keepFields.includes(name)));
  }

  async function chooseFile(file: File, source: FileSource) {
    setProblem(null);
    const refused = checkXlsx(file, source === "dropzone" ? "imported" : "attached");
    if (refused) {
      setProblem({ ...refused, source });
      return;
    }

    setReading({ name: file.name, source });
    let result;
    try {
      result = await parse.mutateAsync(file);
    } catch (error) {
      const refusal = describeFileError(error);
      // Any .xlsx can be attached: outside the drop area, a workbook that isn't the template is
      // still kept, with nothing read from it.
      if (source === "file" && refusal.template) {
        keep(file, {
          fileName: file.name,
          notTemplate: true,
          warnings: {},
          totalNotes: [],
          general: [],
          counterpartyFromFile: false,
        });
      } else {
        setProblem({ ...refusal, source });
      }
      return;
    } finally {
      setReading(null);
    }

    const parsed = parsedValues(result.fields);
    for (const name of locked) delete parsed[name];
    const { fields, totalNotes, general } = warningsByField(result.warnings);
    const nextReview: ImportReview = {
      fileName: file.name,
      notTemplate: false,
      warnings: fields,
      totalNotes,
      general,
      counterpartyFromFile: parsed.counterparty_name !== undefined,
    };
    // On a new invoice, only what the person (or an earlier file) put there counts as "theirs".
    const conflicts = conflictingFields(values, parsed, isEdit ? undefined : emptyInvoiceValues(businessCurrency));
    if (conflicts.length === 0) apply(file, parsed, nextReview, []);
    else setPrompt({ file, parsed, review: nextReview, conflicts, typed: conflicts.some((name) => typed.has(name)) });
  }

  /** The overwrite prompt's answer. Keeping still takes the file and fills the other fields. */
  function resolvePrompt(replace: boolean) {
    if (!prompt) return;
    apply(prompt.file, prompt.parsed, prompt.review, replace ? [] : prompt.conflicts);
    setPrompt(null);
  }

  /** A warning goes once its field is edited. */
  function clearWarning(name: InvoiceField) {
    setReview((current) =>
      current?.warnings[name] ? { ...current, warnings: { ...current.warnings, [name]: undefined } } : current,
    );
  }

  function forget() {
    setReview(null);
    setProblem(null);
  }

  return { reading, problem, review, prompt, chooseFile, resolvePrompt, clearWarning, forget };
}
