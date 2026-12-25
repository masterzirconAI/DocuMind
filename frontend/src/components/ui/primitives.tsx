import { LaunchVictor } from "@/features/victor/LaunchVictor";
import type { VictorContext } from "@/stores/victor";
/** Design-system primitives (shadcn/ui conventions, single source of truth for styling). */
import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { AlertCircle, Check, ChevronDown, Loader2 } from "lucide-react";
import { cn } from "@/utils/format";
import { usePageIcon } from "@/components/ui/pageIcons";

export const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg text-sm font-medium transition-all active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "gradient-brand text-white shadow-glow hover:brightness-110 dark:text-white",
        destructive: "bg-destructive text-destructive-foreground shadow-sm hover:bg-destructive/90",
        outline: "border border-input bg-card shadow-sm hover:border-primary/40 hover:bg-accent/60 hover:text-accent-foreground",
        secondary: "bg-secondary text-secondary-foreground hover:bg-secondary/80",
        ghost: "hover:bg-muted",
        link: "text-primary underline-offset-4 hover:underline",
      },
      size: { default: "h-10 px-4", sm: "h-8 px-3 text-xs", lg: "h-11 px-6 text-[15px]", icon: "h-9 w-9" },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
  loading?: boolean;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild, loading, children, disabled, ...props }, ref) => {
    const Comp = asChild ? Slot : "button";
    return (
      <Comp
        ref={ref}
        className={cn(buttonVariants({ variant, size }), className)}
        disabled={disabled || loading}
        {...props}
      >
        {asChild ? (
          children
        ) : (
          <>
            {loading && <Loader2 className="animate-spin" />}
            {children}
          </>
        )}
      </Comp>
    );
  },
);
Button.displayName = "Button";

type IconType = React.ComponentType<{ className?: string }>;
const FIELD_BASE =
  "flex h-10 w-full rounded-lg border border-input bg-card px-3 py-1 text-sm shadow-sm transition placeholder:text-muted-foreground/70 hover:border-primary/30 focus-visible:border-primary focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/10 disabled:cursor-not-allowed disabled:bg-muted/50 disabled:opacity-70 aria-[invalid=true]:border-destructive aria-[invalid=true]:focus-visible:ring-destructive/15";

