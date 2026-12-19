// T488: the Team page: the coordinator and the teammates in a short list, the chosen one's profile beside it (mock-up B).
// Read only: the rules are in TeamModel, and the answer is the Settings page's own read (`settings:read`), so the app
// keeps no second reader and no team rule.
import { api, byId, element } from "./api.ts";
import { teamShown, type Member } from "./team-model.ts";
import { WORDS } from "./team-words.ts";
import type { SettingsRead } from "../shared/types.ts";

export class TeamView {
  private readonly assistant: string;
  private answer: SettingsRead | null = null; // null until the first read answers
  private visible = false;
  private reading = false;
  private again = false; // a read asked while one runs: run once more when that one ends
  private chosen = "";

  constructor(assistant: string) {
    this.assistant = assistant;
    byId("team-retry").addEventListener("click", () => void this.read());
    window.addEventListener("focus", () => this.visible && this.answer && !("problem" in this.answer) && void this.read()); // a teammate file may be edited by hand
  }

  /** The page was selected or left; it reads when opened. */
  shown(visible: boolean): void {
    const opened = visible && !this.visible;
    this.visible = visible;
    if (opened) void this.read();
  }

  private async read(): Promise<void> {
    if (this.reading) {
      this.again = true;
      return;
    }
    this.reading = true;
    if (this.answer && "problem" in this.answer) this.answer = null; // Try again says it is reading, not the old problem
    this.draw();
    do {
      this.again = false;
      this.answer = await api.readSettings();
    } while (this.again);
    this.reading = false;
    this.draw();
  }

  private draw(): void {
    const shown = teamShown(this.assistant, this.answer);
    byId("team-note").hidden = shown.state !== "reading";
    byId("team-note").textContent = WORDS.reading;
    byId("team-problem-box").hidden = shown.state !== "cannot-read";
    byId("team-problem").textContent = shown.state === "cannot-read" ? `${WORDS.cannotRead} ${shown.problem}` : "";
    byId("team-page").hidden = shown.state !== "ready";
    if (shown.state !== "ready") return;
    byId("team-banner").hidden = !shown.modeOff;
    byId("team-banner").textContent = WORDS.modeOff;
    byId("team-nobody").hidden = !shown.nobody;
    byId("team-nobody").textContent = WORDS.nobody;
    byId("team-refused-box").hidden = !shown.refused.length;
    byId("team-refused").replaceChildren(...shown.refused.map((r) => element("li", undefined, `${r.file}: ${r.problem}`)));
    if (!shown.members.some((m) => m.key === this.chosen)) this.chosen = shown.members[0].key; // the first, until another is chosen
    byId("team-roster").replaceChildren(...shown.members.map((m) => this.pick(m)));
    byId("team-detail").replaceChildren(this.profile(shown.members.find((m) => m.key === this.chosen)!));
  }

  private pick(member: Member): HTMLLIElement {
    const item = element("li");
    const button = element("button", "pick");
    button.type = "button";
    if (member.key === this.chosen) button.setAttribute("aria-current", "true");
    const text = element("span", "pick-text");
    text.append(element("span", "title", member.name), element("span", "meta cap", member.seniority ?? WORDS.coordinator));
    button.append(this.face(member, "small"), text);
    button.addEventListener("click", () => {
      this.chosen = member.key;
      this.draw();
    });
    item.append(button);
    return item;
  }

  /** A disc in the teammate's colour with her first letter; a colour the browser cannot read, or none, leaves it neutral (the app keeps no list of colours). */
  private face(member: Member, size: "small" | "big"): HTMLElement {
    const face = element("span", `face ${size}`, member.name.slice(0, 1).toUpperCase());
    face.setAttribute("aria-hidden", "true");
    if (member.colour && CSS.supports("color", member.colour)) face.style.setProperty("--swatch", member.colour);
    return face;
  }

  private profile(member: Member): HTMLElement {
    const profile = element("article", "profile");
    profile.id = "team-profile";
    const head = element("header");
    const names = element("div");
    const line = element("p", "colour-word");
    if (member.colour) line.append(member.colour, " · ");
    line.append(element("span", "cap", member.seniority ?? WORDS.coordinator));
    names.append(element("h3", undefined, member.name), line);
    head.append(this.face(member, "big"), names);
    const facts = element("dl", "facts");
    for (const [label, value] of [
      [WORDS.facts.seniority, member.seniority],
      [WORDS.facts.model, member.model],
      [WORDS.facts.effort, member.effort],
    ] as const) {
      if (value === null) continue;
      const fact = element("div");
      fact.append(element("dt", undefined, label), element("dd", label === WORDS.facts.seniority ? "cap" : undefined, value));
      facts.append(fact);
    }
    profile.append(head, facts);
    if (member.skills) profile.append(this.skills(member.skills));
    return profile;
  }

  private skills(skills: string[]): HTMLElement {
    const line = element("div", "line");
    const chips = element("div", "chips");
    if (skills.length) chips.append(...skills.map((skill) => element("span", "chip", skill)));
    else chips.append(element("span", "none", WORDS.noSkills));
    line.append(element("span", "k", WORDS.facts.skills), chips);
    return line;
  }
}
