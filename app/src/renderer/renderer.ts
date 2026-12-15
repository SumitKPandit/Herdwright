// The window: the main view's three panes, or the first-launch screens.
import { api, byId } from "./api.ts";
import { ChatView } from "./chat.ts";
import { NeedsView } from "./needs-view.ts";
import { SetupView } from "./setup-view.ts";
import { WorkersView } from "./workers-view.ts";

const THEME_KEY = "herdwright-app-theme";

async function open(): Promise<void> {
  const ready = await api.ready();
  if (ready.view === "setup") {
    byId("setup").hidden = false;
    new SetupView();
    return;
  }
  byId("main").hidden = false;
  byId("assistant").textContent = ready.assistant;
  document.title = ready.assistant;
  const chat = new ChatView(ready.assistant);
  const needs = new NeedsView(ready.assistant);
  new WorkersView();
  api.onCoordinator((event) => {
    chat.show(event);
    void needs.coordinatorEvent(event, chat.lastReply);
  });
  if (ready.problem) chat.show({ type: "notice", text: ready.problem, takeOver: false });
  if (ready.stopped) chat.show({ type: "state", state: "ended" });
  themeSwitch();
}

function themeSwitch(): void {
  const button = byId<HTMLButtonElement>("theme");
  const label = () => {
    const dark = document.documentElement.dataset.theme === "dark";
    button.textContent = dark ? "Light" : "Dark";
    button.setAttribute("aria-pressed", String(dark));
  };
  label();
  button.addEventListener("click", () => {
    const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem(THEME_KEY, theme);
    } catch {
      // not remembered: the window still switches
    }
    label();
  });
}

void open();
