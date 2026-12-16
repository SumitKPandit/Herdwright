// A link the app may hand to the system browser: http or https only (the window and the main process).
export const isWebLink = (url: string) => /^https?:\/\//.test(url);
