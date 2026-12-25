import { useLocation } from "react-router-dom";
import {
  Wand2,
  Route,
  Activity, Archive, AtSign, BadgeEuro, BarChart3, Blocks, Bot, Boxes, BrainCircuit, Building2, ClipboardCheck, Cpu, Eye,
  FileSignature, FolderArchive, FolderKanban, FolderTree, GitBranch, HardDrive, KeySquare, LayoutDashboard, LifeBuoy, Mail, Megaphone, Radar, ScanText, ListChecks, Map,
  MessageCircleQuestion, Plug, ScrollText, Server, Settings, Shapes, Share2, ShieldCheck, Sparkles, Trash2, Users, Waypoints, Zap,
  type LucideIcon,
} from "lucide-react";

/** Same icon in the page header as in the sidebar, so every screen is recognisable at a glance. */
const ICONS: [string, LucideIcon][] = [
  ["/admin/ai", BrainCircuit], ["/admin/audit", ScrollText], ["/admin/automation", Zap], ["/admin/document-types", Shapes],
  ["/admin/groups", ShieldCheck], ["/admin/integrations", Plug], ["/admin/logs", Activity], ["/admin/object-types", Blocks],
  ["/admin/auto-processing", Wand2], ["/admin/retention", Archive], ["/admin/services", Building2], ["/admin/storage", HardDrive], ["/admin/branding", Mail], ["/admin/users", Users], ["/admin/workflows", GitBranch],
  ["/platform/commerce", BadgeEuro], ["/platform/email", AtSign], ["/platform/infrastructure", Server], ["/platform/logs", Activity],
  ["/platform/sso", KeySquare], ["/platform/staff", ShieldCheck], ["/platform/support", LifeBuoy], ["/platform/tenant-admin", Eye],
  ["/platform", Waypoints], ["/agents", Bot], ["/binders", FolderArchive], ["/documents", FolderTree], ["/licences", BadgeEuro],
  ["/lina", Bot], ["/objects", Boxes], ["/processing", Cpu], ["/projects", FolderKanban], ["/reports", BarChart3],
  ["/requests", MessageCircleQuestion], ["/settings", Settings], ["/shares", Share2], ["/signatures", FileSignature],
  ["/support", LifeBuoy], ["/tasks", ListChecks], ["/trash", Trash2], ["/validation", ClipboardCheck], ["/victor", Sparkles],
  ["/roadmap", Map], ["/announcements", Megaphone], ["/risks", Radar], ["/platform/ocr", ScanText], ["/platform/rag", BrainCircuit], ["/platform/openrouter", Route], ["/admin/risks", Radar], ["/compare", LayoutDashboard],
];

export function usePageIcon(): LucideIcon | undefined {
  const { pathname } = useLocation();
  return ICONS.filter(([p]) => pathname === p || pathname.startsWith(`${p}/`)).sort((a, b) => b[0].length - a[0].length)[0]?.[1];
}
