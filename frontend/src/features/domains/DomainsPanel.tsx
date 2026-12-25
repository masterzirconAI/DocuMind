import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Copy, Globe2, Hourglass, Plus, RefreshCw, ShieldCheck, Trash2, UserPlus, Users } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { Badge, Button, Input } from "@/components/ui/primitives";
import { cn, formatDateTime } from "@/utils/format";
import { t } from "@/i18n";
import { confirm } from "@/components/ui/confirm";

type Domain = { id: string; domain: string; status: "pending" | "verified"; verified_at: string | null; verified_by: string | null;
                accounts: number; members: number; txt_name: string; txt_value: string };
type Person = { id: string; email: string; full_name: string; is_active: boolean; last_login_at: string | null; member: boolean; status: string | null };

const ERRORS: Record<string, string> = {
  public_domain: "Les domaines de messagerie publics (gmail.com, outlook.fr…) ne peuvent pas être réservés.",
  invalid_domain: "Saisissez un domaine comme entreprise.fr.",
  domain_taken: "Ce domaine est déjà enregistré.",
  txt_not_found: "L'enregistrement TXT n'est pas encore visible. Les changements DNS peuvent prendre jusqu'à quelques heures.",
};

/** Authorised e-mail domains. mode="tenant": the admin claims and proves ownership by DNS.
 *  mode="pilot": the platform adds domains already verified and approves the admin's pending ones. */
