// The coordinator's open permission requests, without the DOM: it is stopped until each is answered (T434 D4).
import type { PermissionRequest } from "../shared/types.ts";

export class Permissions {
  private readonly asks: PermissionRequest[] = [];

  get open(): PermissionRequest[] {
    return [...this.asks];
  }

  add(request: PermissionRequest): void {
    this.asks.push(request);
  }

  close(id: string): void {
    const at = this.asks.findIndex((p) => p.id === id);
    if (at >= 0) this.asks.splice(at, 1);
  }
}
