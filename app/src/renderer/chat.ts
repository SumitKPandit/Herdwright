// The conversation: the user's messages and the coordinator's turns in a reading column, notices, the quiet activity
// line (a wake turn's replies, folded) with the board's finished tasks, permission requests (T434 D4) and the composer.
import { ActivityModel, clock, type ActivityGroup, type BoardColumn } from "./activity.ts";
import { api, byId, element, type ShownEvent } from "./api.ts";
import { notSentNotice, waitingHeading } from "./inbox.ts";
import { Permissions } from "./permissions.ts";
import { PlanApproval, ReplyQuestion } from "./reply-question.ts";
import { stepWords, type LineStep } from "./step-words.ts";
import { ModelPickerView } from "./model-picker-view.ts";
import { TAKE_OVER } from "../shared/messages.ts";
import type { Attachment, PermissionRequest } from "../shared/types.ts";
import { PendingFiles } from "./attachments.ts";

export type ChatEvents = {
  reply(text: string, wake: boolean): void; // a reply arrived: the inbox marks the conversation row
};

export class ChatView {
  private readonly turns = byId<HTMLOListElement>("turns");
  private readonly scroller = byId("chat-scroll");
  private readonly waiting = new Map<number, HTMLLIElement>(); // messages not delivered yet, by id
  private readonly assistant: string;
  private readonly events: ChatEvents;
  private wake = false;
  private line: HTMLLIElement | null = null; // what the assistant does now, while a turn runs (T430)
  private step: LineStep = { kind: "working" };
  private readonly permissions = new Permissions();
  private readonly asked = new Map<string, HTMLLIElement>(); // each permission request's message, by id
  private readonly questions = new WeakMap<Element, ReplyQuestion>(); // a reply's question blocks, by element
  private readonly activity = new ActivityModel();
  private readonly logLines = new Map<ActivityGroup, HTMLLIElement>(); // each folded line, by its group
  private readonly picker = new ModelPickerView();
  private readonly pending = new PendingFiles(); // T464: files to go with the next message
  lastReply: string | null = null;

