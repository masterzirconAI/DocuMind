import { useSyncExternalStore } from "react";
import { AlertTriangle, HelpCircle } from "lucide-react";
import { Button } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

type Request = { message: string; description?: string; confirmLabel?: string; destructive: boolean; resolve: (ok: boolean) => void };
let current: Request | null = null;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

/** Styled replacement for window.confirm: `if (await confirm("Supprimer ce webhook ?")) …` */
export function confirm(message: string, opts: { description?: string; confirmLabel?: string; destructive?: boolean } = {}): Promise<boolean> {
  current?.resolve(false);
  return new Promise((resolve) => {
    current = { message, description: opts.description, confirmLabel: opts.confirmLabel,
                destructive: opts.destructive ?? /supprim|retir|annul|révoq|détrui|dissoc|réinitialis/i.test(message), resolve };
    emit();
  });
}

function close(ok: boolean) {
  const r = current;
  current = null;
  emit();
  r?.resolve(ok);
}

/** Mounted once at the root of the app. */
export function ConfirmHost() {
  const req = useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l); }, () => current);
  if (!req) return null;
  const Icon = req.destructive ? AlertTriangle : HelpCircle;
  return (
    <Dialog open onOpenChange={(o) => !o && close(false)} size="sm" title="Confirmation"
            footer={<><Button variant="outline" onClick={() => close(false)}>Annuler</Button>
              <Button autoFocus variant={req.destructive ? "destructive" : "default"} onClick={() => close(true)}>{req.confirmLabel ?? (req.destructive ? "Confirmer" : "Continuer")}</Button></>}>
      <div className="flex gap-3">
        <span className={req.destructive ? "flex size-10 shrink-0 items-center justify-center rounded-full bg-destructive/10 text-destructive" : "flex size-10 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary"}>
          <Icon className="size-5" />
        </span>
        <div className="space-y-1 pt-0.5"><p className="text-sm font-medium">{req.message}</p>{req.description && <p className="text-sm text-muted-foreground">{req.description}</p>}</div>
      </div>
    </Dialog>
  );
}
