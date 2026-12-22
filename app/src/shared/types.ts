// What the app reads from the board server and the coordinator.

/** One item of `/board.json`'s `needs_input`, as `bin/lib/hw/status.py: needs_input` writes it. */
export type NeedsItem = {
  task: string | null;
  kind: string;
  text: string;
  url: string | null;
  since: string;
  options?: { label: string; why: string; recommended: boolean }[]; // a question in the option form, recommended first
};

/** One row of `/workers.json`; in team mode it also names the teammate (null: a session with none) and their colour. */
export type Worker = {
  session: string;
  task: string;
  title: string;
  hat: string;
  state: string;
  teammate?: string | null;
  colour?: string | null;
} & Partial<TeammateFace>;

/** A tool the coordinator asks to use: Allow or Deny, never Later (Q11). */
export type PermissionRequest = { id: string; tool: string; input: string };

/** What the assistant runs on, as its runtime gives it: a part it does not give is absent (T428). Context is 0-100. */
export type AssistantModel = { model?: string; effort?: string; context?: number };
/** T455: one model the assistant can switch to, as its runtime lists it; `efforts` empty when it takes none. */
export type ModelChoice = { value: string; name: string; description: string; efforts: string[] };

/** T464: a file given to the assistant in the chat; it reads it by path. A thumbnail (data URL) for an image only. */
export type Attachment = { path: string; name: string; kind: "image" | "file" | "folder"; thumbnail?: string };

/** What the coordinator module tells the window. */
/** One step of the coordinator's turn, as the runtime reports it (T430): the model asked, compacting, or a tool used. */
export type Step = { kind: "thinking" } | { kind: "compacting" } | { kind: "tool"; tool: string; detail: string };

export type CoordinatorEvent =
  | { type: "state"; state: "starting" | "working" | "idle" | "ended" }
  | { type: "turn"; wake: boolean }
  | { type: "reply"; text: string }
  | { type: "user"; id: number; text: string; files: Attachment[]; queued: boolean }
  | { type: "delivered"; id: number }
  | { type: "permission"; request: PermissionRequest }
  | { type: "permission-closed"; id: string }
  | { type: "notice"; text: string; takeOver: boolean }
  | { type: "step"; step: Step }
  | { type: "start-up-check" } // Herdwright's start-up check began, before the opening turn (T436)
  | ({ type: "model" } & AssistantModel)
  | { type: "model-waiting"; waiting: string | null }; // T455: a pick made mid-reply ("Opus 5.5 · high"), null once applied

/** T487: what `bin/hw configure --json` prints: every setting as stored (off is false, a choice never made is null). A
 * choice holds the runtime's two keys: model and effort (Claude Code) or model and variant (OpenCode). */
export type Choice = Record<string, string | null>;
/** T496: a value a level holds that the runtime refuses, with the command's reason (`bin/hw configure --json`, `level_problems`). */
export type LevelProblem = { level: string; key: string; value: string; problem: string };
export type SettingsState = {
  runtime: "claude" | "opencode";
  choice_keys: string[];
  efforts: string[] | null; // Claude Code's efforts; null on OpenCode
  every_session: Choice;
  steps: Record<string, Choice>; // each step, with what it sets for itself
  levels: Record<string, Choice>; // T489: junior, mid, senior, with the model and effort a teammate of that level follows
  level_problems: LevelProblem[]; // T496: the values of `levels` the runtime refuses, e.g. after a runtime switch; they are still in `levels`
  max_sessions: number | null;
  plan_approval: boolean;
  team_mode: boolean;
  go_aheads: { auto_merge: boolean; auto_plan_approval: boolean; core_sync_after_merge: boolean };
  notes: { coordinator: string; team_mode: string };
};
/** What a teammate used this month (T510): the four kinds of token, their total, and a row per task, the newest first. */
export type MonthUsage = {
  input: number;
  output: number;
  cache_read: number;
  cache_write: number;
  total: number;
  tasks: { task: number; title: string | null; tokens: number }[]; // title is null when the task's row is gone (`team.py` LEFT JOIN)
};
/** T505: a teammate's face as the window draws it: her face number (null: the letter on her colour) and her own picture as a
 * data URL (null: none), which the main process makes of the `face_file` that `bin/hw` prints (the window may not load a path). */