export function DomainsPanel({ mode, tenantId, canManage }: { mode: "tenant" | "pilot"; tenantId?: string; canManage: boolean }) {
  const qc = useQueryClient();
  const base = mode === "pilot" ? `/platform/tenants/${tenantId}/domains` : "/tenant/domains";
  const key = ["domains", mode, tenantId ?? "me"];
  const { data: domains = [], isLoading } = useQuery({ queryKey: key, queryFn: () => api<Domain[]>(base) });
  const [value, setValue] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try { await fn(); toast.success(t(ok)); await qc.invalidateQueries({ queryKey: key }); }
    catch (e) { const code = (e as { code?: string }).code ?? ""; toast.error(t(ERRORS[code] ?? (e as Error).message)); }
    finally { setBusy(false); }
  };
  const add = () => run(() => api(base, { method: "POST", body: { domain: value } }), mode === "pilot" ? "Domaine ajouté et vérifié" : "Domaine ajouté : il reste à le vérifier")
    .then(() => setValue(""));

  return (
    <div className="space-y-4" data-testid="domains-panel">
      <div className="flex items-start gap-3 rounded-xl border bg-gradient-to-br from-sky-50 to-indigo-50/60 p-4 dark:from-sky-950/30 dark:to-indigo-950/20">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-white text-sky-600 shadow-sm dark:bg-sky-900/40"><Globe2 className="size-5" /></span>
        <div className="text-sm">
          <div className="font-semibold">{t("Domaines autorisés")}</div>
          <p className="mt-0.5 text-muted-foreground">
            {t("Les personnes dont l'adresse e-mail appartient à un domaine vérifié sont gérées par cette organisation uniquement : une autre organisation ne peut pas les ajouter, et l'administrateur peut rattacher, modifier ou réinitialiser leurs comptes.")}
          </p>
        </div>
      </div>

      {canManage && (
        <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); if (value.trim()) void add(); }}>
          <Input value={value} onChange={(e) => setValue(e.target.value)} placeholder={t("entreprise.fr")} aria-label={t("Domaine")} className="max-w-xs" />
          <Button type="submit" loading={busy} disabled={!value.trim()}><Plus className="size-4" /> {t("Ajouter le domaine")}</Button>
        </form>
      )}

      {isLoading ? null : domains.length === 0 ? (
        <div className="rounded-xl border border-dashed p-8 text-center text-sm text-muted-foreground">
          {t("Aucun domaine pour l'instant. Ajoutez celui de vos adresses professionnelles, par exemple entreprise.fr.")}
        </div>
      ) : (
        <ul className="space-y-3">
          {domains.map((d) => (
            <li key={d.id} className="overflow-hidden rounded-xl border bg-card shadow-sm">
              <div className="flex flex-wrap items-center gap-3 p-4">
                <span className={cn("flex size-9 items-center justify-center rounded-lg", d.status === "verified" ? "bg-emerald-500/10 text-emerald-600" : "bg-amber-500/10 text-amber-600")}>
                  {d.status === "verified" ? <ShieldCheck className="size-5" /> : <Hourglass className="size-5" />}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-[15px] font-semibold">{d.domain}</span>
                    {d.status === "verified"
                      ? <Badge tone="green">{d.verified_by === "platform" ? t("Vérifié par la plateforme") : t("Vérifié par DNS")}</Badge>
                      : <Badge tone="amber">{t("En attente de vérification")}</Badge>}
                  </div>
                  <div className="mt-0.5 flex flex-wrap gap-x-3 text-xs text-muted-foreground">
                    <span className="inline-flex items-center gap-1"><Users className="size-3.5" /> {d.members} {t("membre(s)")} · {d.accounts} {t("compte(s) du domaine")}</span>
                    {d.verified_at && <span>{t("depuis le")} {formatDateTime(d.verified_at)}</span>}
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {d.status === "verified" && (
                    <Button size="sm" variant="outline" onClick={() => setOpen(open === d.id ? null : d.id)}>
                      <Users className="size-4" /> {open === d.id ? t("Masquer") : t("Personnes")}
                    </Button>
                  )}
                  {d.status === "pending" && mode === "tenant" && canManage && (
                    <Button size="sm" loading={busy} onClick={() => run(() => api(`${base}/${d.id}/verify`, { method: "POST" }), "Domaine vérifié")}>
                      <RefreshCw className="size-4" /> {t("Vérifier maintenant")}
                    </Button>
                  )}
                  {d.status === "pending" && mode === "pilot" && canManage && (
                    <Button size="sm" loading={busy} onClick={() => run(() => api(`${base}/${d.id}/approve`, { method: "POST" }), "Domaine approuvé")}>
                      <CheckCircle2 className="size-4" /> {t("Approuver")}
                    </Button>
                  )}
                  {canManage && (
                    <Button size="sm" variant="ghost" aria-label={t("Retirer le domaine")}
                            onClick={async () => (await confirm(t("Retirer ce domaine ? Ses personnes restent membres, mais d'autres organisations pourront de nouveau les ajouter."))) &&
                              run(() => api(`${base}/${d.id}`, { method: "DELETE" }), "Domaine retiré")}>
                      <Trash2 className="size-4 text-destructive" />
                    </Button>
                  )}
                </div>
              </div>
              {d.status === "pending" && (
                <div className="border-t bg-muted/30 px-4 py-3 text-[13px]">
                  <p className="text-muted-foreground">
                    {mode === "tenant"
                      ? t("Ajoutez cet enregistrement TXT dans la zone DNS du domaine, puis cliquez sur « Vérifier maintenant ». La plateforme peut aussi l'approuver.")
                      : t("L'administrateur doit publier cet enregistrement TXT, ou vous pouvez approuver le domaine après avoir confirmé qu'il lui appartient.")}
                  </p>
                  <div className="mt-2 grid gap-2 sm:grid-cols-[auto_1fr]">
                    <span className="text-xs font-medium text-muted-foreground sm:pt-1.5">{t("Nom")}</span>
                    <code className="rounded-md border bg-background px-2 py-1 font-mono text-xs">{d.txt_name}</code>
                    <span className="text-xs font-medium text-muted-foreground sm:pt-1.5">{t("Valeur")}</span>
                    <div className="flex items-center gap-1.5">
                      <code className="min-w-0 flex-1 truncate rounded-md border bg-background px-2 py-1 font-mono text-xs">{d.txt_value}</code>
                      <Button size="sm" variant="ghost" aria-label={t("Copier")} onClick={() => { void navigator.clipboard?.writeText(d.txt_value); toast.success(t("Copié")); }}>
                        <Copy className="size-4" />
                      </Button>
                    </div>
                  </div>
                </div>
              )}
              {open === d.id && <People base={`${base}/${d.id}`} canAttach={mode === "tenant" && canManage} onChange={() => qc.invalidateQueries({ queryKey: key })} />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function People({ base, canAttach, onChange }: { base: string; canAttach: boolean; onChange: () => void }) {
  const qc = useQueryClient();
  const { data = [], isLoading } = useQuery({ queryKey: ["domain-people", base], queryFn: () => api<Person[]>(`${base}/people`) });
  const attach = (p: Person) => act(() => api(`${base}/people/${p.id}/attach`, { method: "POST" }), { qc, keys: [["domain-people", base], ["members"]], ok: t("Ajouté à l'organisation") })
    .then(onChange);
  if (isLoading) return null;
  return (
    <div className="border-t">
      {data.length === 0 ? <p className="px-4 py-4 text-sm text-muted-foreground">{t("Aucun compte avec ce domaine pour l'instant.")}</p> : (
        <table className="w-full text-sm">
          <tbody className="divide-y">
            {data.map((p) => (
              <tr key={p.id}>
                <td className="px-4 py-2.5"><div className="font-medium">{p.full_name}</div><div className="text-xs text-muted-foreground">{p.email}</div></td>
                <td className="px-4 py-2.5 text-xs text-muted-foreground">{p.last_login_at ? formatDateTime(p.last_login_at) : t("Jamais connecté")}</td>
                <td className="px-4 py-2.5 text-right">
                  {p.member ? <Badge tone="green">{t("Membre")}</Badge> : canAttach
                    ? <Button size="sm" variant="outline" onClick={() => attach(p)}><UserPlus className="size-4" /> {t("Rattacher")}</Button>
                    : <Badge tone="neutral">{t("Hors organisation")}</Badge>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
