// T488: the Team page without the DOM: who is on the team and which state the page is in. The coordinator comes first,
// under the name the assistant has; the teammates follow in the order `bin/hw team list --json` gave. The app keeps no
// team rule: nothing is filtered, sorted or labelled by a teammate's status or roles.
import { WORDS } from "./team-words.ts";
import type { MonthUsage, SettingsRead } from "../shared/types.ts";

/** One person on the team. A coordinator has no colour, seniority or skills: `bin/hw` holds none for it (null). */
export type Member = {
  key: string;
  role: "coordinator" | "teammate";
  name: string;
  colour: string | null;
  seniority: string | null;
  model: string;
  effort: string;
  skills: string[] | null;
  usage: MonthUsage | null; // this month's tokens; a coordinator has none shown (Q1505)
  face: number | null; // T505: her face number, her own picture and her traits; a coordinator has none
  face_image: string | null;
  traits: string[];
};

/** A token figure as `bin/hw-history` writes it (`compact`): k, M or G from a thousand, `n / size` to one decimal as Python formats it. */
export function compactTokens(n: number): string {
  for (const [size, unit] of [
    [1e9, "G"],
    [1e6, "M"],
    [1e3, "k"],
  ] as const) {
    if (n < size) continue;
    const shown = n / size;
    // shortcut: Python's .1f takes an exact tie (x.25 or x.75) to the even digit, JS toFixed up; every other value rounds the same.
    const tie = (shown * 4) % 2 === 1;
    const tenths = Math.floor(shown * 10);
    return `${tie ? `${Math.floor((tenths + (tenths % 2)) / 10)}.${(tenths + (tenths % 2)) % 10}` : shown.toFixed(1)}${unit}`;
  }
  return String(n);
}

export type TeamShown =
  | { state: "reading" }
  | { state: "cannot-read"; problem: string }
  | { state: "ready"; members: Member[]; modeOff: boolean; nobody: boolean; refused: { file: string; problem: string }[] };

/** What the page shows for the assistant's name and the answer of `settings:read` (null until it answers). */
export function teamShown(assistant: string, read: SettingsRead | null): TeamShown {
  if (read === null) return { state: "reading" };
  if ("problem" in read) return { state: "cannot-read", problem: read.problem };
  const own = read.state.steps.coordinator;
  const coordinator: Member = {
    key: "coordinator",
    role: "coordinator",
    name: assistant,
    colour: null,
    seniority: null,
    model: own?.model ?? WORDS.notSet,
    effort: own?.effort ?? WORDS.notSet,
    skills: null,
    usage: null,
    face: null,
    face_image: null,
    traits: [],
  };
  const teammates = read.team.teammates.map((t): Member => ({
    key: `teammate:${t.slug}`,
    role: "teammate",
    name: t.name,
    colour: t.colour,
    seniority: t.seniority,
    model: t.model ?? WORDS.notSet,
    effort: t.effort ?? WORDS.notSet,
    skills: t.skills,
    usage: t.tokens_this_month,
    face: t.face,
    face_image: t.face_image,
    traits: t.traits,
  }));
  return { state: "ready", members: [coordinator, ...teammates], modeOff: !read.state.team_mode, nobody: !teammates.length, refused: read.team.problems };
}
