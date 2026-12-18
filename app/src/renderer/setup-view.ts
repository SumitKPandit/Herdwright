// The first-launch screens: one step at a time (design.md, "First launch"). The order is setup.ts's nextStep; each
// action is a setup call the main process runs through bin/. Sign-ins happen inside the Tools step (hw-setup does them).
import { api, byId, element } from "./api.ts";
import { nextStep, type SetupReport, type Step } from "../main/setup.ts";

type Runtime = "claude" | "opencode";
type Report = SetupReport & { code: number; held?: string };

const STEPS: [Step, string][] = [
  ["folder", "Folder"],
  ["tools", "Tools and sign-ins"],
  ["runtime", "Runtime"],
  ["model", "Model"],
  ["name", "Name"],
];
const call = <T>(name: string, ...args: unknown[]) => api.setup(name, ...args) as Promise<T>;

export class SetupView {
  private readonly root = byId("setup");
  private folder: string | null = null;
  private report: Report | null = null;
  private runtime: Runtime | "ask" | null = null;
  private chosen: Runtime | null = null; // the user's answer on the Runtime step
  private modelNeeded = false;
  private profile = false;
  private output: HTMLPreElement | null = null;

  constructor() {
    api.onSetupLine((line) => {
      if (!this.output) return;
      this.output.textContent += `${line}\n`;
      this.output.scrollTop = this.output.scrollHeight;
    });
    void this.begin();
  }

  private async begin(): Promise<void> {
    this.folder = await call<string | null>("find");
    await this.advance();
  }

  private concrete(): Runtime | null {
    return this.chosen ?? (this.runtime === "claude" || this.runtime === "opencode" ? this.runtime : null);
  }

  /** Takes in a hw-setup run's report and what follows from it. */
  private async took(report: Report): Promise<void> {
    this.report = report;
    this.runtime = this.chosen ?? (await call<Runtime | "ask">("runtime", report));
    const runtime = this.concrete();
    this.modelNeeded = runtime ? await call<boolean>("modelNeeded", runtime) : false;
    this.profile = await call<boolean>("profile");
  }

  private async advance(): Promise<void> {
    if (this.folder && !this.report) {
      this.screen("tools", "Checking your tools", "Herdwright needs herdr, git, gh, python3 and Claude Code or OpenCode.");
      this.output = this.root.appendChild(element("pre", "output"));
      await this.took(await call<Report>("check", this.concrete()));
    }
    if (this.report?.held) return this.heldStep(this.report.held);
    const step = nextStep({ folder: this.folder, report: this.report, runtime: this.runtime, modelNeeded: this.modelNeeded, profile: this.profile });
    if (step === "folder") this.folderStep();
    else if (step === "runtime") this.runtimeStep();
    else if (step === "tools") this.toolsStep(this.report!);
    else if (step === "model") await this.modelStep();
    else if (step === "name") this.nameStep();
    else await call("finish");
  }

  private folderStep(): void {
    this.screen("folder", "Where is Herdwright?", "No Herdwright folder was found at ~/herdwright. Pick yours, or fetch it there.");
    const problem = this.problem();
    const output = element("pre", "output");
    output.hidden = true;
    const done = async (result: { folder: string } | { problem: string } | null) => {
      if (!result) return;
      if ("problem" in result) problem.textContent = result.problem;
      else {
        this.folder = result.folder;
        await this.advance();
      }
    };
    this.actions(
      this.button("Pick folder…", "primary", async () => done(await call("pick"))),
      this.button("Fetch it to ~/herdwright", "", async () => {
        output.hidden = false;
        this.output = output;
        await done(await call("clone"));
      }),
    );
    this.root.append(problem, output);
  }

  /** The folder's profile is in use: setup changes nothing in it. The main view's chat offers the take-over. */
  private heldStep(held: string): void {
    this.screen("tools", "This profile is in use", `${held} Setup changes nothing while it runs. Open Herdwright read-only; its chat offers to take over.`);
    this.actions(
      this.button("Open read-only", "primary", async () => {
        await call("finish");
      }),
    );
  }

  private runtimeStep(): void {
    this.screen("runtime", "Which runtime?", "Herdwright and its workers run on one of them. Setup installs it if it is missing.");
    const choices = element("div", "choices");
    const options: [Runtime, string][] = [
      ["claude", "Claude Code"],
      ["opencode", "OpenCode"],
    ];
    for (const [value, label] of options) {
      const row = element("label");
      const input = element("input");
      Object.assign(input, { type: "radio", name: "runtime", value, checked: value === "claude" });
      row.append(input, element("span", undefined, label));
      choices.append(row);
    }
    this.root.append(choices);
    this.actions(
      this.button("Continue", "primary", async () => {
        this.chosen = (choices.querySelector("input:checked") as HTMLInputElement).value as Runtime;
        this.runtime = this.chosen;
        this.report = null; // checked again with the runtime named
        await this.advance();
      }),
    );
  }

