// T509: the Pins section of the Board's task detail without the DOM: one row per step (the hats `bin/hw team list --json`
// names) with the teammates it lists, the one pinned, and what the pin does now in the command's own words. The app keeps
// no team rule: it filters nothing by a teammate's role or status and words nothing of a wait or a refusal.
import type { Pin, PinsRead, SettingsRead } from "../shared/types.ts";

export type PinRow = {
  hat: string;
  offered: { slug: string; name: string }[];
  pinned: string | null; // her slug, kept even when she has left the team (a stale pin the user can take back)
  outcome: Pin["outcome"] | null;
  why: string | null; // `team pins`'s reason; null while the step is not pinned
};
export type PinsShown = { rows: PinRow[] } | { problem: string } | null;

/** The section for `task` (as the board names it, `T9`), or null when it has none: team mode off, nobody on the team, or the
 * settings not read (the Team page and Settings say why). `pins` is the answer of `pin:read`, null until it comes. */
export function pinsShown(task: string, settings: SettingsRead | null, pins: PinsRead | null): PinsShown {
  if (!settings || "problem" in settings || !settings.state.team_mode || !settings.team.teammates.length) return null;
  if (!pins) return null;
  if ("problem" in pins) return pins;
  const offered = settings.team.teammates.map(({ slug, name }) => ({ slug, name }));
  return {
    rows: settings.team.roles.map((hat) => {
      const pin = pins.pins.find((p) => p.task === task && p.hat === hat);
      return { hat, offered, pinned: pin?.teammate ?? null, outcome: pin?.outcome ?? null, why: pin?.reason ?? null };
    }),
  };
}
