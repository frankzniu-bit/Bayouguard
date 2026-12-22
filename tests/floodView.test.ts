/* getFloodView end to end, with every outside service faked. */

import assert from 'node:assert/strict';
import { afterEach, beforeEach, mock, test } from 'node:test';
import { getFloodView } from '../lib/api';
import { tierForBuffer } from '../lib/contract';
import { getReservoirs } from '../lib/endpoints';
import { suggestAddresses } from '../lib/geocode';
import { haversine } from '../lib/geo';

const HERE = { lat: 29.76, lng: -95.37 };
const NEAR = 1;
const FAR = 2;
/** A rain gauge with no water level, closest to HERE. */
const DRY = { lat: HERE.lat - 0.001, lng: HERE.lng };
const SCORES = { SAFE: 10, LOW: 25, MEDIUM: 50, HIGH: 75, CRITICAL: 95 };

interface World {
  /** Hours since each gauge last reported. */
  nearAge: number;
  farAge: number;
  nearLevel: number;
  farLevel: number;
  /** What /risk sees at the near gauge, when newer than /gauges. */
  newerNearLevel?: number;
  dry: boolean;
  events: string[];
  down: string[];
}
let world: World;
/** Every URL asked for in this test. */
let asked: string[];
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
  risk_tier: tierForBuffer(25 - level),
});

/* Like the live backend: scores the closest site, and crashes when that site
 * has no water level. */
function risk(url: URL): Response {
  const at = (k: string) => Number(url.searchParams.get(k));
  const miles = (lat: number) => haversine(at('lat'), at('lng'), lat, HERE.lng);
  const sites = [
    { miles: miles(HERE.lat + 0.01), buffer: 25 - (world.newerNearLevel ?? world.nearLevel) },
    { miles: miles(HERE.lat + 0.03), buffer: 25 - world.farLevel },
    ...(world.dry ? [{ miles: miles(DRY.lat), buffer: null }] : []),
  ].sort((a, b) => a.miles - b.miles);
  const { miles: d, buffer } = sites[0];
  if (buffer === null) return new Response('Internal Server Error', { status: 500 });
  const tier = tierForBuffer(buffer);
  return Response.json({
    risk_tier: tier, risk_score: SCORES[tier], buffer_ft: buffer, model_used: 'ML',
    nearest_gauge_distance_miles: Math.round(d * 100) / 100,
    message: `Flood risk at ${url.searchParams.get('address')} is ${tier}. The nearest gauge is ${d.toFixed(1)} miles away.`,
  });
}

function answer(url: string): unknown {
  if (url.includes('/gauges')) return { gauges: [gauge(NEAR, 0.01, world.nearLevel), gauge(FAR, 0.03, world.farLevel)] };
  if (url.includes('harriscountyfws')) {
    return { features: [site(NEAR, 0.01, world.nearLevel, world.nearAge), site(FAR, 0.03, world.farLevel, world.farAge)] };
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
  world = { nearAge: 0.5, farAge: 0.5, nearLevel: 5, farLevel: 5, dry: false, events: [], down: [] };
  asked = [];
  // Past every cache lifetime, so tests don't see each other's answers.
  clock += 3_600_000;
  mock.timers.enable({ apis: ['Date'], now: clock });
  mock.method(globalThis, 'fetch', async (input: string | URL | Request) => {
    const url = String(input);
    asked.push(url);
    if (world.down.some((d) => url.includes(d))) return new Response('down', { status: 503 });
    if (url.includes('/risk')) return risk(new URL(url));
    return Response.json(answer(url));
  });
});
afterEach(() => {
  mock.timers.reset();
  mock.restoreAll();
});

const count = (part: string) => asked.filter((u) => u.includes(part)).length;

