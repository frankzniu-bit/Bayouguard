/* As shipped, our forecast may add a warning but never take one away or word
 * it more softly. Compares every answer with the one given without a forecast. */

import assert from 'node:assert/strict';
import { afterEach, beforeEach, mock, test } from 'node:test';
import { getFloodView } from '../lib/api';
import { tierForBuffer } from '../lib/contract';
import { actionTier, driveVerdict } from '../lib/drive';
import { FEATURES } from '../lib/features';
import type { NwsAlert, NwsLevel } from '../lib/nws';
import { buildOutlook } from '../lib/outlook';
import { getForecastFile } from '../lib/secondOpinion';
import type { DriveVerdict, HomeSnapshot, Outlook, RainForecast, SecondOpinion, Tier } from '../lib/types';

const TIERS: Tier[] = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'];
const STATES: Array<DriveVerdict['state']> = ['YES', 'CAUTION', 'NO'];
const LEVELS: Array<Outlook['level']> = ['CLEAR', 'WATCH', 'WARNING'];

/** The least an answer may say, whatever the other sources show. */
const FLOOR = {
  calm: { drive: 'YES', outlook: 'CLEAR' },
  possible: { drive: 'CAUTION', outlook: 'WATCH' },
  likely: { drive: 'NO', outlook: 'WARNING' },
  held: { drive: 'NO', outlook: 'WARNING' },
  flooding: { drive: 'CAUTION', outlook: 'WATCH' },
} as const;

interface Answer { tier: Tier; drive: DriveVerdict; outlook?: Outlook }

function assertNoMilder(withIt: Answer, without: Answer, label: string) {
  assert.equal(withIt.tier, without.tier, label);
  assert.ok(STATES.indexOf(withIt.drive.state) >= STATES.indexOf(without.drive.state), label);
  const todo = (a: Answer) => TIERS.indexOf(actionTier(a.tier, a.drive));
  assert.ok(todo(withIt) >= todo(without), label);
  assert.ok(LEVELS.indexOf(withIt.outlook?.level ?? 'CLEAR') >= LEVELS.indexOf(without.outlook?.level ?? 'CLEAR'), label);
  // The reason picks the words, and ours are hedged: keep the firmer ones.
  if (without.drive.state === withIt.drive.state) assert.deepEqual(withIt.drive, without.drive, label);
  if (without.outlook?.level === 'WARNING') assert.deepEqual(withIt.outlook, without.outlook, label);
}

function assertFloor(ours: keyof typeof FLOOR, withIt: Answer, without: Answer, label: string) {
  const { drive, outlook } = FLOOR[ours];
  const stricter = <T,>(order: T[], a: T, b: T) => order[Math.max(order.indexOf(a), order.indexOf(b))];
  assert.equal(withIt.drive.state, stricter(STATES, drive, without.drive.state), label);
  assert.equal(withIt.outlook?.level, stricter(LEVELS, outlook, without.outlook?.level ?? 'CLEAR'), label);
}

test('softening HIGH ships switched off', () => {
  assert.equal(FEATURES.forecastSoftensHigh, false);
});

test('the rules: no forecast makes any combination milder', () => {
  const alert = (level: NwsLevel): NwsAlert => ({ id: level, event: level, level, until: null, sender: 'NWS', url: '' });
  const rain = (in6h: number): RainForecast => ({ hours: [], inches: [], totalNext6h: in6h, totalNext12h: in6h });
  let compared = 0;
  for (const tier of TIERS)
    for (const alerts of [null, [], [alert('advisory')], [alert('watch')], [alert('warning')]])
      for (const currentReading of [true, false])
        for (const buffer of [-1, 1, 4, 8, 20])
          for (const trend of [-0.5, 0, 0.1, 2])
            for (const wet of [null, rain(0), rain(0.5), rain(1.5)]) {
              const answer = (ours: SecondOpinion | null): Answer => {
                const outlook = buildOutlook(buffer, trend, wet, ours);
                return { tier, outlook, drive: driveVerdict({ tier, outlook, alerts, currentReading, ours, allSourcesKnown: false }) };
              };
              for (const ours of ['calm', 'possible', 'likely', 'held', 'flooding'] as const) {
                const got = answer(ours);
                const label = JSON.stringify({ ours, tier, alerts: alerts?.map((a) => a.level) ?? null, currentReading, buffer, trend, rain: wet?.totalNext6h });
                assertNoMilder(got, answer(null), label);
                assertFloor(ours, got, answer(null), label);
                compared += 1;
              }
            }
  assert.equal(compared, 4 * 5 * 2 * 5 * 4 * 4 * 5);
});

