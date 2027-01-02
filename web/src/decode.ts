// What came from outside the program (a file, gh's answer) is typed only once every field its type promises was looked at: a guard
// per shape, built from these. A guard that fails names the field's path in `failed`.
export type Guard<T> = (value: unknown, failed?: string[]) => value is T;

export const isString = (value: unknown): value is string => typeof value === "string";
export const isNumber = (value: unknown): value is number => typeof value === "number";
export const isBoolean = (value: unknown): value is boolean => typeof value === "boolean";

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function holds(key: string, value: unknown, guard: Guard<unknown>, failed?: string[]): boolean {
  if (guard(value, failed)) return true;
  failed?.unshift(key);
  return false;
}

export function literal<const T extends string>(...allowed: T[]): Guard<T> {
  return (value): value is T => allowed.some((each) => each === value);
}

export function nullable<T>(guard: Guard<T>): Guard<T | null> {
  return (value, failed): value is T | null => value === null || guard(value, failed);
}

export function optional<T>(guard: Guard<T>): Guard<T | undefined> {
  return (value, failed): value is T | undefined => value === undefined || guard(value, failed);
}

export function listOf<T>(guard: Guard<T>): Guard<T[]> {
  return (value, failed): value is T[] => Array.isArray(value) && value.every((item, index) => holds(String(index), item, guard, failed));
}

export function dictionaryOf<T>(guard: Guard<T>): Guard<Record<string, T>> {
  return (value, failed): value is Record<string, T> => isRecord(value) && Object.entries(value).every(([key, item]) => holds(key, item, guard, failed));
}

/** An object holding every field of `T`, each under its own guard; other fields stay as they are. */
export function shape<T>(fields: { [K in keyof T]-?: Guard<T[K]> }): Guard<T> {
  const guards = Object.entries<Guard<unknown>>(fields);
  return (value, failed): value is T => isRecord(value) && guards.every(([key, guard]) => holds(key, value[key], guard, failed));
}

/** `value` as `guard` types it; an Error naming `what` and the first field that did not hold. */
export function decoded<T>(value: unknown, guard: Guard<T>, what: string): T {
  const failed: string[] = [];
  if (guard(value, failed)) return value;
  throw new Error(`${what}: ${failed.join(".") || "the document"} is not as expected`);
}

export function decodeJson<T>(text: string, guard: Guard<T>, what: string): T {
  const value: unknown = JSON.parse(text);
  return decoded(value, guard, what);
}
