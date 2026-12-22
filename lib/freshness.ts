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

/* Next's fetch `revalidate` serves the expired answer first and refreshes
 * behind it, so the first visitor after a quiet spell can get readings from
 * yesterday. This waits for a new answer instead. Only `keep`-able values are
 * remembered, so a failure is retried on the next call. */
export async function remember<T>(
  key: string,
  ttlMs: number,
  load: () => Promise<T>,
  keep: (value: T) => boolean,
): Promise<T> {
  const now = Date.now();
  const hit = store.get(key);
  if (hit && hit.until > now) return hit.value as T;
  const value = await load();
  if (keep(value)) {
    store.forEach((v, k) => v.until <= now && store.delete(k));
    store.set(key, { until: Date.now() + ttlMs, value });
  }
  return value;
}