/* ── The whole answer, with every outside service faked ── */

const HERE = { lat: 29.76, lng: -95.37 };
const HOUR = 3_600_000;
const URL_SET = 'http://forecast.test/latest.json';
const LEVEL = { LOW: 5, MEDIUM: 21, HIGH: 24, CRITICAL: 25.5 };
let clock = Date.parse('2027-01-05T12:00:00Z');
let level: number;
let trend: number;
let inches: number;
let events: string[];
let forecast: () => Response | Promise<Response>;

const iso = (ms: number) => new Date(ms).toISOString();
const file = (ours: unknown, over = {}, sensorOver = {}) => ({
  status: 'live', made: iso(clock), expires: iso(clock + 2 * HOUR),
  sensors: [{ lat: HERE.lat + 0.01, lng: HERE.lng, t: iso(clock - HOUR / 2).slice(0, 19), ours, p_flood: ours === 'calm' ? 0.001 : 0.9, ...sensorOver }],
  ...over,
});

function reply(url: string): Response | Promise<Response> {
  const at = { latitude: HERE.lat + 0.01, longitude: HERE.lng };
  const tier = tierForBuffer(25 - level);
  if (url === URL_SET) return forecast();
  if (url.includes('/risk')) return Response.json({ risk_tier: tier, risk_score: 50, buffer_ft: 25 - level, model_used: 'ML', nearest_gauge_distance_miles: 0, message: '' });
  if (url.includes('/gauges')) return Response.json({ gauges: [{ id: 1, ...at, current_level_ft: level, flood_level_ft: 25, buffer_ft: 25 - level, risk_tier: tier }] });
  if (url.includes('harriscountyfws')) {
    return Response.json({ features: [{ geometry: { coordinates: [at.longitude, at.latitude], Text: '1 Test Bayou' }, properties: { SiteId: 1, RegionId: 1, Rainfall: 0, StreamData: [{ CurrentLevel: level, CurrentGageTrend: trend, CurrentReadingDate: iso(clock - HOUR / 2), ChannelInfo: { FloodLevelIndicator: 25 } }] } }] });
  }
  if (url.includes('weather.gov')) return Response.json({ features: events.map((event) => ({ properties: { id: event, event } })) });
  if (url.includes('open-meteo')) {
    return Response.json({ current: { temperature_2m: 70, relative_humidity_2m: 50, wind_speed_10m: 5, weather_code: 0 }, hourly: { time: Array.from({ length: 12 }, (_, h) => `2027-01-05T${h}:00`), precipitation: [inches, ...Array(11).fill(0)] } });
  }
  throw new Error(`Unexpected request: ${url}`);
}

beforeEach(() => {
  [level, trend, inches, events] = [LEVEL.LOW, 0, 0, []];
  clock += 24 * HOUR;
  mock.timers.enable({ apis: ['Date'], now: clock });
  mock.method(globalThis, 'fetch', async (input: string | URL | Request, init?: RequestInit) =>
    Promise.race([
      reply(String(input)),
      new Promise<never>((_, no) => init?.signal?.addEventListener('abort', () => no(init.signal!.reason))),
    ]),
  );
});
afterEach(() => {
  mock.timers.reset();
  mock.restoreAll();
  delete process.env.SECOND_OPINION_URL;
});

/** An answer `later` ms on: by default a fresh one, past every cache lifetime. */
async function look(on: boolean, later = HOUR): Promise<HomeSnapshot> {
  clock += later;
  mock.timers.setTime(clock);
  if (on) process.env.SECOND_OPINION_URL = URL_SET;
  else delete process.env.SECOND_OPINION_URL;
  const { snapshot } = await getFloodView('Test address', HERE);
  assert.ok(snapshot);
  return snapshot;
}
/** Without what may differ: the time, and how the forecast check went. */
const undated = ({ forecastStatus: _, ...s }: HomeSnapshot) => ({ ...s, risk: { ...s.risk, updatedAt: '' } });
const answerOf = (s: HomeSnapshot): Answer => ({ tier: s.risk.tier, drive: s.drive, outlook: s.outlook });

