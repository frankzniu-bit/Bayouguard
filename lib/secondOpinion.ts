/* Our own 6-hour flood forecast for 17 sensors, published hourly as one JSON
 * file: a second opinion on the backend's risk tier. The rules for using it
 * are in lib/drive.ts. Off, with no request sent, unless SECOND_OPINION_URL
 * is set, and ignored unless the file marks itself live. Server-only. */

import type { ForecastStatus, SecondOpinion } from './types';
import { MAX_READING_AGE_MS, readingAge, remember } from './freshness';
import { haversine } from './geo';

interface ForecastSensor {
  lat?: number;
  lng?: number;
  /** When the forecast's own reading was taken: UTC, with no zone suffix. */
  t?: string;
  ours?: unknown;
  /** Chance of reaching flood-watch level within 6 hours, 0 to 1. Null once the
   * water is there: a "likely" with a null chance is an earlier one being held. */
  p_flood?: unknown;
}

export interface ForecastFile {
  expires?: string;
  sensors: Array<ForecastSensor | null>;
}

/** The file and the app use different sensor ids, so a sensor is matched by place. */
const SAME_SPOT_MILES = 0.3 / 1.609;
/* The forecast covers 6 hours from its reading, not from now. Past this, less
 * than half of that is still ahead: too little to call the water calm. */
export const MAX_CALM_AGE_MS = 3 * 3_600_000;
/* Replayed on 2015-2026 storms, with HIGH water that wasn't rising: a flood
 * followed 2.9% of all calm hours, but 1.1% of those under this chance. */
const MAX_CALM_CHANCE = 0.05;

/** 'off' when the setting is unset; null when the file can't be reached or read. */
export function getForecastFile(): Promise<ForecastFile | 'off' | null> {
  const url = process.env.SECOND_OPINION_URL;
  if (!url) return Promise.resolve('off');
  // The inner one also remembers a failure, so a service that hangs doesn't slow every lookup.
  const load = () => remember('second-opinion:any', 30_000, () => loadFile(url), () => true);
  return remember('second-opinion', 60_000, load, (f) => f !== null);
}

async function loadFile(url: string): Promise<ForecastFile | null> {
  try {
    const res = await fetch(url, { cache: 'no-store', signal: AbortSignal.timeout(5_000) });
    if (!res.ok) return null;
    const data = await res.json();
    return data?.status === 'live' && Array.isArray(data.sensors) ? data : null;
  } catch {
    return null;
  }
}

/** What the forecast says about the gauge at this spot, null when it has nothing
 * usable, and how the asking went. */
export function opinionAt(
  file: ForecastFile | 'off' | null,
  lat: number,
  lng: number,
  now: number,
): { ours: SecondOpinion | null; status: ForecastStatus } {
  if (file === 'off') return { ours: null, status: 'off' };
  const unavailable = { ours: null, status: 'unavailable' } as const;
  if (!file || !(Date.parse(file.expires ?? '') > now)) return unavailable;
  const [match] = file.sensors
    .flatMap((s) => (s ? [{ s, miles: haversine(lat, lng, Number(s.lat), Number(s.lng)) }] : []))
    .filter(({ miles }) => miles <= SAME_SPOT_MILES)
    .sort((a, b) => a.miles - b.miles);
  if (!match) {
    // An entry with no usable place could be this gauge's.
    const allPlaced = file.sensors.length > 0 && file.sensors.every((s) => Number.isFinite(s?.lat) && Number.isFinite(s?.lng));
    return allPlaced ? { ours: null, status: 'notCovered' } : unavailable;
  }

  const { ours, t, p_flood: chance } = match.s;
  if (ours !== 'calm' && ours !== 'possible' && ours !== 'likely' && ours !== 'flooding') return unavailable;
  const age = readingAge(/[zZ]$|[+-]\d\d:?\d\d$/.test(t ?? '') ? t : `${t}Z`, now);
  const limit = ours === 'calm' ? MAX_CALM_AGE_MS : MAX_READING_AGE_MS;
  if (age == null || age > limit) return unavailable;
  if (ours === 'likely' && chance === null) return { ours: 'held', status: 'alert' };
  if (ours !== 'calm') return { ours, status: 'alert' };
  if (typeof chance !== 'number') return unavailable;
  return { ours: chance < MAX_CALM_CHANCE ? ours : null, status: 'noAlert' };
}
