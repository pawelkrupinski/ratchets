// What the page says about a failure it handles: the source it lost and why, once, where the outcome is known.
export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function warn(what: string, error: unknown): void {
  console.warn(`ratchets-web: ${what}: ${messageOf(error)}`);
}