test('the whole answer: no forecast makes any tier, trend, rain or alert milder', async () => {
  for (const [tier, feet] of Object.entries(LEVEL))
    for (const rate of [-0.5, 0, 0.5])
      for (const wet of [0, 0.6, 1.6])
        for (const event of ['', 'Flood Watch', 'Flood Warning']) {
          [level, trend, inches, events] = [feet, rate, wet, event ? [event] : []];
          const without = await look(false);
          assert.equal(without.risk.tier, tier);
          assert.equal(without.forecastStatus, 'off');
          for (const ours of ['calm', 'possible', 'likely', 'held', 'flooding'] as const) {
            forecast = () => Response.json(ours === 'held' ? file('likely', {}, { p_flood: null }) : file(ours));
            const got = await look(true);
            const label = JSON.stringify({ ours, tier, rate, wet, event });
            assert.deepEqual(undated(got).risk, undated(without).risk, label);
            assert.deepEqual(got.alerts, without.alerts, label);
            assertNoMilder(answerOf(got), answerOf(without), label);
            if (ours === 'calm') assert.deepEqual(undated(got), undated(without), label);
            assertFloor(ours, answerOf(got), answerOf(without), label);
            assert.equal(got.forecastStatus, ours === 'calm' ? 'noAlert' : 'alert', label);
          }
        }
});

const BROKEN: Record<string, () => Response | Promise<Response>> = {
  'never answers': () => new Promise(() => {}),
  'connection refused': () => Promise.reject(new TypeError('fetch failed')),
  'still waking (503)': () => Response.json({ error: 'no forecast yet' }, { status: 503 }),
  'server error (500)': () => new Response('oops', { status: 500 }),
  'a web page instead of JSON': () => new Response('<html>Service waking up</html>'),
  'half a file': () => new Response('{"status":"live","sensors":[{"lat":'),
  'the wrong shape': () => Response.json({ status: 'live', sensors: { ours: 'likely' } }),
  'an empty list': () => Response.json(file('likely', { sensors: [] })),
  'entries of the wrong type': () => Response.json(file('likely', { sensors: [null, 1, 'x', [], {}, { ours: 'likely' }] })),
  'an answer we do not know': () => Response.json(file('LIKELY')),
  'a possible flood from a reading over 6 hours old': () => Response.json(file('possible', {}, { t: iso(clock - 6.01 * HOUR) })),
  'an expired possible flood': () => Response.json(file('possible', { expires: iso(clock - 1) })),
  'expired': () => Response.json(file('likely', { expires: iso(clock - 1) })),
  'no expiry': () => Response.json(file('likely', { expires: undefined })),
  'no recent reading for this gauge': () => Response.json(file(null, {}, { t: null, p_flood: null })),
  'high water from a reading over 6 hours old': () => Response.json(file('flooding', {}, { t: iso(clock - 6.01 * HOUR) })),
  'calm from a reading over 3 hours old': () => Response.json(file('calm', {}, { t: iso(clock - 3.01 * HOUR) })),
  'calm without a chance': () => Response.json(file('calm', {}, { p_flood: null })),
  'no place for the sensor': () => Response.json(file('likely', {}, { lat: null, lng: null })),
  'an expired hold': () => Response.json(file('likely', { expires: iso(clock - 1) }, { p_flood: null })),
  'a hold from a reading over 6 hours old': () => Response.json(file('likely', {}, { t: iso(clock - 6.01 * HOUR), p_flood: null })),
  'a reading over 6 hours old': () => Response.json(file('likely', {}, { t: iso(clock - 6.01 * HOUR) })),
};
for (const [name, how] of Object.entries(BROKEN)) {
  test(`same answer at every tier when the forecast is unusable: ${name}`, async () => {
    forecast = how;
    for (const feet of Object.values(LEVEL)) {
      level = feet;
      const without = await look(false);
      const started = performance.now();
      const got = await look(true);
      assert.ok(performance.now() - started < 1_300, 'kept waiting');
      assert.deepEqual(undated(got), undated(without));
      assert.equal(got.forecastStatus, 'unavailable');
    }
  });
}

