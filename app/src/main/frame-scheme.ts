// The reply frame's own files, through an app-private scheme (plan T422, Q1200): a sandboxed frame has an opaque
// origin, and Chromium refuses it files from file:. The scheme serves exactly three files from the app, by name; any
// other path is 404, so nothing is looked up from the URL. The frame page's CSP comes as a header: inline scripts run
// (an html block may carry its own JS); the seal is the sandbox (no allow-same-origin) and no network, frames or forms.
import type { Protocol } from "electron";
import { readFile } from "node:fs/promises";
import { join } from "node:path";

export const FRAME_SCHEME = "herdwright-frame";
export const FRAME_PAGE = `${FRAME_SCHEME}://frame/frame.html`;
export const FRAME_CSP = `default-src 'none'; script-src ${FRAME_SCHEME}: 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; form-action 'none'`;
export const FRAME_PRIVILEGES = { scheme: FRAME_SCHEME, privileges: { standard: true, secure: true } };

const FILES: Record<string, string> = { "frame.html": "text/html", "frame.js": "text/javascript", "mermaid.min.js": "text/javascript" };

export async function frameResponse(url: string, dir: string): Promise<Response> {
  const { protocol, host, pathname } = new URL(url);
  const name = pathname.slice(1);
  if (protocol !== `${FRAME_SCHEME}:` || host !== "frame" || !Object.hasOwn(FILES, name)) {
    return new Response("Not found", { status: 404 });
  }
  const headers: Record<string, string> = { "Content-Type": `${FILES[name]}; charset=utf-8` };
  if (name === "frame.html") headers["Content-Security-Policy"] = FRAME_CSP;
  return new Response(await readFile(join(dir, name)), { headers });
}

/** Call once the app is ready; FRAME_PRIVILEGES must be registered before. */
export function serveFrames(protocol: Pick<Protocol, "handle">, dir: string): void {
  protocol.handle(FRAME_SCHEME, (request) => frameResponse(request.url, dir));
}
