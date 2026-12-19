// T464: files given to the assistant in the chat. It reads them by path, so the message carries their paths (D2).
import type { Attachment } from "../shared/types.ts";

/** The text, then one `Attached: <absolute path>` line per file, unquoted (D2); a folder like a file (D5). */
export function messageWithFiles(text: string, files: Attachment[]): string {
  const lines = files.map((file) => `Attached: ${file.path}`).join("\n");
  return [text, lines].filter(Boolean).join("\n\n");
}

/** The files attached to the message being written, in the order given, each once. */
export class PendingFiles {
  files: Attachment[] = [];

  add(files: Attachment[]): void {
    for (const file of files) if (!this.files.some((had) => had.path === file.path)) this.files.push(file);
  }

  remove(path: string): void {
    this.files = this.files.filter((file) => file.path !== path);
  }

  clear(): void {
    this.files = [];
  }
}
