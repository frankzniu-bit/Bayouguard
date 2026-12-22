/* getFloodView end to end, with every outside service faked. */

import assert from 'node:assert/strict';
import { afterEach, beforeEach, mock, test } from 'node:test';
import { getFloodView } from '../lib/api';

const HERE = { lat: 29.76, lng: -95.37 };
const NEAR = 1;
const FAR = 2;

interface World {
  /** Hours since each gauge last reported. */
  nearAge: number;
  farAge: number;
  farLevel: number;
  events: string[];
  down: string[];
}
let world: World;
let clock = Date.parse('2026-12-22T12:00:00Z');

const site = (id: number, dLat: number, level: number, ageH: number) => ({
  geometry: { coordinates: [HERE.lng, HERE.lat + dLat], Text: `${id} Test Bayou @ ${id}` },
  properties: {
    SiteId: id,
    RegionId: 1,
    Rainfall: 0,
    StreamData: [
      {
        CurrentLevel: level,
        CurrentGageTrend: 0,
        CurrentReadingDate: new Date(clock - ageH * 3_600_000).toISOString(),
        ChannelInfo: { FloodLevelIndicator: 25 },
      },
    ],
  },
});
const gauge = (id: number, dLat: number, level: number) => ({
  id,
  latitude: HERE.lat + dLat,
  longitude: HERE.lng,
  current_level_ft: level,
  flood_level_ft: 25,
  buffer_ft: 25 - level,
  risk_tier: 'SAFE',
});

function answer(url: string): unknown {
  if (url.includes('/risk')) {
    return { risk_tier: 'SAFE', risk_score: 10, buffer_ft: 20, nearest_gauge_distance_miles: 0.7, message: '', model_used: 'ML' };
  }
  if (url.includes('/gauges')) return { gauges: [gauge(NEAR, 0.01, 5), gauge(FAR, 0.03, world.farLevel)] };
  if (url.includes('harriscountyfws')) {
    return { features: [site(NEAR, 0.01, 5, world.nearAge), site(FAR, 0.03, world.farLevel, world.farAge)] };
  }
  if (url.includes('weather.gov')) {
    return { features: world.events.map((event) => ({ properties: { id: event, event } })) };
  }
  if (url.includes('open-meteo')) {
    return {
      current: { temperature_2m: 70, relative_humidity_2m: 50, wind_speed_10m: 5, weather_code: 0 },
      hourly: { time: ['2026-12-22T06:00'], precipitation: [0] },
    };
  }
  throw new Error(`Unexpected request: ${url}`);
}

beforeEach(() => {
  world = { nearAge: 0.5, farAge: 0.5, farLevel: 5, events: [], down: [] };
  // Past every cache lifetime, so tests don't see each other's answers.
  clock += 3_600_000;
  mock.timers.enable({ apis: ['Date'], now: clock });
  mock.method(globalThis, 'fetch', async (input: string | URL | Request) => {
    const url = String(input);
    if (world.down.some((d) => url.includes(d))) return new Response('down', { status: 503 });
    return Response.json(answer(url));
  });
});
afterEach(() => {
  mock.timers.reset();
  mock.restoreAll();
});

async function check() {
  const view = await getFloodView('Test address', HERE);
  assert.ok(view.snapshot);
  return { view, snap: view.snapshot };
}

test('calm: model score, safe to drive, reading age reported', async () => {
  const { view, snap } = await check();
  assert.equal(view.dataSource, 'live');
  assert.equal(snap.risk.source, 'model');
  assert.equal(snap.risk.readingAgeMin, 30);
  assert.equal(snap.drive.state, 'YES');
});

test('a flash flood warning overrides a calm sensor', async () => {
  world.events = ['Flash Flood Warning'];
  const { snap } = await check();
  assert.equal(snap.risk.tier, 'LOW');
  assert.deepEqual(snap.drive, { state: 'NO', reason: 'nws' });
  assert.equal(snap.alerts?.length, 1);
});

test('NWS down is reported as null, not as "no alerts"', async () => {
  world.down = ['weather.gov'];
  assert.equal((await check()).snap.alerts, null);
});

test('a stuck nearest gauge is skipped, along with the score based on it', async () => {
  world.nearAge = 500 * 24;
  world.farLevel = 24;
  const { view, snap } = await check();
  assert.deepEqual(snap.bayous.map((b) => b.id), [FAR]);
  assert.equal(snap.risk.source, 'gauge-estimate');
  assert.equal(snap.risk.tier, 'HIGH');
  assert.equal(snap.risk.staleReading, false);
  assert.equal(snap.drive.state, 'NO');
  assert.equal(view.dataSource, 'partial');
});

test('every gauge stuck: flagged, and never safe to drive', async () => {
  world.nearAge = world.farAge = 21;
  const { snap } = await check();
  assert.equal(snap.risk.staleReading, true);
  assert.deepEqual(snap.drive, { state: 'CAUTION', reason: 'unverified' });
});

test('demo data is never safe to drive', async () => {
  world.down = ['backend.test', 'harriscountyfws'];
  const { snap } = await check();
  assert.equal(snap.risk.source, 'demo');
  assert.notEqual(snap.drive.state, 'YES');
});
