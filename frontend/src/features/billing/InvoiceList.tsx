import { Download } from "lucide-react";
import { downloadFile } from "@/api/client";
import { euros } from "@/lib/act";
import { formatDate } from "@/utils/format";
import { Badge, Button } from "@/components/ui/primitives";

export interface InvoiceT {
  id: string; number: string; tenant: string | null; tenant_id: string; issued_on: string; due_on: string; status: "issued" | "paid" | "cancelled";
  currency: string; subtotal_cents: number; vat_rate: number; vat_cents: number; total_cents: number; paid_on: string | null; overdue: boolean;
}

export function InvoiceList({ invoices, pdfBase, showTenant = false, actions }: {
  invoices: InvoiceT[]; pdfBase: string; showTenant?: boolean; actions?: (i: InvoiceT) => React.ReactNode;
}) {
  if (!invoices.length) return <p className="px-5 py-6 text-sm text-muted-foreground">Aucune facture.</p>;
  return (
    <table className="w-full text-sm">
      <thead className="border-b bg-muted/40 text-xs text-muted-foreground"><tr>
        <th className="px-4 py-2 text-left font-medium">N°</th>{showTenant && <th className="px-4 py-2 text-left font-medium">Organisation</th>}
        <th className="px-4 py-2 text-left font-medium">Date</th><th className="px-4 py-2 text-left font-medium">Échéance</th>
        <th className="px-4 py-2 text-right font-medium">Total TTC</th><th className="px-4 py-2 text-left font-medium">Statut</th><th /></tr></thead>
      <tbody className="divide-y">{invoices.map((i) => (
        <tr key={i.id}>
          <td className="px-4 py-2 font-mono text-xs">{i.number}</td>{showTenant && <td className="px-4 py-2">{i.tenant}</td>}
          <td className="px-4 py-2">{formatDate(i.issued_on)}</td><td className="px-4 py-2">{formatDate(i.due_on)}</td>
          <td className="px-4 py-2 text-right font-medium tabular-nums">{euros(i.total_cents, i.currency)}</td>
          <td className="px-4 py-2">
            <Badge tone={i.status === "paid" ? "green" : i.status === "cancelled" ? "neutral" : i.overdue ? "red" : "amber"}>
              {i.status === "paid" ? `Payée${i.paid_on ? ` le ${formatDate(i.paid_on)}` : ""}` : i.status === "cancelled" ? "Annulée" : i.overdue ? "En retard" : "À payer"}
            </Badge>
          </td>
          <td className="px-4 py-2 text-right whitespace-nowrap">
            {actions?.(i)}
            <Button size="sm" variant="ghost" onClick={() => downloadFile(`${pdfBase}/${i.id}/pdf`, `facture-${i.number}.pdf`)}><Download /> PDF</Button>
          </td>
        </tr>))}</tbody>
    </table>
  );
}
