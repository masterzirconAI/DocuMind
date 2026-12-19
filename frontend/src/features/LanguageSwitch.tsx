import { Languages } from "lucide-react";
import { lang, setLang, t } from "@/i18n";
import { cn } from "@/utils/format";

/** FR / EN toggle. Changing the language reloads the page so every label and date format follows. */
export function LanguageSwitch({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center rounded-md border p-0.5 text-[11px] font-medium", className)} role="group" aria-label={t("Langue de l'interface")}>
      <Languages className="mx-1 size-3.5 text-muted-foreground" aria-hidden />
      {(["fr", "en"] as const).map((l) => (
        <button key={l} type="button" onClick={() => setLang(l)} aria-pressed={lang === l} data-testid={`lang-${l}`}
                className={cn("rounded px-1.5 py-0.5 uppercase", lang === l ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground")}>
          {l}
        </button>
      ))}
    </div>
  );
}
