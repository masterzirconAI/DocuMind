import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, CircleX, Hourglass, Smartphone } from "lucide-react";
import { api, ApiError } from "@/api/client";
import { Button } from "@/components/ui/primitives";
import { t } from "@/i18n";
import type { ApprovalState, Session } from "@/types/api";

const POLL_MS = 2000;

/**
 * The person has the mobile app: the sign-in waits for their decision on the phone. An httpOnly cookie ties the
 * request to this browser; the page only reads its state, then exchanges the approval for a session.
 */
export function ApprovalWait({ initial, onSession, onBack }: {
  initial?: ApprovalState; onSession: (s: Session) => void; onBack: () => void;
}) {
  const [state, setState] = useState<ApprovalState | null>(initial ?? null);
  const [left, setLeft] = useState(initial?.expires_in ?? 0);
  const done = useRef(false);
  const session = useRef(onSession);
  useEffect(() => { session.current = onSession; });

  const poll = useCallback(async () => {
    if (done.current) return;
    try {
      const s = await api<ApprovalState>("/auth/approval", {}, false);
      if (done.current) return;
      setState(s);
      setLeft(s.expires_in);
      if (s.status === "pending") return;
      done.current = true;
      if (s.status === "approved") session.current(await api<Session>("/auth/approval/complete", { method: "POST" }, false));
    } catch (e) {
      // A network hiccup: the next poll tries again. A definite refusal: say so.
      if (e instanceof ApiError && [401, 403, 409].includes(e.status)) {
        done.current = true;
        setState((s) => ({ number: s?.number ?? 0, expires_in: 0, status: e.code === "approval_denied" ? "denied" : "expired" }));
      } else done.current = false;
    }
  }, []);

  useEffect(() => {
    if (!initial) void poll();
    const timer = setInterval(() => void poll(), POLL_MS);
    const clock = setInterval(() => setLeft((v) => Math.max(0, v - 1)), 1000);
    return () => { clearInterval(timer); clearInterval(clock); };
  }, [initial, poll]);

  const closed = state && !["pending", "approved"].includes(state.status);
  return (
    <div className="space-y-5 text-center" data-testid="approval-wait">
      <button type="button" className="flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground" onClick={onBack}>
        <ArrowLeft className="size-4" /> {t("Retour à la connexion")}
      </button>
      {closed ? (
        <div className="space-y-3" role="alert">
          <span className="mx-auto flex size-12 items-center justify-center rounded-full bg-destructive/10 text-destructive">
            {state.status === "denied" ? <CircleX className="size-6" /> : <Hourglass className="size-6" />}
          </span>
          <h2 className="text-xl font-semibold tracking-tight">{state.status === "denied" ? t("Connexion refusée") : t("La demande a expiré")}</h2>
          <p className="text-sm text-muted-foreground">
            {state.status === "denied"
              ? t("Cette connexion a été refusée depuis l'application mobile.")
              : t("Personne n'a validé la connexion à temps. Recommencez, puis ouvrez l'application Doctasens AI.")}
          </p>
          <Button type="button" className="h-11 w-full rounded-xl" onClick={onBack}>{t("Réessayer")}</Button>
        </div>
      ) : (
        <>
          <span className="mx-auto flex size-12 items-center justify-center rounded-full bg-primary/10 text-primary"><Smartphone className="size-6" /></span>
          <div>
            <h2 className="text-xl font-semibold tracking-tight">{t("Validez sur votre téléphone")}</h2>
            <p className="mt-1 text-sm text-muted-foreground">{t("Ouvrez l'application Doctasens AI et choisissez ce nombre :")}</p>
          </div>
          <div className="mx-auto w-fit rounded-2xl border bg-muted/50 px-8 py-4 text-5xl font-bold tabular-nums tracking-wider" data-testid="approval-number" aria-live="polite">
            {state?.number ?? "··"}
          </div>
          <p className="text-sm text-muted-foreground" role="timer">{t("Encore {n} s", { n: left })}</p>
          <p className="text-xs text-muted-foreground">{t("Téléphone perdu ou remplacé ? Votre administrateur peut le dissocier.")}</p>
        </>
      )}
    </div>
  );
}
