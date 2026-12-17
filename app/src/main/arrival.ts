// T453: something new needs the user: the Glass chime and a Dock bounce; the Dock badge counts every item waiting.
// No banner: macOS refuses notifications to the ad-hoc-signed app (Q1364). Counts come from the window, so anything
// but a whole number is dropped.

type Dock = { chime(): void; bounce(): void; badge(count: number): void };

const whole = (count: unknown): count is number => Number.isInteger(count) && (count as number) >= 0;

/** One chime and one bounce for a read's arrivals, however many (Q1318). */
export function announceArrivals(count: unknown, dock: Pick<Dock, "chime" | "bounce">): void {
  if (!whole(count) || count === 0) return;
  dock.chime();
  dock.bounce();
}

/** The badge shows how many items wait on the user; none clears it (Q1367). */
export function showWaiting(count: unknown, dock: Pick<Dock, "badge">): void {
  if (whole(count)) dock.badge(count);
}
