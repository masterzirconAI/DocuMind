/** Ring buffer of recent client-side errors, used to pre-fill support tickets. Nothing leaves the browser unless the user sends a ticket. */
export interface ErrorEntry { at: string; route: string; message: string }

const MAX = 30;
const buffer: ErrorEntry[] = [];

export function recordError(message: string) {
  const clean = message.replace(/Bearer\s+[\w.-]+/g, "Bearer ***").slice(0, 400);
  buffer.push({ at: new Date().toISOString(), route: window.location.pathname, message: clean });
  if (buffer.length > MAX) buffer.shift();
}

export const recentErrors = (route?: string) => (route ? buffer.filter((e) => e.route.startsWith(route)) : [...buffer]).slice(-15);

let installed = false;
export function installErrorCapture() {
  if (installed) return;
  installed = true;
  window.addEventListener("error", (e) => recordError(`JS ${e.message}${e.filename ? ` (${e.filename.split("/").pop()}:${e.lineno})` : ""}`));
  window.addEventListener("unhandledrejection", (e) => recordError(`Promise ${String((e.reason as Error)?.message ?? e.reason)}`));
}
