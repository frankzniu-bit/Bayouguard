/* getFloodView end to end, with every outside service faked. */

import assert from 'node:assert/strict';
import { afterEach, beforeEach, mock, test } from 'node:test';
import { getFloodView } from '../lib/api';
import { tierForBuffer } from '../lib/contract';
import { actionTier } from '../lib/drive';
import { FEATURES } from '../lib/features';
import { getReservoirs } from '../lib/endpoints';
import { suggestAddresses } from '../lib/geocode';
import { haversine } from '../lib/geo';
import { en } from '../lib/i18n/en';
import { es } from '../lib/i18n/es';
import { vi } from '../lib/i18n/vi';

const HERE = { lat: 29.76, lng: -95.37 };
const NEAR = 1;
const FAR = 2;
const SHIPPED: boolean = FEATURES.forecastSoftensHigh;
const FORECAST_URL = 'http://forecast.test/latest.json';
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
  trend: number | null;
  /** Inches expected in each coming hour; null where the forecast has a gap. */
  rain: Array<number | null>;
  /** Our forecast file, when it is switched on. */
  forecast?: unknown;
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
        CurrentGageTrend: world.trend,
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
      hourly: { time: world.rain.map((_, h) => `2026-12-22T${h}:00`), precipitation: world.rain },
    };
  }
  if (url === FORECAST_URL) return world.forecast;
  throw new Error(`Unexpected request: ${url}`);
}

/** Off for real users; on here so its rules stay tested. */
const allowSoftening = (on: boolean) => Object.assign(FEATURES, { forecastSoftensHigh: on });