test('a failure is remembered for 30 seconds, then a recovery shows; a good file still lasts 60', async () => {
  let asked = 0;
  const answer = (how: () => Response) => () => {
    asked += 1;
    return how();
  };
  const see = async (later?: number) => [(await look(true, later)).forecastStatus, asked];
  forecast = answer(BROKEN['still waking (503)'] as () => Response);
  assert.deepEqual(await see(), ['unavailable', 1]);
  forecast = answer(() => Response.json(file('likely')));
  assert.deepEqual(await see(29_000), ['unavailable', 1]);
  assert.deepEqual(await see(1_000), ['alert', 2]);
  forecast = answer(BROKEN['still waking (503)'] as () => Response);
  assert.deepEqual(await see(59_000), ['alert', 2]);
  assert.deepEqual(await see(1_000), ['unavailable', 3]);
});

test('the forecast request is given 5 seconds, and once it gives up nobody waits for it again', async () => {
  const limits: number[] = [];
  const giveUp = new AbortController();
  mock.method(AbortSignal, 'timeout', (ms: number) => {
    limits.push(ms);
    return giveUp.signal;
  });
  process.env.SECOND_OPINION_URL = URL_SET;
  clock += HOUR;
  mock.timers.setTime(clock);
  forecast = () => new Promise(() => {});
  const hanging = getForecastFile();
  assert.deepEqual(limits, [5_000]);
  mock.timers.setTime((clock += 5_000));
  giveUp.abort();
  assert.equal(await hanging, null);
  forecast = () => Response.json(file('likely'));
  mock.timers.setTime((clock += 24_000));
  assert.equal(await getForecastFile(), null);
  assert.equal(limits.length, 1);
});

test('a gauge the forecast does not cover: same answer, and not called unavailable', async () => {
  forecast = () => Response.json(file('likely', {}, { lat: HERE.lat + 0.03 }));
  for (const feet of Object.values(LEVEL)) {
    level = feet;
    const without = await look(false);
    const got = await look(true);
    assert.deepEqual(undated(got), undated(without));
    assert.equal(got.forecastStatus, 'notCovered');
  }
});

test('some chance of flooding, but under the alert line, still counts as checked', async () => {
  forecast = () => Response.json(file('calm', {}, { p_flood: 0.2 }));
  const without = await look(false);
  const got = await look(true);
  assert.deepEqual(undated(got), undated(without));
  assert.equal(got.forecastStatus, 'noAlert');
});

test('a hold differs from a fresh prediction only in its words, and only a null chance makes one', async () => {
  const see = async (over: object) => {
    forecast = () => Response.json(file('likely', {}, over));
    const { drive, outlook } = await look(true);
    return [drive.state, drive.reason, outlook?.level, outlook?.kind];
  };
  for (const feet of [LEVEL.LOW, LEVEL.MEDIUM]) {
    level = feet;
    assert.deepEqual(await see({ p_flood: null }), ['NO', 'held', 'WARNING', 'held']);
    for (const p_flood of [undefined, 0, 0.9, 1.5, '', 'null', false, {}]) {
      assert.deepEqual(await see({ p_flood }), ['NO', 'forecast', 'WARNING', 'forecast'], JSON.stringify(p_flood));
    }
  }
});

test('a possible flood is one whatever its chance says', async () => {
  for (const p_flood of [undefined, null, 0, 0.4, 0.5, 1.5, '', false, {}]) {
    forecast = () => Response.json(file('possible', {}, { p_flood }));
    const { drive, outlook, forecastStatus } = await look(true);
    assert.deepEqual([drive.state, drive.reason, outlook?.level, outlook?.kind, forecastStatus], ['CAUTION', 'possible', 'WATCH', 'possible', 'alert'], JSON.stringify(p_flood));
  }
});

test('a null chance holds nothing unless the line says likely', async () => {
  const without = await look(false);
  for (const [ours, floor] of [['flooding', 'flooding'], ['calm', 'calm'], ['held', 'calm'], [null, 'calm']] as const) {
    forecast = () => Response.json(file(ours, {}, { p_flood: null }));
    const got = await look(true);
    assertNoMilder(answerOf(got), answerOf(without), String(ours));
    assertFloor(floor, answerOf(got), answerOf(without), String(ours));
  }
});
