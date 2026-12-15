// The chat pane: the coordinator's turns down the centre, the user's messages, wakes and notices; the composer.
import { api, byId, element, type ShownEvent } from "./api.ts";
import { TAKE_OVER } from "../shared/messages.ts";

const STATES = { starting: "Starting", working: "Working", idle: "Idle", ended: "Stopped" } as const;

export class ChatView {
  private readonly turns = byId<HTMLOListElement>("turns");
  private readonly scroller = byId("chat-scroll");
  private readonly users = new Map<number, HTMLLIElement>();
  private current: HTMLElement | null = null;
  private readonly assistant: string;
  lastReply: string | null = null;

  constructor(assistant: string) {
    this.assistant = assistant;
    const box = byId<HTMLTextAreaElement>("message");
    box.placeholder = `Message ${assistant}`;
    byId("message-label").textContent = `Message to ${assistant}`;
    byId<HTMLFormElement>("composer").addEventListener("submit", (event) => {
      event.preventDefault();
      void this.submit(box);
    });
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
        byId("state").textContent = STATES[event.state];
        byId("working").textContent = event.state === "working" ? `${this.assistant} is working…` : "";
        break;
      case "turn":
        this.current = this.addTurn(event.wake ? "coordinator wake" : "coordinator", event.wake ? `${this.assistant}, woken by workers` : this.assistant);
        this.lastReply = null;
        break;
      case "reply": {
        const body = (this.current ??= this.addTurn("coordinator", this.assistant));
        const part = element("div");
        part.innerHTML = event.html ?? "";
        body.append(part);
        this.lastReply = event.text;
        break;
      }
      case "user": {
        const item = this.addItem(event.queued ? "turn user queued" : "turn user", event.queued ? "You, queued" : "You");
        item.append(element("p", "body", event.text));
        this.users.set(event.id, item);
        this.current = null;
        break;
      }
      case "delivered": {
        const item = this.users.get(event.id);
        item?.classList.remove("queued");
        if (item) item.querySelector(".who")!.textContent = "You";
        break;
      }
      case "notice":
        this.notice(event.text, event.takeOver);
        break;
    }
    this.scroller.scrollTop = this.scroller.scrollHeight;
  }

  private async submit(box: HTMLTextAreaElement): Promise<void> {
    const text = box.value.trim();
    if (!text) return;
    box.value = "";
    if (await api.send(text)) return;
    if (!box.value) box.value = text; // never lose what the user typed (QA S1561 G1)
    this.notice("Not sent: the coordinator has stopped. Your message is back in the box; quit and reopen the app to start it again.", false);
  }

  private notice(text: string, takeOver: boolean): void {
    const item = this.addItem("turn notice", "Herdwright");
    item.append(element("p", "body", text));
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
    const body = element("div", "body");
    item.append(body);
    return body;
  }

  private addItem(className: string, who: string): HTMLLIElement {
    const item = element("li", className);
    item.append(element("p", "who", who));
    this.turns.append(item);
    return item;
  }
}
