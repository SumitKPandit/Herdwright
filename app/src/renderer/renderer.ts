// The window: the inbox (layout C), or the first-launch screens.
import { api, byId, type ShownEvent } from "./api.ts";
import { EarlyEvents } from "./inbox.ts";
import { InboxView } from "./inbox-view.ts";
import { SetupView } from "./setup-view.ts";

const THEME_KEY = "herdwright-app-theme";

async function open(): Promise<void> {
  const early = new EarlyEvents<ShownEvent>(); // listening before ready(): nothing the coordinator says at start is lost
  api.onCoordinator((event) => early.push(event));
  const ready = await api.ready();
  if (ready.view === "setup") {
    byId("setup").hidden = false;
    new SetupView();
    return;
  }
  byId("main").hidden = false;
  document.title = ready.assistant;
  const inbox = new InboxView(ready.assistant);
  if (ready.problem) early.push({ type: "notice", text: ready.problem, takeOver: false });
  if (ready.stopped) early.push({ type: "state", state: "ended" });
  early.listen((event) => void inbox.coordinatorEvent(event));
  themeSwitch();
}

function themeSwitch(): void {
  const button = byId<HTMLButtonElement>("theme");
  const label = () => {
    const dark = document.documentElement.dataset.theme === "dark";
    button.setAttribute("aria-label", dark ? "Light theme" : "Dark theme");
    button.title = dark ? "Light theme" : "Dark theme";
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
