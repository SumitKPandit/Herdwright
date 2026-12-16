// The window: the start screen, then the inbox (layout C); or the first-launch screens.
import { api, byId, type ShownEvent } from "./api.ts";
import { EarlyEvents } from "./inbox.ts";
import { InboxView } from "./inbox-view.ts";
import { SetupView } from "./setup-view.ts";
import { StartScreen } from "./start-screen.ts";
import type { MainView } from "../main/main-view.ts";

const THEME_KEY = "herdwright-app-theme";
const GETTING_READY = "Getting ready…";
const COULD_NOT = "Couldn't get ready.";
const LATE = "This is taking longer than usual.";

/** The start screen until the assistant can answer (T436), then the conversation; the first-launch screens without a profile. */
async function open(): Promise<void> {
  let early = new EarlyEvents<ShownEvent>(); // listening before ready(): nothing the coordinator says at start is lost
  let start = new StartScreen(() => draw());
  let view: MainView | null = null; // what the main process said to show
  let inbox: InboxView | null = null; // made with the first view, behind the start screen: it has read the board by the time it hears the first answer
  let conversing = false;
  api.onCoordinator((event) => {
    early.push(event);
    start.take(event);
  });
  const ready = await api.ready();
  if (ready.view === "setup") {
    byId("setup").hidden = false;
    new SetupView();
    return;
  }
  byId("start-again").addEventListener("click", async () => {
    early = new EarlyEvents(); // nothing of the failed try reaches the conversation
    start = new StartScreen(() => draw());
    view = { ...view!, problem: null, stopped: false }; // the new try may be ready before startAgain answers
    draw();
    show(await api.startAgain());
  });
  byId("start-anyway").addEventListener("click", () => converse());
  show(ready);

  function show(shown: MainView): void {
    view = shown;
    if (!inbox) themeSwitch();
    inbox ??= new InboxView(shown.assistant);
    document.title = byId("start-name").textContent = shown.assistant;
    if (shown.stopped && !shown.ready) start.fail(shown.problem ?? "");
    else draw();
  }

  function draw(): void {
    if (!view || conversing) return;
    if (view.ready || start.ready) return converse();
    const screen = byId("start");
    screen.hidden = false;
    screen.classList.toggle("failed", start.failed);
    byId("start-title").textContent = start.failed ? COULD_NOT : GETTING_READY;
    byId("start-doing").hidden = byId("start-late").hidden = start.failed;
    byId("start-doing").textContent = start.doing;
    byId("start-late").textContent = start.late ? LATE : "";
    byId("start-problem").hidden = !start.failed || !start.problem;
    byId("start-problem").textContent = start.problem;
    byId("start-actions").hidden = !start.failed;
    if (start.failed && !screen.contains(document.activeElement)) byId("start-again").focus();
  }

  function converse(): void {
    conversing = true;
    byId("start").hidden = true;
    byId("main").hidden = false;
    if (view!.problem) early.push({ type: "notice", text: view!.problem, takeOver: false });
    if (view!.stopped) early.push({ type: "state", state: "ended" });
    early.listen((event) => void inbox!.coordinatorEvent(event));
    byId("message").focus();
  }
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
