/**
 * Drag and drop of documents inside the application.
 *  - a document row/card is draggable; when it belongs to the current selection, the whole selection moves;
 *  - a folder accepts documents (move) and files from the computer (upload into that folder).
 */
import type React from "react";
import { api } from "@/api/client";
import { t } from "@/i18n";

export const DOC_MIME = "application/x-filewit-documents";

export const hasFiles = (e: React.DragEvent) => Array.from(e.dataTransfer.types).includes("Files");
export const hasDocs = (e: React.DragEvent) => Array.from(e.dataTransfer.types).includes(DOC_MIME);

/** Start dragging one document, or the whole selection when the dragged one is part of it. */
export function startDocDrag(e: React.DragEvent, id: string, title: string, selected?: Set<string>) {
  const ids = selected?.has(id) && selected.size > 1 ? [...selected] : [id];
  e.dataTransfer.setData(DOC_MIME, JSON.stringify(ids));
  e.dataTransfer.setData("text/plain", ids.length > 1 ? `${ids.length} documents` : title);
  e.dataTransfer.effectAllowed = "move";
  const ghost = document.createElement("div");
  ghost.textContent = ids.length > 1 ? `${ids.length} ${t("documents")}` : title;
  ghost.style.cssText = "position:fixed;top:-100px;left:-100px;padding:6px 12px;border-radius:10px;background:#2563eb;color:#fff;"
    + "font:600 13px system-ui;max-width:260px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;box-shadow:0 8px 24px rgba(37,99,235,.35)";
  document.body.appendChild(ghost);
  e.dataTransfer.setDragImage(ghost, 12, 12);
  setTimeout(() => ghost.remove(), 0);
}

export function draggedDocs(e: React.DragEvent): string[] {
  try { return JSON.parse(e.dataTransfer.getData(DOC_MIME) || "[]") as string[]; } catch { return []; }
}

/** Move documents to a folder (null = root). Returns how many moved. */
export async function moveDocuments(ids: string[], folderId: string | null): Promise<number> {
  const body = folderId ? { folder_id: folderId } : { move_to_root: true };
  const results = await Promise.allSettled(ids.map((id) => api(`/documents/${id}`, { method: "PATCH", body })));
  const failed = results.filter((r) => r.status === "rejected") as PromiseRejectedResult[];
  if (failed.length === ids.length) throw failed[0].reason;
  return ids.length - failed.length;
}
