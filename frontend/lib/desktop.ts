export function isDesktopApp(): boolean {
  if (typeof window === "undefined") return false;
  return Boolean((window as { aegisDesktop?: { notify?: unknown } }).aegisDesktop?.notify);
}

export function notifyDesktop(title: string, body?: string): void {
  if (typeof window === "undefined") return;
  const desktop = (window as {
    aegisDesktop?: { notify?: (title: string, body?: string) => Promise<unknown> };
  }).aegisDesktop;
  if (desktop?.notify) {
    void desktop.notify(title, body);
  }
}