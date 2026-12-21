// T488: every word the Team page shows, in one place: the wording is Design's and changes here alone (plan, D3, D8).
export const WORDS = {
  title: "Team",
  line: "Who is on the team",
  reading: "Reading the team…",
  cannotRead: "The team could not be read.",
  tryAgain: "Try again",
  modeOff: "Team mode is off. Herdwright’s workers run as always. These teammates take no step until you turn it on in Settings.",
  nobody: "No teammate yet. A teammate is one file in profile/team/.",
  refused: "Not listed",
  coordinator: "Coordinator",
  notSet: "default",
  noSkills: "No skills listed",
  facts: { seniority: "Seniority", model: "Model", effort: "Effort", skills: "Skills", voice: "Voice" },
  roster: "Teammates",
  usage: {
    heading: "This month",
    input: "Input",
    output: "Output",
    cacheRead: "Cache read",
    cacheWrite: "Cache write",
    none: "No tokens counted this month",
    more: (n: number) => `and ${n} more`,
  },
};

/** What a session's hat is called under Teammates: the user's words, "analysis, plan, build, review, QA" (T501, 2026-12-21). */
export const ACTIVITY: Record<string, string> = { analyst: "Analysis", plan: "Plan", build: "Build", review: "Review", qa: "QA" };

/** The sidebar's heading and the notes under it, with team mode on and off (the Teammates ones are stand-ins until Design says, plan D4). */
export const SIDEBAR = {
  on: { heading: "Teammates", reading: "Reading teammates…", nobody: "No teammate is working." },
  off: { heading: "Workers", reading: "Reading workers…", nobody: "No worker is running." },
};
