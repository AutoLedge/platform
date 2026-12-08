// Files kept in the browser until they are saved with an invoice (SPEC-N23 §6). In memory only:
// never written to storage, never logged. Keyed by "new" (the new-invoice sheet) or an invoice id,
// so a file survives a move between routes: the row menu's Replace opening the edit sheet, or a
// new invoice whose upload failed turning into its edit sheet.
import { useSyncExternalStore } from "react";

export type PendingKind =
  | "import" // read into the new-invoice form; attached when it is saved
  | "replace" // chosen to replace (or add) an invoice's file; uploaded with Save changes
  | "incoming" // picked from the row menu's Replace; the edit sheet reads it when it opens
  | "attach-failed"; // the invoice was saved but this upload failed; Retry sends it again

export type PendingFile = { file: File; kind: PendingKind };

const files = new Map<string, PendingFile>();
const listeners = new Set<() => void>();

function emit() {
  for (const listener of listeners) listener();
}

export function setPendingFile(key: string, pending: PendingFile | undefined) {
  if (pending) files.set(key, pending);
  else files.delete(key);
  emit();
}

export function getPendingFile(key: string) {
  return files.get(key);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function usePendingFile(key: string) {
  return useSyncExternalStore(subscribe, () => files.get(key));
}
