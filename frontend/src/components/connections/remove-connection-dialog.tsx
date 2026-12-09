import { useRef, useState } from "react";
import { useFetcher } from "react-router";
import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import type { PlaidActionResult, PlaidIntent } from "@/routes/connections/plaid-actions";

/** Remove (owners only): confirms, then posts the same "remove" intent to the page's action. */
export function RemoveConnectionDialog({ itemId, bankName }: { itemId: string; bankName: string }) {
  const [open, setOpen] = useState(false);
  // A new fetcher key on every open, so an earlier error doesn't linger.
  const [openCount, setOpenCount] = useState(0);
  const remove = useFetcher<PlaidActionResult>({ key: `remove-connection-${itemId}-${openCount}` });
  const cancel = useRef<HTMLButtonElement>(null);
  const removing = remove.state !== "idle";
  const result = !removing ? remove.data : undefined;

  // Each answer is handled once: a successful remove closes the dialog.
  const [handled, setHandled] = useState(remove.data);
  if (remove.data !== handled) {
    setHandled(remove.data);
    if (remove.data?.ok) setOpen(false);
  }

  function confirm() {
    const payload: PlaidIntent = { intent: "remove", item_id: itemId };
    remove.submit(payload, { method: "post", encType: "application/json" });
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !removing && setOpen(next)}
    >
      <Button
        variant="outline"
        size="sm"
        className="text-destructive hover:text-destructive"
        onClick={() => {
          setOpenCount((count) => count + 1);
          setOpen(true);
        }}
      >
        <Trash2 aria-hidden />
        Remove
      </Button>
      <DialogContent showCloseButton={false} initialFocus={cancel}>
        <DialogHeader>
          <DialogTitle>Remove {bankName}?</DialogTitle>
          <DialogDescription>
            AutoLedge will stop syncing this bank and revoke its access at Plaid. Its accounts and transactions stay in
            AutoLedge.
          </DialogDescription>
        </DialogHeader>
        {result && !result.ok && (
          <p role="alert" className="text-[13px] font-medium text-destructive">
            {result.error}
          </p>
        )}
        <DialogFooter>
          <DialogClose render={<Button variant="outline" ref={cancel} />} disabled={removing}>
            Cancel
          </DialogClose>
          <Button variant="destructive" onClick={confirm} disabled={removing} aria-busy={removing || undefined}>
            {removing ? "Removing…" : "Remove"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