export type TeammateFace = { face: number | null; face_image: string | null };
/** One teammate, as `bin/hw team list --json` prints it. */
export type Teammate = {
  slug: string;
  name: string;
  colour: string;
  seniority: string;
  roles: string[];
  status: string;
  model: string | null; // the file's own; null: the teammate follows their level
  effort: string | null;
  open_steps: { task: number; hat: string }[]; // the sessions that keep them busy
  last_active: boolean; // removing them would leave no active teammate
  level_model: string | null; // what their level sets, null when it sets none
  level_effort: string | null;
  skills: string[];
  tokens_this_month: MonthUsage | null; // null: none of this month's sessions has counted tokens
  traits: string[]; // T505: the ticked voice traits; empty with a card written by hand or none
  card_by_hand: boolean; // T505: a voice card with no traits line: hers to edit by hand (the dialog shows no boxes)
} & TeammateFace;
/** A removed teammate, kept in the archive with their memory until a re-hire (T489). */
export type FormerTeammate = { slug: string; name: string; colour: string; seniority: string };
export type TeamList = {
  teammates: Teammate[];
  problems: { file: string; problem: string }[];
  former: FormerTeammate[];
  roles: string[];
  all_roles_word: string;
  trait_names: string[]; // T505: the voice traits the dialog offers, and how many a teammate may have
  max_traits: number;
  user_skills: string[]; // T508: the skills installed at user level that no hat follows: what a teammate's skills may add
};
export type SettingsRead = { state: SettingsState; team: TeamList } | { problem: string };
/** The answer to a change: the new state, or the command's own words for why it was refused. */
export type SettingsChanged = { state: SettingsState } | { problem: string };
/** One change the page can name; the main process turns it into one `bin/hw configure` command. `step` null is every session. */
export type SettingChange =
  | { setting: "go-ahead"; name: "auto_merge" | "auto_plan_approval" | "core_sync_after_merge"; on: boolean }
  | { setting: "plan-approval" | "team-mode"; on: boolean }
  | { setting: "max-sessions"; value: number | null }
  | { setting: "model" | "effort" | "variant"; step: string | null; value: string | null }
  | { setting: "model" | "effort" | "variant"; level: string; value: string | null }; // T489: what a seniority level sets

/** T489: a name and a colour to start the add dialog with (`bin/hw team propose`); the name is null when the list has none left. */
export type Proposal = { name: string | null; slug: string | null; colour: string; traits: string[]; face: number };
/** T505: voice traits, a face number and the path of a picture the main process prepared (`team:pick-face`), all optional. */
export type VoiceAndFace = { traits?: string[]; face?: number; faceImage?: string };
/** One change of the team the page can name; the main process turns it into one `bin/hw team` command. In an edit a
 * missing key is left as it is and a null model or effort is cleared (the teammate follows their level again). */
export type TeamChange =
  | ({ action: "add"; name: string; colour: string; seniority: string; roles: string[]; model?: string; effort?: string } & VoiceAndFace)
  | ({ action: "edit"; slug: string; name?: string; colour?: string; roles?: string[]; seniority?: string; model?: string | null; effort?: string | null; skills?: string[] } & { // an empty list of skills clears the line
      [K in keyof VoiceAndFace]?:
        VoiceAndFace[K] | null; // null clears: no traits, the letter again, no own picture
    })
  | { action: "remove" | "rehire"; slug: string };
/** The answer to a team change: the command's sentence, or its own words for why it was refused. */
export type TeamChanged = { done: string } | { problem: string };

/** T509: a pin on one step of a task, as `bin/hw team pins --json` prints it: `outcome` is what the picking rule does with it now
 * (pick: the step can start, wait: she is busy, refuse: she cannot take it) and `reason` its own words. `task` is as the board names it (`T9`). */
export type Pin = { task: string; hat: string; teammate: string; outcome: "pick" | "wait" | "refuse"; reason: string };
export type PinsRead = { pins: Pin[] } | { problem: string };
/** One change the Board's task detail can name; the main process turns it into one `bin/hw team pin` or `unpin` command. */
export type PinChange = { action: "pin"; task: string; hat: string; slug: string } | { action: "unpin"; task: string; hat: string };
/** The answer to a pin change: the command's sentence, or its own words for why it was refused. */
export type PinChanged = { done: string } | { problem: string };

/** T501: one message of the team chat, as `bin/hw chat show --json` prints it (the coordinator speaks as "coordinator", colour null). */
export type TeamChatMessage = {
  id: number;
  reply_to: number | null;
  speaker: string;
  name: string;
  colour: string | null;
  text: string;
  at: string;
} & Partial<TeammateFace>; // T505: the speaker's face now (a coordinator has none)
/** A task's post in the channel, with how many replies it has and when the last came (null for none). */
export type TeamChatPost = Omit<TeamChatMessage, "reply_to"> & { reply_to?: null; task: string; replies: number; last_reply: string | null }; // /chat.json sends no reply_to
