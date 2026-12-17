// T453: one macOS notification with the Glass chime when something new needs the user; a click brings the app to
// the front and nothing else (Q1317-Q1321).

export type ArrivalNotice = { title: string; body: string; sound: string; silent: boolean };

type Notice = { on(event: "click", run: () => void): unknown; show(): void };
type Window = { isMinimized(): boolean; restore(): void; show(): void; focus(): void };

export function arrivalWords(count: number): { title: string; body: string } {
  return { title: "Herdwright needs you", body: count === 1 ? "1 new item" : `${count} new items` };
}

/** Shows one notice for `count` arrivals; the count comes from the window, so anything but a positive whole number is dropped. */
export function notifyArrivals(count: unknown, deps: { notice(options: ArrivalNotice): Notice; window(): Window | null }): void {
  if (!Number.isInteger(count) || (count as number) < 1) return;
  const notice = deps.notice({ ...arrivalWords(count as number), sound: "Glass", silent: false });
  notice.on("click", () => {
    const window = deps.window();
    if (!window) return;
    if (window.isMinimized()) window.restore();
    window.show();
    window.focus();
  });
  notice.show();
}
