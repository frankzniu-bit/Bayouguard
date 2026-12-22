/* Active NWS flood-related alerts for a point. 204 when there are none,
 * 502 when NWS can't be reached. */

import { NextResponse } from 'next/server';
import { getNwsAlerts } from '@/lib/nws';

export const dynamic = 'force-dynamic';

export async function GET(request: Request) {
  const params = new URL(request.url).searchParams;
  // Number(null) is 0, so a missing value would ask NWS about 0,0.
  const lat = params.get('lat') ? Number(params.get('lat')) : NaN;
  const lng = params.get('lng') ? Number(params.get('lng')) : NaN;
  if (!Number.isFinite(lat) || !Number.isFinite(lng) || Math.abs(lat) > 90 || Math.abs(lng) > 180) {
    return NextResponse.json({ error: 'lat and lng are required' }, { status: 400 });
  }
  const alerts = await getNwsAlerts(lat, lng);
  if (alerts === null) return NextResponse.json({ error: 'NWS unavailable' }, { status: 502 });
  if (alerts.length === 0) return new NextResponse(null, { status: 204 });
  return NextResponse.json({ data: alerts, source: 'live' });
}
