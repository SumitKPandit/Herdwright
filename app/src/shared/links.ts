// A link the app may hand to the system browser: http or https only (the window, the main process and reply frames).
export const isWebLink = (url: string) => /^https?:\/\//.test(url);
/** The window's event: a reply frame holds focus the user did not give it, give it back (main/frame-focus.ts). */
export const FOCUS_BACK = "herdwright:focus-back";