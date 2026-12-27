import { useState } from "react";
import { Plus, X } from "lucide-react";
import { useGroups, useMembers, useRoles } from "@/hooks/queries";
import { Button, Select } from "@/components/ui/primitives";

export type Audience = { kind: "user" | "role" | "group" | "tenant"; id: string };

/** Pick users, roles and security groups (optionally "the whole organisation"). */
export function AudiencePicker({ value, onChange, allowTenant = false }: { value: Audience[]; onChange: (v: Audience[]) => void; allowTenant?: boolean }) {
  const { data: members = [] } = useMembers();
  const { data: roles = [] } = useRoles();
  const { data: groups = [] } = useGroups();
  const [kind, setKind] = useState<Audience["kind"]>("user");
  const [id, setId] = useState("");
  const label = (a: Audience) =>
    a.kind === "tenant" ? "Toute l'organisation"
      : a.kind === "user" ? members.find((m) => m.user.id === a.id)?.user.full_name ?? "Utilisateur"
      : a.kind === "role" ? `Rôle · ${roles.find((r) => r.id === a.id)?.name ?? (a as { code?: string }).code ?? ""}`
      : `Groupe · ${groups.find((g) => g.id === a.id)?.name ?? (a as { code?: string }).code ?? ""}`;
  const options = kind === "user" ? members.map((m) => [m.user.id, m.user.full_name] as const)
    : kind === "role" ? roles.map((r) => [r.id, r.name] as const)
    : kind === "group" ? groups.map((g) => [g.id, g.name] as const) : [];
  const add = () => {
    const next: Audience = kind === "tenant" ? { kind, id: "*" } : { kind, id };
    if (kind !== "tenant" && !id) return;
    if (!value.some((a) => a.kind === next.kind && a.id === next.id)) onChange(kind === "tenant" ? [next] : [...value.filter((a) => a.kind !== "tenant"), next]);
    setId("");
  };
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1.5">
        {value.map((a) => (
          <span key={`${a.kind}-${a.id}`} className="inline-flex items-center gap-1 rounded-full bg-accent px-2.5 py-1 text-xs text-accent-foreground">
            {label(a)}
            <button onClick={() => onChange(value.filter((x) => x !== a))} aria-label="Retirer"><X className="size-3" /></button>
          </span>
        ))}
        {value.length === 0 && <span className="text-xs text-muted-foreground">Personne pour l'instant.</span>}
      </div>
      <div className="flex gap-2">
        <Select value={kind} onChange={(e) => { setKind(e.target.value as Audience["kind"]); setId(""); }} className="w-40">
          <option value="user">Utilisateur</option><option value="role">Rôle</option><option value="group">Groupe de sécurité</option>
          {allowTenant && <option value="tenant">Toute l'organisation</option>}
        </Select>
        {kind !== "tenant" && (
          <Select value={id} onChange={(e) => setId(e.target.value)} className="flex-1">
            <option value="">Choisir…</option>
            {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </Select>
        )}
        <Button variant="outline" onClick={add} disabled={kind !== "tenant" && !id}><Plus /> Ajouter</Button>
      </div>
    </div>
  );
}
