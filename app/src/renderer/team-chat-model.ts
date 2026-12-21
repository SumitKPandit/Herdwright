// T501: the Team chat page without the DOM: one channel with a post per task, and the thread of the post whose replies
// were clicked, shown on its right. The app keeps no chat rule: the posts, replies and counts come from `bin/hw chat`.
import type { TeamChatMessage, TeamChatPost } from "../shared/types.ts";
import type { FaceOf } from "./face-look.ts";

export type MessageShown = { key: string; face: FaceOf; name: string; text: string; time: string };
export type PostShown = MessageShown & { replies: string | null };

/** The clock ("HH:MM") for a message of today, the date ("YYYY-MM-DD") for an older one; `at` is local "YYYY-MM-DD HH:MM:SS". */
export function timeText(at: string, now: Date): string {
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  return at.slice(0, 10) === today ? at.slice(11, 16) : at.slice(0, 10);
}

export function messageShown(m: Omit<TeamChatMessage, "reply_to">, now: Date): MessageShown {
  return {
    key: String(m.id),
    face: { name: m.name, colour: m.colour, face: m.face ?? null, face_image: m.face_image ?? null },
    name: m.name,
    text: m.text,
    time: timeText(m.at, now),
  };
}

export function postShown(p: TeamChatPost, now: Date): PostShown {
  const replies = p.replies === 0 ? null : p.replies === 1 ? "1 reply" : `${p.replies} replies`;
  return { ...messageShown(p, now), key: p.task, replies };
}

export class TeamChatModel {
  openTask: string | null = null; // stays open when the page is left (a stand-in, plan D1)
  problem: string | null = null;
  posts: TeamChatPost[] | null = null; // null until the first read answers
  thread: TeamChatMessage[] = [];
  private visible = false;

  get state(): "reading" | "empty" | "ready" | "cannot-read" {
    return this.problem !== null ? "cannot-read" : this.posts === null ? "reading" : this.posts.length ? "ready" : "empty";
  }

  shown(visible: boolean): void {
    this.visible = visible;
  }

  open(task: string): void {
    if (task === this.openTask) return;
    this.openTask = task;
    this.thread = [];
  }

  close(): void {
    this.openTask = null;
    this.thread = [];
  }

  /** The board paths to read now: none while the page is away, the thread's only while one is open. */
  reads(): string[] {
    return this.visible ? ["/chat.json", ...(this.openTask ? [`/chat/${this.openTask}.json`] : [])] : [];
  }

  channelRead(posts: TeamChatPost[]): void {
    this.posts = posts;
    this.problem = null;
  }

  /** A thread's answer counts only while that task's thread is still the open one. */
  threadRead(task: string, messages: TeamChatMessage[]): void {
    if (task === this.openTask) this.thread = messages;
  }

  failed(problem: string): void {
    this.problem = problem;
  }
}
