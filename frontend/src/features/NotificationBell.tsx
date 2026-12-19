import { useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { api } from "@/api/client";
import type { NotificationT } from "@/types/api";
import { cn, timeAgo } from "@/utils/format";
import { DropdownContent, DropdownMenu, DropdownTrigger } from "@/components/ui/overlay";
import { t } from "@/i18n";

/** In-app notifications (workflow tasks, reminders, escalations, results). Polls every 30 s. */
export function NotificationBell() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { data } = useQuery({
    queryKey: ["notifications"], refetchInterval: 30_000,
    queryFn: () => api<{ unread: number; items: NotificationT[] }>("/notifications", { query: { limit: 15 } }),
  });
  const markAll = async () => {
    await api("/notifications/read", { method: "POST" });
    qc.invalidateQueries({ queryKey: ["notifications"] });
  };
  const open = async (n: NotificationT) => {
    if (!n.is_read) {
      await api("/notifications/read", { method: "POST", body: [n.id] });
      qc.invalidateQueries({ queryKey: ["notifications"] });
    }
    if (n.link) navigate(n.link);
  };
  const unread = data?.unread ?? 0;
  return (
    <DropdownMenu>
      <DropdownTrigger asChild>
        <button className="relative rounded-md p-2 text-muted-foreground hover:bg-muted" aria-label={`Notifications (${unread} non lues)`}>
          <Bell className="size-4" />
          {unread > 0 && (
            <span className="absolute right-1 top-1 flex min-w-4 items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-semibold leading-4 text-white">
              {unread > 9 ? "9+" : unread}
            </span>
          )}
        </button>
      </DropdownTrigger>
      <DropdownContent className="w-80 p-0">
        <div className="flex items-center justify-between border-b px-3 py-2">
          <span className="text-sm font-semibold">{t("Notifications")}</span>
          {unread > 0 && <button className="text-xs text-primary hover:underline" onClick={markAll}>{t("Tout marquer comme lu")}</button>}
        </div>
        <div className="max-h-96 overflow-y-auto">
          {!data?.items.length && <p className="p-6 text-center text-sm text-muted-foreground">{t("Aucune notification")}</p>}
          {data?.items.map((n) => (
            <button key={n.id} onClick={() => open(n)}
                    className={cn("block w-full border-b px-3 py-2.5 text-left last:border-0 hover:bg-muted", !n.is_read && "bg-accent/40")}>
              <div className="flex items-start gap-2">
                {!n.is_read && <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-primary" />}
                <div className="min-w-0">
                  <p className="text-sm font-medium leading-snug">{n.title}</p>
                  {n.body && <p className="mt-0.5 line-clamp-2 text-xs text-muted-foreground">{n.body}</p>}
                  <p className="mt-1 text-[11px] text-muted-foreground">{timeAgo(n.created_at)}</p>
                </div>
              </div>
            </button>
          ))}
        </div>
      </DropdownContent>
    </DropdownMenu>
  );
}
