import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Laptop, LogOut, Smartphone } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { Badge, Button } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import type { Member } from "@/types/api";
import { cn, formatDateTime } from "@/utils/format";
import { ModuleIcon } from "@/components/ui/moduleIcons";

type SessionRow = { id: string; created_at: string; expires_at: string; ip_address: string | null; user_agent: string | null };
type Seat = { module: string; label: string; purchased: number; assigned: number };

function device(ua: string | null): { label: string; mobile: boolean } {
  if (!ua) return { label: "Appareil inconnu", mobile: false };
  const mobile = /Mobile|Android|iPhone|iPad/i.test(ua);
  const browser = /Edg\//.test(ua) ? "Edge" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : "Navigateur";
  const os = /Windows/.test(ua) ? "Windows" : /Mac OS X/.test(ua) ? "macOS" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Linux/.test(ua) ? "Linux" : "";
  return { label: `${browser}${os ? ` · ${os}` : ""}`, mobile };
}

/** Open sessions of a member in this organisation: close one, or all ("déconnecter partout"). */
export function SessionsDialog({ member, onClose }: { member: Member; onClose: () => void }) {
  const qc = useQueryClient();
  const key = ["member-sessions", member.user.id];
  const { data = [], isLoading } = useQuery({ queryKey: key, queryFn: () => api<SessionRow[]>(`/users/${member.user.id}/sessions`) });
  const close = async (id?: string) => {
    try {
      await api(`/users/${member.user.id}/sessions${id ? `/${id}` : ""}`, { method: "DELETE" });
      toast.success(id ? "Session fermée" : "Toutes les sessions sont fermées");
      await qc.invalidateQueries({ queryKey: key });
      void qc.invalidateQueries({ queryKey: ["members"] });
    } catch (e) { toast.error((e as Error).message); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} size="lg" title={`Sessions de ${member.user.full_name}`}
            description="Connexions ouvertes dans votre organisation. Fermer une session oblige à se reconnecter sur cet appareil."
            footer={<><Button variant="outline" onClick={onClose}>Fermer</Button>
              <Button variant="destructive" disabled={!data.length} onClick={() => close()}><LogOut className="size-4" /> Déconnecter partout</Button></>}>
      {isLoading ? null : !data.length ? <p className="py-6 text-center text-sm text-muted-foreground">Aucune session ouverte.</p> : (
        <ul className="divide-y rounded-xl border">
          {data.map((s) => {
            const d = device(s.user_agent);
            const Icon = d.mobile ? Smartphone : Laptop;
            return (
              <li key={s.id} className="flex items-center gap-3 px-4 py-3">
                <span className="flex size-9 items-center justify-center rounded-lg bg-primary/10 text-primary"><Icon className="size-4" /></span>
                <div className="min-w-0 flex-1 text-sm"><div className="font-medium">{d.label}</div>
                  <div className="text-xs text-muted-foreground">Ouverte le {formatDateTime(s.created_at)}{s.ip_address ? ` · ${s.ip_address}` : ""} · expire le {formatDateTime(s.expires_at)}</div></div>
                <Button size="sm" variant="outline" onClick={() => close(s.id)}>Fermer</Button>
              </li>
            );
          })}
        </ul>
      )}
    </Dialog>
  );
}

/** Per-user module licences (modules sold per user), bounded by the seats the organisation bought. */
export function LicencesDialog({ member, onClose }: { member: Member; onClose: () => void }) {
  const qc = useQueryClient();
  const { data: seats = [], isLoading } = useQuery({ queryKey: ["licence-seats"], queryFn: () => api<Seat[]>("/licences/seats") });
  const [chosen, setChosen] = useState<string[]>(member.licences ?? []);
  const [busy, setBusy] = useState(false);
  useEffect(() => setChosen(member.licences ?? []), [member]);
  const save = async () => {
    setBusy(true);
    try {
      await api(`/users/${member.user.id}/licences`, { method: "PUT", body: { modules: chosen } });
      toast.success("Licences enregistrées");
      void qc.invalidateQueries({ queryKey: ["members"] });
      void qc.invalidateQueries({ queryKey: ["licence-seats"] });
      onClose();
    } catch (e) {
      toast.error((e as { code?: string }).code === "no_seat_left" ? "Plus aucune licence disponible pour ce module : demandez-en d'autres (page Licences)." : (e as Error).message);
    } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Licences de ${member.user.full_name}`}
            description="Les modules vendus « par utilisateur » ne sont accessibles qu'aux personnes qui ont une licence, dès que l'organisation en a acheté."
            footer={<><Button variant="outline" onClick={onClose}>Annuler</Button><Button loading={busy} onClick={save}>Enregistrer</Button></>}>
      {isLoading ? null : !seats.length ? (
        <p className="py-4 text-sm text-muted-foreground">Aucun module de votre organisation n'est vendu par utilisateur : tous les membres y ont accès. Les licences utilisateurs (nombre de comptes) se gèrent dans la page « Licences ».</p>
      ) : (
        <ul className="space-y-2">
          {seats.map((s) => {
            const on = chosen.includes(s.module);
            const had = (member.licences ?? []).includes(s.module);
            // Seats left if this person's current choice were saved.
            const free = s.purchased - s.assigned + (had ? 1 : 0) - (on ? 1 : 0);
            const disabled = !on && free <= 0;
            return (
              <li key={s.module}>
                <label className={cn("flex cursor-pointer items-center gap-3 rounded-xl border p-3 transition", on ? "border-primary/40 bg-primary/[0.04]" : "hover:bg-muted/40", disabled && "cursor-not-allowed opacity-60")}>
                  <input type="checkbox" checked={on} disabled={disabled} className="size-4 accent-[hsl(var(--primary))]"
                         onChange={() => setChosen(on ? chosen.filter((m) => m !== s.module) : [...chosen, s.module])} />
                  <ModuleIcon code={s.module} />
                  <span className="min-w-0 flex-1 text-sm font-medium">{s.label}</span>
                  <Badge tone={free > 0 ? "green" : "amber"}>{Math.max(free, 0)} / {s.purchased} disponible(s)</Badge>
                </label>
              </li>
            );
          })}
        </ul>
      )}
    </Dialog>
  );
}
