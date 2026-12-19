/* Shelters open now. An empty list means none are listed; 502 means we
 * couldn't check, which the page must not show as "none open". */

import { NextResponse } from 'next/server';
import { getShelters } from '@/lib/endpoints';

export const dynamic = 'force-dynamic';

export async function GET() {
  const shelters = await getShelters();
  if (!shelters) return NextResponse.json({ error: 'shelter list unavailable' }, { status: 502 });
  return NextResponse.json(shelters, { headers: { 'Cache-Control': 'public, max-age=0, s-maxage=120' } });
}
