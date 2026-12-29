import { Directory, File, Paths } from "expo-file-system";
import * as Sharing from "expo-sharing";
import { Platform } from "react-native";
import { api, fileRequest, upload } from "./api";
import { t } from "./i18n";
import type { Doc, DocDetail } from "./types";

const folder = () => new Directory(Paths.cache, "documents");

/** Opened documents are only copies: they are erased at the next start. */
export function clearOpenedFiles(): void {
  if (Platform.OS === "web") return;
  try { const d = folder(); if (d.exists) d.delete(); } catch { /* erased with the system's cache at worst */ }
}

export async function openDocument(doc: Doc, share = false): Promise<void> {
  if (Platform.OS === "web") return;
  const dir = new Directory(folder(), doc.id);
  dir.create({ intermediates: true, idempotent: true });
  const { url, headers } = await fileRequest(`/documents/${doc.id}/download`, { inline: !share });
  const name = doc.file_name.replace(/[/\\:*?"<>|]/g, "_");
  const file = await File.downloadFileAsync(url, new File(dir, name), { headers, idempotent: true });
  if (!share && (await File.canPreview(file))) await File.preview(file, { title: doc.title });
  else await Sharing.shareAsync(file.uri, { dialogTitle: doc.title });
}

export interface Picked { uri: string; name: string; type: string; file?: Blob }

export async function uploadDocument(picked: Picked): Promise<DocDetail> {
  const form = new FormData();
  if (Platform.OS === "web" && picked.file) form.append("file", picked.file, picked.name);
  // React Native streams the file from its address: this shape is its own convention.
  else form.append("file", { uri: picked.uri, name: picked.name, type: picked.type } as unknown as Blob);
  return upload<DocDetail>("/documents", form);
}

export const photoName = () => `${t("Photo")} ${new Date().toISOString().slice(0, 16).replace("T", " ").replace(":", "h")}.jpg`;

export const getDocument = (id: string) => api<DocDetail>(`/documents/${id}`);
