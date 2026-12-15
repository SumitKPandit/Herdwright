// A link the app may hand to the system browser: http or https only (the window, the main process and reply frames).
export const isWebLink = (url: string) => /^https?:\/\//.test(url);
