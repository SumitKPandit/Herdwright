// Light or dark before the first paint: the saved choice, else the system's (as the board does). Plain JavaScript,
// copied as it is: tsc would make it a module, and index.html must load it as a classic script before the page paints.
const THEME_KEY = "herdwright-app-theme";
try {
  document.documentElement.dataset.theme = localStorage.getItem(THEME_KEY)
    || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
} catch {
  document.documentElement.dataset.theme = "light";
}