  constructor(assistant: string, events: ChatEvents) {
    this.assistant = assistant;
    this.events = events;
    const box = byId<HTMLTextAreaElement>("message");
    byId("empty-line").textContent = `Ask ${assistant} anything.`; // Q1203; what needs the user comes here when they ask (T434)
    box.placeholder = `Message ${assistant}`;
    byId("message-label").textContent = `Message to ${assistant}`;
    byId<HTMLFormElement>("composer").addEventListener("submit", (event) => {
      event.preventDefault();
      void this.submit(box);
    });
    this.turns.addEventListener("click", (event) => void this.answer(event.target as Element));
    byId("attach").addEventListener("click", async () => this.attach(await api.pickFiles()));
    box.addEventListener("paste", (event) => this.paste(event));
    this.takeDrops(byId("conversation"));
    box.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        void this.submit(box);
      }
    });
  }

  show(event: ShownEvent): void {
    switch (event.type) {
      case "state":
        this.picker.setReplying(event.state === "working");
        if (event.state === "working") {
          if (!this.line) this.step = { kind: "working" };
          this.drawLine(true);
        } else {
          this.line?.remove();
          this.line = null;
        }
        break;
      case "step":
        this.step = event.step;
        this.drawLine();
        break;
      case "permission":
        this.permissions.add(event.request);
        this.permissionMessage(event.request);
        this.permissionsChanged();
        break;
      case "permission-closed":
        this.permissions.close(event.id);
        const item = this.asked.get(event.id);
        item?.querySelector(".actions")?.remove();
        if (item && !item.querySelector(".answered")) item.append(element("p", "answered", "Closed."));
        this.asked.delete(event.id);
        this.permissionsChanged();
        break;
      case "turn":
        this.step = { kind: "working" }; // a turn after a queued message: no idle between, the line stays
        this.drawLine();
        this.wake = event.wake;
        this.activity.turnStarted(event.wake);
        this.lastReply = null;
        break;
      case "reply": {
        const group = this.activity.reply(event.text);
        // each reply is a new message, below anything the user sent: a shown message never changes (T432)
        const body = group ? this.logEntry(group) : this.addTurn("coordinator", this.assistant);
        body.insertAdjacentHTML("beforeend", event.html ?? "");
        body.querySelectorAll<HTMLElement>("[data-plan]").forEach((place) => this.readPlan(place));
        this.lastReply = event.text;
        this.events.reply(event.text, this.wake);
        break;
      }
      case "user": {
        this.activity.userSent();
        const item = this.addItem("turn user", "You");
        if (event.text) item.append(element("p", "bubble", event.text));
        if (event.files?.length) item.append(this.chips(event.files, false));
        if (event.queued) {
          item.classList.add("queued");
          this.waiting.set(event.id, item);
          this.heading(item);
          this.placeLine(); // above it: the running turn keeps the line
        }
        break;
      }
      case "delivered": {
        const item = this.waiting.get(event.id);
        this.waiting.delete(event.id);
        item?.classList.remove("queued");
        if (item) item.querySelector(".who")!.textContent = "You";
        this.placeLine();
        break;
      }
      case "notice":
        this.notice(event.text, event.takeOver);
        break;
      case "model":
        this.picker.show(event);
        return;
      case "model-waiting":
        this.picker.wait(event.waiting);
        return;
      default:
        return;
    }
    this.scroller.scrollTop = this.scroller.scrollHeight;
  }

  /** The board was read: a task newly in its Done column is one line in the chat (Q2a). */
  boardRead(columns: BoardColumn[]): void {
    const lines = this.activity.done(columns);
    for (const line of lines) {
      const at = line.indexOf(":") + 1; // "T325 is done:" in bold, then the title
      const text = element("p");
      text.append(element("b", undefined, line.slice(0, at)), line.slice(at));
      this.addItem("turn done", "Herdwright").append(text);
    }
    if (lines.length) this.scroller.scrollTop = this.scroller.scrollHeight;
  }

  /** The body of the newest entry in its folded line, made when it arrives; the line's summary redrawn. */
  private logEntry(group: ActivityGroup): HTMLElement {
    let line = this.logLines.get(group);
    if (!line) {
      line = this.addItem("turn activity", this.assistant);
      const details = element("details");
      details.append(element("summary"), element("ol"));
      details.addEventListener("toggle", () => details.open && details.scrollIntoView({ block: "nearest" })); // the opened entries in view (QA S1576 6)
      line.append(details);
      this.logLines.set(group, line);
    }
    const entry = group.entries.at(-1)!;
    const body = element("div", "body prose");
    const item = element("li");
    item.append(element("time", undefined, clock(entry.time)), body);
    line.querySelector("ol")!.append(item);
    const fold = this.activity.fold(group);
    const summary = line.querySelector("summary")!;
    const icon = byId<HTMLTemplateElement>("fold-icon").content.cloneNode(true);
    summary.replaceChildren(
      icon,
      element("b", undefined, fold.label),
      ` · ${fold.count}`,
      element("time", undefined, fold.from === fold.to ? fold.from : `${fold.from}–${fold.to}`),
    );
    return body;
  }

  /** How many permission requests wait on the user: the Dock badge counts them (T453 Q1367). */
  get openPermissions(): number {
    return this.permissions.open.length;
  }

  /** A permission request opened or closed: waiting messages say what they wait on (Q8), the status line too. */
  private permissionsChanged(): void {
    for (const item of this.waiting.values()) this.heading(item);
    this.drawLine();
  }

  /** The coordinator is stopped until the user answers: shown at once, unasked (T434 D4). */
  private permissionMessage(request: PermissionRequest): void {
    const item = this.addItem("turn permission", this.assistant);
    item.append(element("p", "lead", `Asks to use ${request.tool}`), element("pre", "input", request.input));
    const actions = element("div", "actions");
    const answer = (allow: boolean) => {
      actions.querySelectorAll("button").forEach((b) => (b.disabled = true));
      item.append(element("p", "answered", allow ? "You allowed it." : "You denied it."));
      void api.answerPermission(request.id, allow);
    };
    for (const [label, allow] of [
      ["Allow", true],
      ["Deny", false],
    ] as const) {
      const button = element("button", allow ? "primary" : undefined, label);
      button.type = "button";
      button.addEventListener("click", () => answer(allow));
      actions.append(button);
    }
    item.append(actions);
    this.asked.set(request.id, item);
  }

  /** A `plan T<n>` block: the plan awaiting approval, read from the board and formatted (T434 Story 3). */
  private readPlan(place: HTMLElement): void {
    const task = place.dataset.plan!;
    void api
      .board(`/plan/${task}`)
      .then(async (answer) => {
        if (!answer.ok) return void place.replaceChildren(element("p", "state-note", `${task}'s plan is no longer waiting for approval.`));
        const plan = element("div", "prose");
        plan.innerHTML = await api.renderCard(answer.body);
        place.replaceChildren(plan);
      })
      .catch(() => place.replaceChildren(element("p", "state-note", `${task}'s plan could not be read.`)));
  }

  /** A click in a reply's question block: an option, or Send under the free-text box (plan T422, Q1a). */
  private async answer(target: Element): Promise<void> {
    const button = target.closest("button");
    const block = button?.closest(".question");
    if (!button || !block) return;
    let question = this.questions.get(block);
    if (!question) {
      const task = block.getAttribute("data-approve");
      question = task ? new PlanApproval(task) : new ReplyQuestion(block.getAttribute("data-question") ?? "", block.getAttribute("data-question-id"));
      this.questions.set(block, question);
    }
    const box = block.querySelector("textarea")!;
    const result = button.hasAttribute("data-own") ? question.write(box.value) : question.pick(button.dataset.answer ?? "");
    if ("problem" in result) {
      block.querySelector(".problem")!.textContent = result.problem;
      return;
    }
    const controls = block.querySelectorAll<HTMLButtonElement | HTMLTextAreaElement>("button, textarea");
    const enable = (on: boolean) => controls.forEach((control) => (control.disabled = !on));
    enable(false); // one answer: no second click while it is sent
    if (!(await api.send(result.send))) {
      question.notSent(); // the typed words stay in the box, as the composer keeps them (review S1571)
      enable(true);
      block.querySelector(".problem")!.textContent = notSentNotice(this.assistant);
      return;
    }
    block.querySelector(".problem")!.textContent = "";
    block.append(element("p", "answered", `You answered: ${question.answer}`));
  }

  private heading(item: HTMLLIElement): void {
    const who = item.querySelector(".who")!;
    const text = waitingHeading(this.assistant, this.permissions.open.length > 0);
    const link = "permission request";
    if (!text.endsWith(link)) return void (who.textContent = text);
    const select = element("a", undefined, link);
    select.href = "#";
    select.addEventListener("click", (event) => {
      event.preventDefault();
      this.asked.get(this.permissions.open[0]?.id ?? "")?.scrollIntoView({ block: "nearest" });
    });
    who.replaceChildren(text.slice(0, -link.length), select);
  }

  private async submit(box: HTMLTextAreaElement): Promise<void> {
    const text = box.value.trim();
    const files = this.pending.files;
    if (!text && !files.length) return;
    box.value = "";
    this.setPending([]);
    if (await api.send(text, files)) return;
    if (!box.value) box.value = text; // never lose what the user typed (QA S1561 G1)
    this.attach(files); // nor what they attached
    this.notice(notSentNotice(this.assistant), false);
  }

  /** T464: files picked, dropped or pasted join the ones waiting for the next message. */
  private attach(files: Attachment[]): void {
    this.pending.add(files);
    this.setPending(this.pending.files);
  }

  private setPending(files: Attachment[]): void {
    if (!files.length) this.pending.clear();
    const list = byId("pending");
    list.replaceWith(Object.assign(this.chips(files, true), { id: "pending", hidden: !files.length }));
  }

  /** A list of chips: a thumbnail or an icon, the name, and on a pending one a remove button. */
  private chips(files: Attachment[], removable: boolean): HTMLUListElement {
    const list = element("ul", "chips");
    list.setAttribute("aria-label", removable ? "Files to send" : "Files sent");
    for (const file of files) {
      const chip = element("li", "chip");
      chip.dataset.kind = file.kind;
      let thumb: HTMLElement;
      if (file.thumbnail) {
        thumb = element("img", "thumb");
        (thumb as HTMLImageElement).src = file.thumbnail;
        (thumb as HTMLImageElement).alt = "";
      } else {
        thumb = element("span", "thumb");
        thumb.append(byId<HTMLTemplateElement>(file.kind === "folder" ? "folder-icon" : "file-icon").content.cloneNode(true));
      }
      const name = element("span", "name", file.name);
      name.title = file.name;
      chip.append(thumb, name);
      if (removable) {
        const remove = element("button", "quiet remove");
        remove.type = "button";
        remove.setAttribute("aria-label", `Remove ${file.name}`);
        remove.append(byId<HTMLTemplateElement>("remove-icon").content.cloneNode(true));
        remove.addEventListener("click", () => {
          this.pending.remove(file.path);
          this.setPending(this.pending.files);
        });
        chip.append(remove);
      }
      list.append(chip);
    }
    return list;
  }

  /** An image on the clipboard is saved as a file and attached (D1); anything else pastes as the page pastes it. */
  private paste(event: ClipboardEvent): void {
    const images = [...(event.clipboardData?.files ?? [])].filter((file) => file.type.startsWith("image/"));
    if (!images.length) return;
    event.preventDefault();
    void Promise.all(images.map(async (file) => api.savePastedImage(new Uint8Array(await file.arrayBuffer())))).then((files) => this.attach(files));
  }

  /** Files dragged over the conversation show the drop state; dropped, they are attached, and the window stays. */
  private takeDrops(area: HTMLElement): void {
    const carriesFiles = (event: DragEvent) => event.dataTransfer?.types.includes("Files") ?? false;
    const over = (event: DragEvent) => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      area.classList.add("dropping");
    };
    area.addEventListener("dragenter", over);
    area.addEventListener("dragover", over);
    area.addEventListener("dragleave", (event) => {
      if (!area.contains(event.relatedTarget as Node | null)) area.classList.remove("dropping");
    });
    area.addEventListener("drop", async (event) => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      area.classList.remove("dropping");
      const paths = [...event.dataTransfer!.files].map((file) => api.pathForFile(file)).filter(Boolean);
      if (paths.length) this.attach(await api.describe(paths));
    });
  }

  private notice(text: string, takeOver: boolean): void {
    const item = this.addItem("turn notice", "Herdwright");
    item.append(element("p", "bubble", text));
    if (takeOver) {
      const button = element("button", "primary", "Take over");
      button.type = "button";
      button.addEventListener("click", () => {
        button.disabled = true;
        void api.send(TAKE_OVER);
      });
      item.append(button);
    }
  }

  private addTurn(kind: string, who: string): HTMLElement {
    const item = this.addItem(`turn ${kind}`, who);
    const body = element("div", "body prose");
    item.append(body);
    return body;
  }

  private addItem(className: string, who: string): HTMLLIElement {
    const item = element("li", className);
    item.append(element("p", "who", who));
    this.turns.append(item);
    this.placeLine();
    return item;
  }

  /** The status line's words: a permission it waits on, else the turn's latest step. Made only as a turn runs (D3). */
  private drawLine(make = false): void {
    if (!this.line) {
      if (!make) return;
      this.line = element("li", "status-line");
      this.line.setAttribute("role", "status");
      this.line.append(element("span", "words"));
    }
    const tool = this.permissions.open.at(-1)?.tool;
    const words = stepWords(tool ? { kind: "permission", tool } : this.step);
    const span = this.line.querySelector<HTMLElement>(".words")!;
    span.textContent = span.title = words;
    this.placeLine();
  }

  /** The line sits under the newest item that is not a queued message: the sent message, then the turn's latest reply,
   *  which lands below a message queued meanwhile (D3, D4, T432). */
  private placeLine(): void {
    if (!this.line) return;
    const last = [...this.turns.children].filter((item) => item !== this.line && !item.classList.contains("queued")).at(-1);
    this.turns.insertBefore(this.line, last ? last.nextSibling : this.turns.firstChild);
  }
}
