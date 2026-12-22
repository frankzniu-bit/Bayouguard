/* How old a sensor reading may be, and a short-lived cache that never hands
 * out an expired answer. */

const HOUR_MS = 3_600_000;

/** Working gauges report within about two hours. Past this, treat one as stuck. */
export const MAX_READING_AGE_MS = 6 * HOUR_MS;

/** Age in ms, or null when the reading has no usable timestamp. */
export function readingAge(readAt: string | undefined, now: number): number | null {
  const t = readAt ? Date.parse(readAt) : NaN;
  return Number.isFinite(t) ? Math.max(0, now - t) : null;
}

/** An undated reading isn't called stale: we can't tell. */
export function isStaleReading(readAt: string | undefined, now: number): boolean {
  const age = readingAge(readAt, now);
  return age != null && age > MAX_READING_AGE_MS;
}

const store = new Map<string, { until: number; value: unknown }>();
const pending = new Map<string, { since: number; value: Promise<unknown> }>();
/* A frozen serverless instance can thaw holding a request whose connection
 * died long ago, so only a recent one is worth waiting on. */
const JOIN_MS = 5_000;

/* Next's fetch `revalidate` serves the expired answer first and refreshes
 * behind it, so the first visitor after a quiet spell can get readings from
 * yesterday. This waits for a new answer instead. Only `keep`-able values are
 * remembered, so a failure is retried on the next call. Callers that arrive
 * while a request is running share it. Age counts from when the request was
 * sent, so nothing is handed out more than `ttlMs` after we asked for it. */
export async function remember<T>(
  key: string,
  ttlMs: number,
  load: () => Promise<T>,
  keep: (value: T) => boolean,
): Promise<T> {
  const now = Date.now();
  const hit = store.get(key);
  if (hit && hit.until > now) return hit.value as T;
  const running = pending.get(key);
  if (running && now - running.since < JOIN_MS) return running.value as Promise<T>;

  const until = now + ttlMs;
  const value = load()
    .then((v) => {
      const done = Date.now();
      // A slow request must not replace the answer to a later one.
      if (keep(v) && until > done && until >= (store.get(key)?.until ?? 0)) {
        store.forEach((old, k) => old.until <= done && store.delete(k));
        store.set(key, { until, value: v });
      }
      return v;
    })
    .finally(() => {
      if (pending.get(key)?.value === value) pending.delete(key);
    });
  pending.set(key, { since: now, value });
  return value;
}
