// Light or dark before the first paint: the saved choice, else the system's (as the board does).
const THEME_KEY = "herdwright-app-theme";
try {
  document.documentElement.dataset.theme = localStorage.getItem(THEME_KEY)
    || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
} catch {
  document.documentElement.dataset.theme = "light";
}
