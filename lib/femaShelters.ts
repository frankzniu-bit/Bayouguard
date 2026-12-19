/* Shelters open right now, from FEMA's public Open Shelters layer. Free and
 * keyless. FEMA syncs with the Red Cross every morning and looks for changes
 * every 20 minutes after that. */

import type { Shelter } from './contract';
import { inServiceArea } from './geocode';

const URL_OPEN =
  'https://gis.fema.gov/arcgis/rest/services/NSS/OpenShelters/FeatureServer/0/query' +
  `?where=${encodeURIComponent("state='TX'")}&outFields=*&outSR=4326&f=json`;

interface RawShelter {
  attributes?: {
    shelter_id?: number | null;
    shelter_name?: string | null;
    address?: string | null;
    city?: string | null;
    state?: string | null;
    zip?: string | null;
    shelter_status?: string | null;
    evacuation_capacity?: number | null;
    post_impact_capacity?: number | null;
    total_population?: number | null;
    pet_accommodations_code?: string | null;
    wheelchair_accessible?: string | null;
    ada_compliant?: string | null;
  };
  // FEMA fills this even when the latitude/longitude columns are blank.
  geometry?: { x?: number | string | null; y?: number | string | null } | null;
}

const code = (v: string | null | undefined) => (v ?? '').trim().toUpperCase();

/** Blank and UNK stay null: "we don't know" must never read as "no". */
function yesNo(v: string | null | undefined): boolean | null {
  return code(v) === 'YES' ? true : code(v) === 'NO' ? false : null;
}

function pets(v: string | null | undefined): boolean | null {
  const c = code(v);
  return c === 'ONSITE' || c === 'COHABIT' ? true : c === 'NONE' ? false : null;
}

export function parseFemaShelters(features: RawShelter[], checkedAt: string): Shelter[] {
  const out: Shelter[] = [];
  for (const { attributes: a, geometry: g } of features) {
    const status = code(a?.shelter_status);
    if (!a?.shelter_name || (status !== 'OPEN' && status !== 'FULL')) continue;
    const located = typeof g?.x === 'number' && typeof g?.y === 'number' && g.x !== 0 && g.y !== 0;
    const lat = located ? (g!.y as number) : null;
    const lng = located ? (g!.x as number) : null;
    // With no location, the ZIP decides (770-775 is greater Houston), so a
    // real shelter is listed without a distance rather than dropped.
    if (lat != null && lng != null ? !inServiceArea(lat, lng) : !/^77[0-5]/.test(a.zip ?? '')) continue;
    out.push({
      id: `fema-${a.shelter_id ?? a.shelter_name}`,
      name: a.shelter_name.trim(),
      address: [a.address, a.city, [a.state, a.zip].filter(Boolean).join(' ')].filter(Boolean).join(', '),
      lat,
      lng,
      status: status === 'FULL' ? 'full' : 'open',
      petFriendly: pets(a.pet_accommodations_code),
      accessible: yesNo(a.wheelchair_accessible) ?? yesNo(a.ada_compliant),
      capacity: a.evacuation_capacity || a.post_impact_capacity || undefined,
      occupancy: a.total_population ?? undefined,
      updatedAt: checkedAt,
    });
  }
  return out;
}

// FEMA's server often hangs on one request and answers the next in under half
// a second, so several short tries beat one long wait.
const ATTEMPTS = 3;
const ATTEMPT_TIMEOUT_MS = 2_500;

/** Null when FEMA can't be reached; [] only when FEMA really lists none here. */
export async function getFemaShelters(): Promise<Shelter[] | null> {
  for (let i = 0; i < ATTEMPTS; i++) {
    try {
      // no-store: Next's revalidate serves the old answer first, which on a
      // quiet site could be hours old. The route caches at the CDN instead.
      const res = await fetch(URL_OPEN, { cache: 'no-store', signal: AbortSignal.timeout(ATTEMPT_TIMEOUT_MS) });
      if (!res.ok) continue;
      const json = await res.json();
      // ArcGIS reports errors as HTTP 200 with an `error` body and no features.
      if (!Array.isArray(json?.features)) continue;
      return parseFemaShelters(json.features, new Date().toISOString());
    } catch {
      // Timed out or dropped: try again.
    }
  }
  return null;
}