  private toolsStep(report: Report): void {
    const missing = report.missing.length + report.failed.length > 0;
    this.screen(
      "tools",
      missing ? "Some tools are missing" : "One more thing",
      missing
        ? "Install them now, in one go. Each line below is what setup runs; nothing is installed until you agree."
        : "A sign-in is left. Finish it, then check again.",
    );
    const output = element("pre", "output");
    output.textContent = [
      ...report.ok.map((l) => `ok       ${l}`),
      ...report.missing.map((m) => `MISSING  ${m.what}${m.install.length ? `\n         install: ${m.install.join(" or ")}` : ""}`),
      ...report.failed.map((l) => `FAILED   ${l}`),
    ].join("\n");
    this.root.append(output);
    this.output = output;
    for (const command of report.leftForYou) {
      const box = element("p", "left");
      box.append("Left for you: run ", element("code", undefined, command), " in a terminal.");
      this.root.append(box);
    }
    const check = this.button("Check again", missing ? "" : "primary", async () => {
      this.report = null;
      await this.advance();
    });
    if (!missing) return this.actions(check);
    this.actions(
      this.button("Install what is missing", "primary", async () => {
        output.textContent += "\n\n";
        await this.took(await call<Report>("install", this.concrete()));
        await this.advance();
      }),
      check,
    );
  }

  private async modelStep(): Promise<void> {
    this.screen("model", "Which model?", "OpenCode needs one model for Herdwright and its workers. You can change it later with bin/hw configure.");
    const models = await call<string[]>("models");
    const list = element("select");
    list.setAttribute("aria-label", "Model");
    for (const model of models) list.append(Object.assign(element("option", undefined, model), { value: model }));
    const variant = element("input");
    Object.assign(variant, { type: "text", placeholder: "Variant (optional, e.g. high)" });
    variant.setAttribute("aria-label", "Variant");
    const problem = this.problem();
    this.root.append(list, variant, problem);
    this.actions(
      this.button("Use this model", "primary", async () => {
        const stored = await call<{ code: number; output: string }>("storeModel", list.value, variant.value.trim() || null);
        if (stored.code !== 0) return void (problem.textContent = stored.output.trim());
        this.modelNeeded = false;
        await this.advance();
      }),
    );
  }

  private nameStep(): void {
    this.screen("name", "Names", "Your short name makes your profile; the assistant's name is what you call it (blank keeps the default).");
    const user = Object.assign(element("input"), { type: "text", placeholder: "Your short name, e.g. sam", autocomplete: "off" });
    user.setAttribute("aria-label", "Your short name");
    const assistant = Object.assign(element("input"), { type: "text", placeholder: "The assistant's name (optional)", autocomplete: "off" });
    assistant.setAttribute("aria-label", "The assistant's name");
    const problem = this.problem();
    this.root.append(user, assistant, problem);
    this.actions(
      this.button("Make my profile", "primary", async () => {
        const result = await call<{ problem: string } | null>("makeProfile", user.value, assistant.value);
        if (result) return void (problem.textContent = result.problem);
        this.profile = true;
        await this.advance();
      }),
    );
  }

  /** Clears the screen and draws the step list, the heading and its one sentence. */
  private screen(step: Step, heading: string, sentence: string): void {
    this.output = null;
    const steps = element("ol", "steps");
    for (const [id, label] of STEPS) {
      if (id === "model" && this.concrete() !== "opencode") continue;
      const item = element("li", undefined, label);
      if (id === step) item.setAttribute("aria-current", "step");
      steps.append(item);
    }
    this.root.replaceChildren(steps, element("h1", undefined, heading), element("p", undefined, sentence));
  }

  private problem(): HTMLElement {
    const problem = element("p", "problem");
    problem.setAttribute("aria-live", "polite");
    return problem;
  }

  private actions(...buttons: HTMLButtonElement[]): void {
    const row = element("div", "actions");
    row.append(...buttons);
    this.root.append(row);
  }

  private button(label: string, className: string, onClick: () => Promise<void>): HTMLButtonElement {
    const button = element("button", className || undefined, label);
    button.type = "button";
    button.addEventListener("click", () => {
      for (const b of this.root.querySelectorAll("button")) b.disabled = true;
      void onClick().finally(() => {
        for (const b of this.root.querySelectorAll("button")) b.disabled = false;
      });
    });
    return button;
  }
}