beforeEach(() => {
  world = { nearAge: 0.5, farAge: 0.5, nearLevel: 5, farLevel: 5, dry: false, trend: 0, rain: Array(12).fill(0), events: [], down: [] };
  asked = [];
  allowSoftening(true);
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
  delete process.env.SECOND_OPINION_URL;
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

/* ── Our own forecast as a second opinion ── */

const HOUR = 3_600_000;
const isoAt = (ms: number) => new Date(ms).toISOString();
const sensor = (ours: unknown, over = {}) => ({
  site: '08074000',
  lat: HERE.lat + 0.01,
  lng: HERE.lng,
  // As published: UTC with no zone suffix.
  t: isoAt(clock - HOUR / 2).slice(0, 19),
  ours,
  p_flood: ours === 'calm' ? 0.01 : 0.6,
  ...over,
});
const LEVEL = { LOW: 5, MEDIUM: 21, HIGH: 24, CRITICAL: 25.5 };

function publish(sensors: unknown[], expires: unknown = isoAt(clock + HOUR)) {
  process.env.SECOND_OPINION_URL = FORECAST_URL;
  world.forecast = { status: 'live', made: isoAt(clock - HOUR / 4), expires, sensors };
}
const NO_BY_SENSOR = { state: 'NO', reason: 'sensor' };
const SOFTENED = { state: 'CAUTION', reason: 'forecast' };

test('switched off: no request, and the same answer as before', async () => {
  world.nearLevel = LEVEL.HIGH;
  world.forecast = { status: 'live', expires: isoAt(clock + HOUR), sensors: [sensor('calm')] };
  assert.deepEqual((await check()).snap.drive, NO_BY_SENSOR);
  assert.equal(asked.length, 5);
});

test('an expected flood means do not drive, whatever the sensor says', async () => {
  for (const level of Object.values(LEVEL)) {
    mock.timers.tick(60_000);
    world.nearLevel = level;
    publish([sensor('likely')]);
    const { snap } = await check();
    const high = level >= LEVEL.HIGH;
    assert.deepEqual(snap.drive, { state: 'NO', reason: high ? 'sensor' : 'forecast' });
    assert.match(actionTier(snap.risk.tier, snap.drive), /HIGH|CRITICAL/);
    assert.equal(snap.outlook?.level, 'WARNING', 'the next-6-hours card must not read calmer');
  }
});

const FLOORS = [
  ['water over action stage', 'highWater', () => sensor('flooding', { p_flood: null })],
  ['a possible flood', 'possible', () => sensor('possible', { p_flood: 0.4 })],
] as const;
const BY_NWS = (state: string) => ({ state, reason: 'nws' });
for (const [what, own, line] of FLOORS)
for (const [tier, event, drive, todo] of [
  ['LOW', '', null, 'MEDIUM'],
  ['MEDIUM', '', { state: 'CAUTION', reason: 'sensor' }, 'MEDIUM'],
  ['HIGH', '', NO_BY_SENSOR, 'HIGH'],
  ['CRITICAL', '', NO_BY_SENSOR, 'CRITICAL'],
  ['LOW', 'Flood Watch', BY_NWS('CAUTION'), 'MEDIUM'],
  ['MEDIUM', 'Flood Watch', BY_NWS('CAUTION'), 'MEDIUM'],
  ['HIGH', 'Flood Watch', NO_BY_SENSOR, 'HIGH'],
  ['CRITICAL', 'Flood Watch', NO_BY_SENSOR, 'CRITICAL'],
  ['LOW', 'Flood Warning', BY_NWS('NO'), 'HIGH'],
  ['MEDIUM', 'Flood Warning', BY_NWS('NO'), 'HIGH'],
  ['HIGH', 'Flood Warning', BY_NWS('NO'), 'HIGH'],
  ['CRITICAL', 'Flood Warning', BY_NWS('NO'), 'CRITICAL'],
] as const) {
  test(`${what}: ${tier} sensor, ${event || 'no alert'}`, async () => {
    world.nearLevel = LEVEL[tier];
    world.events = event ? [event] : [];
    publish([line()]);
    const { snap } = await check();
    assert.equal(snap.risk.tier, tier);
    assert.deepEqual(snap.drive, drive ?? { state: 'CAUTION', reason: own });
    assert.equal(actionTier(snap.risk.tier, snap.drive), todo);
    const [level, kind] = tier === 'CRITICAL' ? ['WARNING', 'worsening'] : ['WATCH', own];
    assert.equal(snap.outlook?.level, level);
    assert.equal(snap.outlook?.kind, kind);
    assert.equal(snap.forecastStatus, 'alert');
  });
}

for (const [what, own, line] of FLOORS)
for (const [kind, set] of [
  ['rising', () => (world.trend = 0.5)],
  ['rain', () => (world.rain[0] = 0.6)],
] as const) {
  test(`${what} does not hide what is ahead: ${kind}`, async () => {
    publish([line()]);
    set();
    const { snap } = await check();
    assert.deepEqual(snap.drive, { state: 'CAUTION', reason: own });
    assert.equal(snap.outlook?.level, 'WATCH');
    assert.equal(snap.outlook?.kind, kind);
  });
}

test('as shipped, calm does not soften HIGH but an alert still counts', async () => {
  allowSoftening(SHIPPED);
  world.nearLevel = LEVEL.HIGH;
  publish([sensor('calm')]);
  assert.deepEqual((await check()).snap.drive, NO_BY_SENSOR);
  mock.timers.tick(60_000);
  world.nearLevel = LEVEL.LOW;
  publish([sensor('likely')]);
  assert.deepEqual((await check()).snap.drive, { state: 'NO', reason: 'forecast' });
});

test('an official warning still comes first', async () => {
  world.events = ['Flood Warning'];
  for (const ours of ['likely', 'calm']) {
    mock.timers.tick(60_000);
    world.nearLevel = LEVEL.HIGH;
    publish([sensor(ours)]);
    assert.deepEqual((await check()).snap.drive, { state: 'NO', reason: 'nws' });
  }
});

test('high water, a calm forecast and quiet everywhere else: caution, with a to-do list to match', async () => {
  world.nearLevel = LEVEL.HIGH;
  publish([sensor('calm')]);
  const { snap } = await check();
  assert.equal(snap.risk.tier, 'HIGH');
  assert.deepEqual(snap.drive, SOFTENED);
  assert.equal(actionTier(snap.risk.tier, snap.drive), 'MEDIUM');
});

const NOT_QUIET: Record<string, () => void> = {
  'an NWS watch': () => (world.events = ['Flood Watch']),
  'NWS unreachable': () => (world.down = ['weather.gov']),
  'half an inch of rain ahead': () => (world.rain[3] = 0.5),
  'no rain forecast': () => (world.down = ['open-meteo']),
  'a gap in the rain forecast': () => (world.rain[3] = null),
  'too short a rain forecast': () => (world.rain = [0, 0]),
  'water rising': () => (world.trend = 0.05),
  'no trend in the reading': () => (world.trend = null),
  'county feed down, so no trend or reading time': () => (world.down = ['harriscountyfws']),
  'the backend seeing newer, higher water': () => ((world.nearLevel = LEVEL.LOW), (world.newerNearLevel = LEVEL.HIGH)),
  'a reading over 3 hours old': () => (world.nearAge = 3.1),
  'our forecast not sure enough': () => publish([sensor('calm', { p_flood: 0.05 })]),
  'our forecast without a chance': () => publish([sensor('calm', { p_flood: null })]),
  'every sensor silent': () => (world.nearAge = world.farAge = 7),
  'no score from the backend': () => (world.down = ['/risk']),
};
for (const [name, disturb] of Object.entries(NOT_QUIET)) {
  test(`high water stays NO despite a calm forecast: ${name}`, async () => {
    world.nearLevel = world.farLevel = LEVEL.HIGH;
    publish([sensor('calm')]);
    disturb();
    assert.deepEqual((await check()).snap.drive, NO_BY_SENSOR);
  });
}

test('a calm forecast changes nothing but HIGH', async () => {
  publish([sensor('calm')]);
  world.nearLevel = LEVEL.CRITICAL;
  assert.deepEqual((await check()).snap.drive, NO_BY_SENSOR);
  mock.timers.tick(60_000);
  world.nearLevel = LEVEL.MEDIUM;
  assert.deepEqual((await check()).snap.drive, { state: 'CAUTION', reason: 'sensor' });
  mock.timers.tick(60_000);
  world.nearLevel = LEVEL.LOW;
  world.events = ['Flood Advisory'];
  assert.deepEqual((await check()).snap.drive, { state: 'CAUTION', reason: 'nws' });
});

const north = (km: number) => HERE.lat + 0.01 + km / 111.2;
const old = (hours: number) => ({ t: isoAt(clock - hours * HOUR).slice(0, 19) });
const UNUSABLE: Record<string, (ours: string) => void> = {
  'no forecast for this sensor': () => publish([sensor(null)]),
  'an unknown answer': () => publish([sensor('CALM?')]),
  'a sensor 0.35 km away': (ours) => publish([sensor(ours, { lat: north(0.35) })]),
  'a sensor at the next gauge only': (ours) => publish([sensor(ours, { lat: HERE.lat + 0.03 })]),
  'an expired file': (ours) => publish([sensor(ours)], isoAt(clock - 1)),
  'a trial file, not marked live': (ours) => (publish([sensor(ours)]), Object.assign(world.forecast as object, { status: 'shadow: not for users' })),
  'no expiry': (ours) => publish([sensor(ours)], null),
  'a forecast from a reading over 6 hours old': (ours) => publish([sensor(ours, old(6.1))]),
  'no reading time': (ours) => publish([sensor(ours, { t: undefined })]),
  'broken entries': () => publish([null, 7, 'x', {}, sensor('likely', { lat: null, lng: 'west' })]),
  'not a forecast file': () => ((process.env.SECOND_OPINION_URL = FORECAST_URL), (world.forecast = null)),
  'the file unreachable': (ours) => (publish([sensor(ours)]), (world.down = ['forecast.test'])),
  'a bad address': (ours) => (publish([sensor(ours)]), (process.env.SECOND_OPINION_URL = 'not a url')),
};
for (const [name, set] of Object.entries(UNUSABLE)) {
  test(`same answer as without a forecast: ${name}`, async () => {
    world.nearLevel = LEVEL.HIGH;
    set('calm');
    assert.deepEqual((await check()).snap.drive, NO_BY_SENSOR);
    mock.timers.tick(60_000);
    world.nearLevel = LEVEL.LOW;
    set('likely');
    assert.deepEqual((await check()).snap.drive, { state: 'YES', reason: 'sensor' });
  });
}

test('the same spot is matched within 0.3 km, and one broken entry does not hide the rest', async () => {
  publish([null, sensor('calm', { lat: north(0.29) }), sensor('likely', { lat: north(0.1) })]);
  assert.deepEqual((await check()).snap.drive, { state: 'NO', reason: 'forecast' });
});

test('an ageing forecast can still alert, but no longer calm', async () => {
  world.nearLevel = LEVEL.HIGH;
  publish([sensor('calm', old(3.1))]);
  assert.deepEqual((await check()).snap.drive, NO_BY_SENSOR);
  mock.timers.tick(60_000);
  world.nearLevel = LEVEL.LOW;
  publish([sensor('likely', old(3.1))]);
  assert.deepEqual((await check()).snap.drive, { state: 'NO', reason: 'forecast' });
});

test('a remembered file still expires on time', async () => {
  world.nearLevel = LEVEL.HIGH;
  publish([sensor('calm')], isoAt(clock + 20_000));
  assert.deepEqual((await check()).snap.drive, SOFTENED);
  mock.timers.tick(30_000);
  assert.deepEqual((await check()).snap.drive, NO_BY_SENSOR);
  assert.equal(count('forecast.test'), 1);
});

test('a forecast that never arrives does not hold the page', async () => {
  publish([sensor('likely')]);
  const known = globalThis.fetch;
  mock.method(globalThis, 'fetch', (input: string | URL | Request) =>
    String(input) === FORECAST_URL ? new Promise(() => {}) : known(input),
  );
  const started = performance.now();
  assert.equal((await check()).snap.drive.state, 'YES');
  assert.ok(performance.now() - started < 1_500);
});

test('a slow forecast still counts when the backend is slower', async () => {
  publish([sensor('likely')]);
  const known = globalThis.fetch;
  mock.method(globalThis, 'fetch', async (input: string | URL | Request) => {
    const wait = String(input) === FORECAST_URL ? 1_100 : String(input).includes('/risk') ? 1_300 : 0;
    await new Promise((ok) => setTimeout(ok, wait));
    return known(input);
  });
  assert.deepEqual((await check()).snap.drive, { state: 'NO', reason: 'forecast' });
});

test('our estimate is never called a warning, in any language', () => {
  for (const messages of [en, es, vi]) {
    for (const key of ['drive.NO.forecast', 'drive.NO.held', 'drive.CAUTION.forecast', 'drive.CAUTION.highWater', 'outlook.forecast', 'outlook.held', 'outlook.highWater'] as const) {
      assert.ok(messages[key]);
      assert.doesNotMatch(messages[key], /warning|aviso|advertencia|cảnh báo/i);
    }
  }
});
