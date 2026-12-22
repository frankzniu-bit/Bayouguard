/* Wakes the Render backend (free tier sleeps after 15 idle minutes) and
 * reports how long it took. The map pings it on mount so the server is
 * waking while the visitor types; an uptime monitor can hit it every 10 min
 * to keep it awake through recording and judging (see README). */

import { NextResponse } from 'next/server';
import { HAS_BACKEND, liveGauges } from '@/lib/api';

export const dynamic = 'force-dynamic';
export const maxDuration = 60;

export async function GET() {
  if (!HAS_BACKEND) {
    return NextResponse.json({ ok: false, ms: 0, error: 'backend not configured' }, { status: 503 });
  }
  const started = Date.now();
  // An answer from the last 60 s proves the backend is awake, and a new one is
  // kept for the visitor's first search.
  const r = await liveGauges(58_000);
  const status = r.ok ? 200 : r.status;
  return NextResponse.json(
    { ok: r.ok, ms: Date.now() - started, status },
    { status: r.ok ? 200 : status ? 502 : 504, headers: { 'Cache-Control': 'no-store' } },
  );
}