async function check(address = 'Test address', at = HERE) {
  const view = await getFloodView(address, at);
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

test('a stuck nearest gauge is skipped, and the model scores the next one', async () => {
  world.nearAge = 500 * 24;
  world.farLevel = 24;
  const { view, snap } = await check();
  assert.deepEqual(snap.bayous.map((b) => b.id), [FAR]);
  assert.equal(snap.risk.source, 'model');
  assert.equal(snap.risk.tier, 'HIGH');
  assert.equal(snap.risk.staleReading, false);
  assert.equal(snap.drive.state, 'NO');
  assert.equal(view.dataSource, 'live');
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

test('a crowd at one address costs one call to each service', async () => {
  await Promise.all(Array.from({ length: 50 }, () => check()));
  await check();
  assert.equal(asked.length, 5);
});

const NEIGHBOUR = { lat: HERE.lat + 0.004, lng: HERE.lng };

test('neighbours share one score but see their own address and distance', async () => {
  const [a, b] = await Promise.all([check('1 First St'), check('2 Second St', NEIGHBOUR)]);
  assert.equal(count('/risk'), 1);
  assert.equal(a.snap.risk.backendMessage, 'Flood risk at 1 First St is SAFE. The nearest gauge is 0.7 miles away.');
  assert.equal(b.snap.risk.backendMessage, 'Flood risk at 2 Second St is SAFE. The nearest gauge is 0.4 miles away.');
  assert.equal(b.snap.risk.nearestMiles, 0.41);
  assert.doesNotMatch(JSON.stringify(b.view), /First/);
  assert.ok(asked.every((u) => !/First|Second/.test(u)), 'addresses stay on this server');
});

test('a closer site with no water level does not cost the visitor the model score', async () => {
  world.dry = true;
  const { view, snap } = await check();
  assert.equal(snap.risk.source, 'model');
  assert.equal(view.dataSource, 'live');
});

test('the model is asked again as soon as the reading changes, or after ten minutes', async () => {
  await check();
  mock.timers.tick(599_999);
  await check();
  assert.equal(count('/risk'), 1);
  mock.timers.tick(1);
  await check();
  assert.equal(count('/risk'), 2);
  world.nearLevel = 24;
  mock.timers.tick(60_000);
  const { snap } = await check();
  assert.equal(count('/risk'), 3);
  assert.equal(snap.risk.tier, 'HIGH');
  assert.equal(snap.drive.state, 'NO');
});

test('a score from a newer reading than ours is used but not kept', async () => {
  world.newerNearLevel = 24;
  assert.equal((await check()).snap.risk.tier, 'HIGH');
  await check();
  assert.equal(count('/risk'), 2);
});

test('with the county feed down, the backend list still finds the gauge to score', async () => {
  world.down = ['harriscountyfws'];
  assert.equal((await check()).snap.risk.source, 'model');
});

test('an answer about some other gauge is not shown as this one', async () => {
  const known = globalThis.fetch;
  mock.method(globalThis, 'fetch', async (input: string | URL | Request) =>
    String(input).includes('/risk')
      ? Response.json({ risk_tier: 'SAFE', risk_score: 10, buffer_ft: 20, nearest_gauge_distance_miles: 2, message: '', model_used: 'ML' })
      : known(input),
  );
  assert.equal((await check()).snap.risk.source, 'gauge-estimate');
});

test('a new warning shows within 30 s, and recovery from an NWS outage is immediate', async () => {
  world.down = ['weather.gov'];
  assert.equal((await check()).snap.alerts, null);
  world.down = [];
  assert.deepEqual((await check()).snap.alerts, []);
  world.events = ['Flash Flood Warning'];
  mock.timers.tick(20_000);
  assert.deepEqual((await check()).snap.drive, { state: 'NO', reason: 'nws' });
});

test('a failed score is retried on the next lookup', async () => {
  world.down = ['/risk'];
  assert.equal((await check()).snap.risk.source, 'gauge-estimate');
  world.down = [];
  assert.equal((await check()).snap.risk.source, 'model');
});

test('someone with little time to wait does not cut others short', async () => {
  mock.method(globalThis, 'fetch', async (input: string | URL | Request, init?: RequestInit) => {
    const url = String(input);
    if (url.includes('/risk')) {
      await new Promise((ok, no) => {
        setTimeout(ok, 250);
        init?.signal?.addEventListener('abort', () => no(init.signal!.reason));
      });
    }
    return url.includes('/risk') ? risk(new URL(url)) : Response.json(answer(url));
  });
  const [hurried, patient] = await Promise.all([
    getFloodView('Test address', HERE, { timeoutMs: 120 }),
    getFloodView('Test address', HERE, { timeoutMs: 5_000 }),
  ]);
  assert.equal(hurried.backendTimedOut, true);
  assert.equal(hurried.snapshot?.risk.source, 'gauge-estimate');
  assert.equal(patient.backendTimedOut, false);
  assert.equal(patient.snapshot?.risk.source, 'model');
});

test('an endpoint the backend lacks is asked again only after five minutes', async () => {
  const known = globalThis.fetch;
  mock.method(globalThis, 'fetch', async (input: string | URL | Request) => {
    if (!String(input).includes('/reservoirs')) return known(input);
    asked.push(String(input));
    return new Response('{"detail":"Not Found"}', { status: 404 });
  });
  await getReservoirs();
  await getReservoirs();
  assert.equal(count('/reservoirs'), 1);
  mock.timers.tick(5 * 60_000);
  await getReservoirs();
  assert.equal(count('/reservoirs'), 2);
});

test('suggestions that read the same and sit together are listed once', async () => {
  const place = (name: string, lat: number) => ({
    geometry: { coordinates: [HERE.lng, lat] },
    properties: { name, housenumber: '901', street: 'Bagby Street', city: 'Houston' },
  });
  mock.method(globalThis, 'fetch', async () =>
    Response.json({ features: [place('City Hall', 29.76), place('Statue', 29.7601), place('Elsewhere', 29.9)] }),
  );
  const found = await suggestAddresses('901 Bagby');
  assert.deepEqual(found.map((s) => s.lat), [29.76, 29.9]);
});
