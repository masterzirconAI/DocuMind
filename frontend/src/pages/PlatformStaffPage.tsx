import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2, UserCog } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { useSessionStore } from "@/stores/session";
import { timeAgo } from "@/utils/format";
import { Badge, Button, Card, Field, Input, PageHeader, Select } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { confirm } from "@/components/ui/confirm";

type Staff = { id: string; email: string; full_name: string; platform_role: string; is_active: boolean; has_password: boolean; last_login_at: string | null };
const HINTS: Record<string, string> = {
  super_admin: "Tous les droits plateforme : tenants, licences, prix, connecteurs, équipe.",
  support_admin: "Files de tickets de toutes les organisations ayant activé le support, consultation tracée de leur contenu.",
  auditor: "Lecture seule de la plateforme et des journaux.",
};

/** Platform team: Pilot administrators, support group and auditors. */
export default function PlatformStaffPage() {
  const qc = useQueryClient();
  const me = useSessionStore((s) => s.session?.user.id);
  const admin = (useSessionStore((s) => s.session?.platform_capabilities) ?? []).includes("platform:administer");
  const { data } = useQuery({ queryKey: ["platform-staff"], queryFn: () => api<{ roles: Record<string, string>; members: Staff[] }>("/platform/staff") });
  const [form, setForm] = useState<{ email: string; full_name: string; platform_role: string } | null>(null);
  const [link, setLink] = useState<string | null>(null);
  const keys = [["platform-staff"]];
  const add = () => form && act(() => api<{ invitation_link?: string | null; invitation_status?: string }>("/platform/staff", { method: "POST", body: form }), { qc, keys })
    .then((r) => { if (!r) return; setForm(null); if (r.invitation_link) setLink(r.invitation_link); else toast.success(r.invitation_status === "sent" ? "Invitation envoyée" : "Membre ajouté"); });
  return (
    <div>
      <PageHeader title="Équipe plateforme" description="Administrateurs Pilote, groupe support et auditeurs."
                  actions={admin && <Button onClick={() => setForm({ email: "", full_name: "", platform_role: "support_admin" })}><Plus /> Ajouter</Button>} />
      <Card className="divide-y">
        {(data?.members ?? []).map((m) => (
          <div key={m.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm">
            <UserCog className="size-4 text-muted-foreground" />
            <div className="min-w-0 flex-1"><div className="font-medium">{m.full_name} <span className="font-normal text-muted-foreground">{m.email}</span></div>
              <div className="text-xs text-muted-foreground">{m.has_password ? (m.last_login_at ? `connecté ${timeAgo(m.last_login_at)}` : "jamais connecté") : "invitation en attente"}</div></div>
            {admin && m.id !== me ? (
              <Select className="h-8 w-48" value={m.platform_role} onChange={(e) => act(() => api(`/platform/staff/${m.id}`, { method: "PUT", body: { platform_role: e.target.value } }), { ok: "Rôle mis à jour (reconnexion nécessaire)", qc, keys })}>
                {Object.entries(data?.roles ?? {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </Select>
            ) : <Badge tone="blue">{data?.roles[m.platform_role] ?? m.platform_role}</Badge>}
            {admin && m.id !== me && <Button size="icon" variant="ghost" aria-label="Retirer" onClick={async () => (await confirm(`Retirer ${m.full_name} de l'équipe plateforme ?`)) &&
              act(() => api(`/platform/staff/${m.id}`, { method: "DELETE" }), { ok: "Retiré de l'équipe", qc, keys })}><Trash2 /></Button>}
          </div>))}
      </Card>
      <Dialog open={!!form} onOpenChange={(o) => !o && setForm(null)} title="Ajouter un membre de l'équipe plateforme"
              footer={<><Button variant="outline" onClick={() => setForm(null)}>Annuler</Button><Button onClick={add} disabled={!form?.email.includes("@") || !form?.full_name.trim()}>Ajouter</Button></>}>
        {form && <div className="space-y-3">
          <Field label="Nom complet"><Input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
          <Field label="E-mail"><Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
          <Field label="Rôle" hint={HINTS[form.platform_role]}><Select value={form.platform_role} onChange={(e) => setForm({ ...form, platform_role: e.target.value })}>
            {Object.entries(data?.roles ?? {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
          <p className="text-xs text-muted-foreground">Une invitation lui permet de choisir son mot de passe (e-mail si configuré, sinon un lien à transmettre).</p>
        </div>}
      </Dialog>
      <Dialog open={!!link} onOpenChange={(o) => !o && setLink(null)} title="Lien d'invitation" description="E-mail non configuré : transmettez ce lien (valable 7 jours, usage unique).">
        <div className="flex gap-2"><code className="flex-1 break-all rounded-md bg-muted p-3 text-xs">{link}</code>
          <Button variant="outline" onClick={() => { navigator.clipboard.writeText(link ?? ""); toast.success("Copié"); }}>Copier</Button></div>
      </Dialog>
    </div>
  );
}
