// T488: the Team page without the DOM: who is on the team and which state the page is in. The coordinator comes first,
// under the name the assistant has; the teammates follow in the order `bin/hw team list --json` gave. The app keeps no
// team rule: nothing is filtered, sorted or labelled by a teammate's status or roles.
import { WORDS } from "./team-words.ts";
import type { SettingsRead } from "../shared/types.ts";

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
};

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
  }));
  return { state: "ready", members: [coordinator, ...teammates], modeOff: !read.state.team_mode, nobody: !teammates.length, refused: read.team.problems };
}