/** Text input. `icon` adds a leading icon; `suffix` adds trailing content (unit, button). */
export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement> & { icon?: IconType; suffix?: React.ReactNode }>(
  ({ className, icon: Icon, suffix, ...props }, ref) => {
    const input = <input ref={ref} className={cn(FIELD_BASE, Icon && "pl-9", suffix && "pr-10", !Icon && !suffix && className)} {...props} />;
    if (!Icon && !suffix) return input;
    return (
      <div className={cn("group relative", className)}>
        {Icon && <Icon className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground transition group-focus-within:text-primary" />}
        {input}
        {suffix && <span className="absolute right-2 top-1/2 flex -translate-y-1/2 items-center text-xs text-muted-foreground">{suffix}</span>}
      </div>
    );
  },
);
Input.displayName = "Input";

export const Textarea = React.forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(
  ({ className, ...props }, ref) => (
    <textarea
      ref={ref}
      className={cn(
        "flex min-h-[80px] w-full rounded-lg border border-input bg-card px-3 py-2 text-sm shadow-sm transition placeholder:text-muted-foreground/80 hover:border-primary/30 focus-visible:border-primary focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/10",
        className,
      )}
      {...props}
    />
  ),
);
Textarea.displayName = "Textarea";

export const Select = React.forwardRef<HTMLSelectElement, React.SelectHTMLAttributes<HTMLSelectElement>>(
  ({ className, children, ...props }, ref) => (
    <div className={cn("relative", className?.match(/\b(w-\S+|max-w-\S+|min-w-\S+|flex-1|shrink-0)\b/g)?.join(" "))}>
      <select
        ref={ref}
        className={cn(FIELD_BASE, "cursor-pointer appearance-none pr-9", className)}
        {...props}
      >
        {children}
      </select>
      <ChevronDown className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
    </div>
  ),
);
Select.displayName = "Select";

export function Label({ className, ...props }: React.LabelHTMLAttributes<HTMLLabelElement>) {
  return <label className={cn("text-[13px] font-medium leading-none text-foreground/90", className)} {...props} />;
}

/** Label + control + hint/error. Links the label to the control automatically (clickable, accessible). */
export function Field({
  label,
  error,
  hint,
  children,
  htmlFor,
  required,
  optional,
  className,
}: {
  label: string;
  error?: string;
  hint?: React.ReactNode;
  htmlFor?: string;
  required?: boolean;
  optional?: boolean;
  className?: string;
  children: React.ReactNode;
}) {
  const auto = React.useId();
  const child = React.isValidElement(children) ? (children as React.ReactElement<Record<string, unknown>>) : null;
  const id = htmlFor ?? (child?.props.id as string | undefined) ?? auto;
  const control = child && !htmlFor
    ? React.cloneElement(child, { id, ...(error ? { "aria-invalid": true } : {}), ...(required ? { "aria-required": true } : {}) })
    : children;
  const cleanLabel = label.replace(/\s*\((facultatif|optionnel)\)\s*$/i, "");
  const isOptional = optional || cleanLabel !== label;
  return (
    <div className={cn("space-y-1.5", className)}>
      <Label htmlFor={id} className="flex items-baseline gap-1">
        {cleanLabel}
        {required && <span className="text-destructive" aria-hidden="true">*</span>}
        {isOptional && <span className="text-[11px] font-normal text-muted-foreground">facultatif</span>}
      </Label>
      {control}
      {error ? (
        <p className="flex items-center gap-1 text-xs font-medium text-destructive" role="alert">
          <AlertCircle className="size-3.5 shrink-0" /> {error}
        </p>
      ) : hint ? (
        <p className="text-xs leading-relaxed text-muted-foreground">{hint}</p>
      ) : null}
    </div>
  );
}

export function Card({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("rounded-2xl border border-border/80 bg-card text-card-foreground shadow-soft", className)} {...props} />;
}

export function CardHeader({ title, description, actions, icon: Icon }: {
  title: string; description?: string; actions?: React.ReactNode; icon?: React.ComponentType<{ className?: string }>;
}) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-border/70 px-5 py-4">
      <div className="flex min-w-0 items-start gap-3">
        {Icon && <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"><Icon className="size-4" /></span>}
        <div className="min-w-0">
          <h3 className="text-[15px] font-semibold tracking-tight">{title}</h3>
          {description && <p className="mt-0.5 text-xs text-muted-foreground">{description}</p>}
        </div>
      </div>
      {actions}
    </div>
  );
}

/** KPI tile: tinted icon, big figure, one line of context. */
const STAT_TONES = {
  blue: "from-blue-500/15 to-blue-500/5 text-blue-600 dark:text-blue-300",
  violet: "from-violet-500/15 to-violet-500/5 text-violet-600 dark:text-violet-300",
  emerald: "from-emerald-500/15 to-emerald-500/5 text-emerald-600 dark:text-emerald-300",
  amber: "from-amber-500/20 to-amber-500/5 text-amber-600 dark:text-amber-300",
  rose: "from-rose-500/15 to-rose-500/5 text-rose-600 dark:text-rose-300",
  cyan: "from-cyan-500/15 to-cyan-500/5 text-cyan-600 dark:text-cyan-300",
} as const;

export function StatCard({ label, value, hint, icon: Icon, tone = "blue", progress, className }: {
  label: string; value: React.ReactNode; hint?: React.ReactNode; icon: React.ComponentType<{ className?: string }>;
  tone?: keyof typeof STAT_TONES; progress?: number; className?: string;
}) {
  return (
    <div className={cn("group relative overflow-hidden rounded-2xl border border-border/80 bg-card p-5 shadow-soft transition hover:-translate-y-0.5 hover:shadow-lift", className)}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-[13px] font-medium text-muted-foreground">{label}</div>
          <div className="mt-2 text-[28px] font-semibold leading-none tracking-tight tabular-nums">{value}</div>
        </div>
        <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br", STAT_TONES[tone])}><Icon className="size-5" /></span>
      </div>
      {progress !== undefined && (
        <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden="true">
          <div className="h-full rounded-full gradient-brand" style={{ width: `${Math.min(100, Math.max(2, progress * 100))}%` }} />
        </div>
      )}
      {hint && <div className="mt-3 text-xs text-muted-foreground">{hint}</div>}
    </div>
  );
}

