/* getFloodView end to end, with every outside service faked. */

import assert from 'node:assert/strict';
import { afterEach, beforeEach, mock, test } from 'node:test';
import { getFloodView } from '../lib/api';
import { getReservoirs } from '../lib/endpoints';
import { suggestAddresses } from '../lib/geocode';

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
  risk_tier: 'SAFE',
});

function answer(url: string): unknown {
  if (url.includes('/risk')) {
    const message = `Flood risk at ${new URL(url).searchParams.get('address')}`;
    return { risk_tier: 'SAFE', risk_score: 10, buffer_ft: 20, nearest_gauge_distance_miles: 0.7, message, model_used: 'ML' };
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
  asked = [];
  // Past every cache lifetime, so tests don't see each other's answers.
  clock += 3_600_000;
  mock.timers.enable({ apis: ['Date'], now: clock });
  mock.method(globalThis, 'fetch', async (input: string | URL | Request) => {
    const url = String(input);
    asked.push(url);
    if (world.down.some((d) => url.includes(d))) return new Response('down', { status: 503 });
    return Response.json(answer(url));
  });
});
afterEach(() => {
  mock.timers.reset();
  mock.restoreAll();
});

const count = (part: string) => asked.filter((u) => u.includes(part)).length;

async function check(address = 'Test address') {
  const view = await getFloodView(address, HERE);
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

test('a crowd at one address costs one call to each service', async () => {
  await Promise.all(Array.from({ length: 50 }, () => check()));
  await check();
  assert.equal(asked.length, 5);
});

test('one address is never told about another', async () => {
  const [a, b] = await Promise.all([check('1 First St'), check('2 Second St')]);
  assert.equal(a.snap.risk.backendMessage, 'Flood risk at 1 First St');
  assert.equal(b.snap.risk.backendMessage, 'Flood risk at 2 Second St');
  assert.equal(count('/risk'), 2);
});

test('the model is asked again after 60 s', async () => {
  await check();
  mock.timers.tick(59_999);
  await check();
  assert.equal(count('/risk'), 1);
  mock.timers.tick(1);
  await check();
  assert.equal(count('/risk'), 2);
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
    return Response.json(answer(url));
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
