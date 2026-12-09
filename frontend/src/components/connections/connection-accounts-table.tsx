import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/api";
import { formatMask, formatMoney } from "@/lib/format";
import { useBusinessCurrency } from "@/queries/businesses";

type Account = Schemas["AccountResponse"];

/** The API's balance as written, with a real minus when the API sends a negative one. */
function Balance({ account, businessCurrency }: { account: Account; businessCurrency: string }) {
  const value = account.current_balance;
  if (value === null) return <>—</>;
  const negative = value.startsWith("-");
  return (
    <>
      {negative && "−"}
      {formatMoney(value, account.currency, { unsigned: true, businessCurrency })}
    </>
  );
}

// SPEC-CONNECTIONS → Account table: Account · Type · Current balance, about 2fr / 1.4fr / 1fr.
export function ConnectionAccountsTable({
  businessId,
  accounts,
  caption,
}: {
  businessId: string;
  accounts: Account[];
  caption: string;
}) {
  const businessCurrency = useBusinessCurrency(businessId);
  if (accounts.length === 0) {
    return <p className="border-t border-border px-4 py-3 text-[13px] text-muted-foreground">No accounts.</p>;
  }
  return (
    <Table className="table-fixed">
      <caption className="sr-only">{caption}</caption>
      <colgroup>
        <col className="w-[45%]" />
        <col className="w-[32%]" />
        <col className="w-[23%]" />
      </colgroup>
      <TableHeader className="bg-surface-hover [&_tr]:border-t">
        <TableRow className="h-9 hover:bg-transparent">
          <TableHead scope="col" className="py-0">
            Account
          </TableHead>
          <TableHead scope="col" className="py-0">
            Type
          </TableHead>
          <TableHead scope="col" className="py-0 text-right">
            Current balance
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {accounts.map((account) => (
          <TableRow key={account.id} className="h-14 hover:bg-transparent">
            <TableCell className="h-14 truncate">
              <span className="block truncate font-medium">{account.name}</span>
              {account.mask && (
                <span className="block font-mono text-xs/4 text-muted-foreground">{formatMask(account.mask)}</span>
              )}
            </TableCell>
            <TableCell className="truncate capitalize">{account.type}</TableCell>
            <TableCell className="text-right font-medium tabular-nums">
              <Balance account={account} businessCurrency={businessCurrency} />
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