/** Segmented tabs (pill style). Keeps the caller's state: value + onChange. */
export function Tabs<T extends string>({ value, onChange, items, className }: {
  value: T; onChange: (v: T) => void; className?: string;
  items: { value: T; label: React.ReactNode; icon?: React.ComponentType<{ className?: string }>; count?: number }[];
}) {
  return (
    <div role="tablist" className={cn("mb-5 inline-flex max-w-full gap-1 overflow-x-auto rounded-xl border border-border/80 bg-muted/60 p-1 scrollbar-thin", className)}>
      {items.map(({ value: v, label, icon: Icon, count }) => {
        const on = v === value;
        return (
          <button key={v} role="tab" type="button" aria-selected={on} onClick={() => onChange(v)}
                  className={cn("inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-3.5 py-1.5 text-[13px] font-medium transition",
                                on ? "bg-card text-foreground shadow-sm ring-1 ring-border/70" : "text-muted-foreground hover:bg-card/60 hover:text-foreground")}>
            {Icon && <Icon className={cn("size-4", on ? "text-primary" : "")} />}
            {label}
            {count !== undefined && <span className={cn("rounded-full px-1.5 text-[11px] tabular-nums", on ? "bg-primary/10 text-primary" : "bg-muted text-muted-foreground")}>{count}</span>}
          </button>
        );
      })}
    </div>
  );
}

/** Titled group of fields inside a form or dialog. */
export function FormSection({ title, description, icon: Icon, children, className }: {
  title: string; description?: string; icon?: IconType; children: React.ReactNode; className?: string;
}) {
  return (
    <section className={cn("space-y-4", className)}>
      <div className="flex items-start gap-2.5">
        {Icon && <span className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"><Icon className="size-3.5" /></span>}
        <div>
          <h3 className="text-sm font-semibold tracking-tight">{title}</h3>
          {description && <p className="mt-0.5 text-xs text-muted-foreground">{description}</p>}
        </div>
      </div>
      {children}
    </section>
  );
}

/** Selectable card (checkbox or radio semantics) for choosing roles, options, plans… */
export function ChoiceCard({ checked, onChange, title, description, icon: Icon, type = "checkbox", disabled, name, className, indicator = true }: {
  checked: boolean; onChange: (checked: boolean) => void; title: React.ReactNode; description?: React.ReactNode;
  icon?: IconType; type?: "checkbox" | "radio"; disabled?: boolean; name?: string; className?: string; indicator?: boolean;
}) {
  return (
    <label className={cn("group relative flex cursor-pointer items-start gap-3 rounded-xl border bg-card p-3 transition",
                         checked ? "border-primary/60 bg-primary/[0.04] ring-4 ring-primary/10" : "border-border/80 hover:border-primary/30 hover:bg-muted/30",
                         disabled && "cursor-not-allowed opacity-60", className)}>
      <input type={type} name={name} checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} className="peer sr-only" />
      {Icon && <span className={cn("flex size-8 shrink-0 items-center justify-center rounded-lg transition", checked ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground")}><Icon className="size-4" /></span>}
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-medium leading-snug">{title}</span>
        {description && <span className="mt-0.5 block text-xs leading-snug text-muted-foreground">{description}</span>}
      </span>
      <span className={cn("mt-0.5 flex size-[18px] shrink-0 items-center justify-center border transition peer-focus-visible:ring-4 peer-focus-visible:ring-primary/20", !indicator && "hidden",
                          type === "radio" ? "rounded-full" : "rounded-md",
                          checked ? "border-primary bg-primary text-primary-foreground" : "border-input bg-card")} aria-hidden="true">
        {checked && (type === "radio" ? <span className="size-2 rounded-full bg-white" /> : <Check className="size-3" strokeWidth={3} />)}
      </span>
    </label>
  );
}

/** Round avatar with initials, colour derived from the name (stable across screens). */
const AVATAR_TINTS = ["from-blue-500 to-indigo-600", "from-violet-500 to-fuchsia-600", "from-emerald-500 to-teal-600",
                      "from-amber-500 to-orange-600", "from-sky-500 to-cyan-600", "from-rose-500 to-pink-600"];
export function Avatar({ name, className }: { name: string; className?: string }) {
  const parts = name.trim().split(/\s+/);
  const ini = ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] : parts[0]?.[1] ?? "")).toUpperCase();
  const h = [...name].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);
  return (
    <span className={cn("inline-flex size-9 shrink-0 select-none items-center justify-center rounded-full bg-gradient-to-br text-xs font-semibold text-white shadow-sm ring-2 ring-card", AVATAR_TINTS[h % AVATAR_TINTS.length], className)} aria-hidden="true">
      {ini || "?"}
    </span>
  );
}

