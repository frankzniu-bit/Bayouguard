/* Official National Weather Service alerts for a point: flood, flash flood,
 * storm surge and tropical warnings, watches and advisories. Free and keyless;
 * NWS asks every client to identify itself in the User-Agent. */

import { remember } from './freshness';

export type NwsLevel = 'warning' | 'watch' | 'advisory';

export interface NwsAlert {
  id: string;
  /** NWS's own event name, e.g. "Flash Flood Warning" (always English). */
  event: string;
  level: NwsLevel;
  /** When it ends, or when this message expires if NWS gives no end. */
  until: string | null;
  sender: string;
  /** NWS forecast page for the point, which lists every active hazard. */
  url: string;
}

const NWS_URL = 'https://api.weather.gov/alerts/active';
const USER_AGENT = 'BayouGuard (https://bayouguard-preview.vercel.app)';
const RELEVANT = /flood|storm surge|hurricane|tropical storm/i;
const RANK: Record<NwsLevel, number> = { warning: 0, watch: 1, advisory: 2 };

function levelOf(event: string): NwsLevel {
  if (/warning|emergency/i.test(event)) return 'warning';
  if (/watch/i.test(event)) return 'watch';
  return 'advisory';
}

interface RawAlert {
  properties?: {
    id?: string;
    event?: string;
    ends?: string | null;
    expires?: string | null;
    senderName?: string;
    messageType?: string;
  };
}

// With the 6 s timeout below, a new warning shows within 30 s.
const TTL_MS = 20_000;

/** Null when NWS can't be reached, so the page can stay quiet instead of saying "no alerts". */
export function getNwsAlerts(lat: number, lng: number): Promise<NwsAlert[] | null> {
  const point = `${lat.toFixed(4)},${lng.toFixed(4)}`;
  return remember(`nws:${point}`, TTL_MS, () => loadAlerts(point), (a) => a !== null);
}

async function loadAlerts(point: string): Promise<NwsAlert[] | null> {
  try {
    const res = await fetch(`${NWS_URL}?point=${point}`, {
      headers: { 'User-Agent': USER_AGENT, Accept: 'application/geo+json' },
      // Not revalidate: that serves the old answer first, hiding a new warning
      // from the first visitor after a quiet spell.
      cache: 'no-store',
      signal: AbortSignal.timeout(6_000),
    });
    if (!res.ok) return null;
    const json = await res.json();
    if (!Array.isArray(json?.features)) return null;
    const features: RawAlert[] = json.features;
    const [lat, lng] = point.split(',');
    const page = `https://forecast.weather.gov/MapClick.php?lat=${lat}&lon=${lng}`;
    const alerts = features
      .map((f) => f.properties ?? {})
      .filter((p) => p.event && RELEVANT.test(p.event) && p.messageType !== 'Cancel')
      .map((p) => ({
        id: p.id ?? p.event!,
        event: p.event!,
        level: levelOf(p.event!),
        until: p.ends ?? p.expires ?? null,
        sender: p.senderName ?? 'National Weather Service',
        url: page,
      }));
    // One line per event type: NWS often sends several updates of the same warning.
    const seen = new Set<string>();
    return alerts
      .sort((a, b) => RANK[a.level] - RANK[b.level])
      .filter((a) => (seen.has(a.event) ? false : (seen.add(a.event), true)));
  } catch {
    return null;
  }
}
