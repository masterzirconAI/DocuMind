/** Friendly error page for the router; after a new deployment, reloads once to fetch the new files. */
import { useEffect } from "react";
import { useRouteError } from "react-router-dom";
import { RefreshCw } from "lucide-react";

const RELOAD_KEY = "dm.reloaded-for-update";

export function isStaleChunk(err: unknown): boolean {
  const msg = err instanceof Error ? err.message : String((err as { message?: string })?.message ?? err ?? "");
  return /dynamically imported module|Importing a module script failed|Loading chunk|error loading dynamically imported/i.test(msg);
}

/** Reload the page once (per 30 s) so the browser picks up the newly deployed version. */
export function reloadForUpdate(): boolean {
  try {
    const last = Number(sessionStorage.getItem(RELOAD_KEY) || 0);
    if (Date.now() - last < 30_000) return false;
    sessionStorage.setItem(RELOAD_KEY, String(Date.now()));
  } catch { /* private mode: reload anyway */ }
  window.location.reload();
  return true;
}

export function RouteError() {
  const err = useRouteError();
  const stale = isStaleChunk(err);
  useEffect(() => { if (stale) reloadForUpdate(); }, [stale]);
  return (
    <div className="grid min-h-screen place-items-center bg-background p-6">
      <div className="max-w-md space-y-4 text-center">
        <img src="/brand/filewit-mark-128.png" alt="" className="mx-auto size-16" />
        <h1 className="text-lg font-semibold">{stale ? "Une nouvelle version de Filewit AI est disponible" : "Cette page n'a pas pu s'afficher"}</h1>
        <p className="text-sm text-muted-foreground">
          {stale ? "La page se recharge pour utiliser la dernière version." : "Rechargez la page. Si le problème continue, signalez-le au support depuis le bouton d'aide."}
        </p>
        <div className="flex justify-center gap-2">
          <button type="button" onClick={() => window.location.reload()}
                  className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90">
            <RefreshCw className="size-4" /> Recharger
          </button>
          <a href="/" className="rounded-lg border px-4 py-2 text-sm hover:bg-muted">Accueil</a>
        </div>
      </div>
    </div>
  );
}