const badgeVariants = cva("inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset", {
  variants: {
    tone: {
      neutral: "bg-muted text-muted-foreground ring-border/80",
      blue: "bg-accent text-accent-foreground ring-primary/15",
      green: "bg-success/10 text-success ring-success/20",
      amber: "bg-warning/15 text-warning ring-warning/25",
      red: "bg-destructive/10 text-destructive ring-destructive/20",
      outline: "text-muted-foreground ring-border",
    },
  },
  defaultVariants: { tone: "neutral" },
});

export function Badge({
  className,
  tone,
  ...props
}: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-md bg-muted", className)} />;
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn("size-4 animate-spin text-muted-foreground", className)} />;
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  description?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
      <div className="relative mb-5">
        <div className="absolute inset-0 -m-3 rounded-3xl bg-primary/10 blur-xl" aria-hidden="true" />
        <div className="relative flex size-14 items-center justify-center rounded-2xl border border-primary/15 bg-gradient-to-br from-accent to-card shadow-soft">
          <Icon className="size-6 text-primary" />
        </div>
      </div>
      <h3 className="text-sm font-semibold">{title}</h3>
      {description && <p className="mt-1 max-w-sm text-sm text-muted-foreground">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
  icon: Icon,
  victor,
}: {
  title: string;
  description?: string;
  actions?: React.ReactNode;
  icon?: React.ComponentType<{ className?: string }>;
  /** « Lancer Victor » on every module: false to hide, or a custom context. */
  victor?: false | VictorContext;
}) {
  const RouteIcon = Icon ?? usePageIcon();
  return (
    <div className="mb-7 flex flex-wrap items-center justify-between gap-4">
      <div className="flex min-w-0 items-center gap-4">
        {RouteIcon && (
          <span className="relative flex size-12 shrink-0 items-center justify-center rounded-2xl gradient-brand text-white shadow-glow">
            <RouteIcon className="size-[22px]" />
            <span className="absolute inset-0 rounded-2xl ring-1 ring-inset ring-white/20" aria-hidden="true" />
          </span>
        )}
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          {description && <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{description}</p>}
        </div>
      </div>
      {(actions || victor !== false) && (
        <div className="flex flex-wrap items-center gap-2">
          {victor !== false && <LaunchVictor context={{ module: title, ...(victor || {}) }} />}
          {actions}
        </div>
      )}
    </div>
  );
}

export function Switch({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label?: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        "relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/20 disabled:opacity-50",
        checked ? "gradient-brand" : "bg-input",
      )}
    >
      <span
        className={cn(
          "inline-block size-4 rounded-full bg-white shadow transition-transform",
          checked ? "translate-x-[18px]" : "translate-x-0.5",
        )}
      />
    </button>
  );
}

/** Switch with a visible label (``Switch`` alone only carries an aria-label). */
export function SwitchField({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm">
      <Switch checked={checked} onChange={onChange} label={label} disabled={disabled} />
      <span className="cursor-pointer select-none" onClick={() => !disabled && onChange(!checked)}>{label}</span>
    </span>
  );
}
