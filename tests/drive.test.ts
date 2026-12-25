import assert from 'node:assert/strict';
import { test } from 'node:test';
import { actionTier, driveVerdict, forecastOutranksScore, type DriveInputs } from '../lib/drive';
import type { NwsAlert, NwsLevel } from '../lib/nws';
import { buildOutlook } from '../lib/outlook';
import type { RainForecast } from '../lib/types';

const alert = (level: NwsLevel): NwsAlert => ({ id: level, event: level, level, until: null, sender: 'NWS', url: '' });
const rain = (in6h: number): RainForecast => ({ hours: [], inches: [], totalNext6h: in6h, totalNext12h: in6h });
const calm: DriveInputs = { tier: 'LOW', outlook: buildOutlook(17, 0, rain(0)), alerts: [], currentReading: true };

test('calm everywhere is the only way to get YES', () => {
  assert.deepEqual(driveVerdict(calm), { state: 'YES', reason: 'sensor' });
});

test('an official warning means NO even when the bayou is low', () => {
  assert.deepEqual(driveVerdict({ ...calm, alerts: [alert('advisory'), alert('warning')] }), { state: 'NO', reason: 'nws' });
});

test('a watch or advisory means at least CAUTION', () => {
  for (const level of ['watch', 'advisory'] as const) {
    assert.deepEqual(driveVerdict({ ...calm, alerts: [alert(level)] }), { state: 'CAUTION', reason: 'nws' });
  }
});

test('no source can make a HIGH or CRITICAL sensor calmer', () => {
  for (const tier of ['HIGH', 'CRITICAL'] as const) {
    for (const alerts of [null, [], [alert('watch')]]) {
      for (const currentReading of [true, false]) {
        assert.equal(driveVerdict({ ...calm, tier, alerts, currentReading }).state, 'NO');
      }
    }
  }
});

test('a worsening outlook means CAUTION', () => {
  const outlook = buildOutlook(6, 1.2, null);
  assert.equal(outlook.level, 'WARNING');
  assert.deepEqual(driveVerdict({ ...calm, outlook }), { state: 'CAUTION', reason: 'outlook' });
});

test('heavy rain means CAUTION even with plenty of bayou headroom', () => {
  assert.equal(driveVerdict({ ...calm, outlook: buildOutlook(17, 0, rain(1.5)) }).state, 'CAUTION');
  assert.equal(driveVerdict({ ...calm, outlook: buildOutlook(17, 0, rain(1.4)) }).state, 'YES');
});

test('no current reading is never YES', () => {
  assert.deepEqual(driveVerdict({ ...calm, currentReading: false }), { state: 'CAUTION', reason: 'unverified' });
});

test('high water is only called "below flood level" on a current reading', () => {
  assert.deepEqual(driveVerdict({ ...calm, ours: 'flooding' }), { state: 'CAUTION', reason: 'highWater' });
  assert.deepEqual(driveVerdict({ ...calm, ours: 'flooding', currentReading: false }), { state: 'CAUTION', reason: 'unverified' });
});

test('a possible flood means CAUTION, and a missing reading is still said', () => {
  const possible: DriveInputs = { ...calm, ours: 'possible' };
  const reason = { state: 'CAUTION', reason: 'possible' };
  assert.deepEqual(driveVerdict(possible), reason);
  assert.deepEqual(driveVerdict({ ...possible, tier: 'HIGH', allSourcesKnown: true }), { state: 'NO', reason: 'sensor' });
  assert.deepEqual(driveVerdict({ ...possible, currentReading: false }), { state: 'CAUTION', reason: 'unverified' });
  assert.equal(actionTier('LOW', driveVerdict(possible)), 'MEDIUM');
});

test('a possible flood or high water never replaces the reason for a caution people get anyway', () => {
  for (const ours of ['possible', 'flooding'] as const) {
    assert.deepEqual(driveVerdict({ ...calm, ours, tier: 'MEDIUM' }), { state: 'CAUTION', reason: 'sensor' });
    for (const outlook of [buildOutlook(17, 0, rain(1.6), ours), buildOutlook(6, 1.2, null, ours)]) {
      assert.deepEqual(driveVerdict({ ...calm, ours, outlook }), { state: 'CAUTION', reason: 'outlook' });
    }
  }
});

test('the score gets its explanation only when our forecast made the verdict stricter', () => {
  const shown = (over: Partial<DriveInputs>) => {
    const inputs = { ...calm, ...over };
    return forecastOutranksScore(inputs.tier, driveVerdict(inputs));
  };
  for (const ours of ['likely', 'held'] as const) {
    assert.equal(shown({ ours }), true);
    assert.equal(shown({ ours, tier: 'MEDIUM' }), true);
    assert.equal(shown({ ours, tier: 'HIGH' }), false);
    assert.equal(shown({ ours, alerts: [alert('watch')] }), true);
    assert.equal(shown({ ours, alerts: [alert('warning')] }), false);
  }
  assert.equal(shown({ ours: 'possible' }), true);
  assert.equal(shown({ ours: 'possible', tier: 'MEDIUM' }), false);
  assert.equal(shown({ ours: 'possible', alerts: [alert('watch')] }), false);
  assert.equal(shown({ ours: 'possible', outlook: buildOutlook(17, 0, rain(1.6), 'possible') }), false);
  assert.equal(shown({ tier: 'HIGH', ours: 'calm', allSourcesKnown: true }), false);
  assert.equal(shown({ ours: null }), false);
});

test('unreachable NWS does not change the verdict by itself', () => {
  assert.equal(driveVerdict({ ...calm, alerts: null }).state, 'YES');
});

test('the to-do list is never calmer than the verdict', () => {
  assert.equal(actionTier('LOW', { state: 'NO', reason: 'nws' }), 'HIGH');
  assert.equal(actionTier('LOW', { state: 'CAUTION', reason: 'outlook' }), 'MEDIUM');
  assert.equal(actionTier('LOW', { state: 'YES', reason: 'sensor' }), 'LOW');
  assert.equal(actionTier('LOW', { state: 'CAUTION', reason: 'highWater' }), 'MEDIUM');
  assert.equal(actionTier('CRITICAL', { state: 'NO', reason: 'nws' }), 'CRITICAL');
  assert.equal(actionTier('HIGH', { state: 'NO', reason: 'sensor' }), 'HIGH');
});

const softened: DriveInputs = { ...calm, tier: 'HIGH', ours: 'calm', allSourcesKnown: true };

test('a calm forecast softens HIGH to CAUTION, and nothing else', () => {
  assert.deepEqual(driveVerdict(softened), { state: 'CAUTION', reason: 'forecast' });
  assert.deepEqual(driveVerdict({ ...softened, tier: 'CRITICAL' }), { state: 'NO', reason: 'sensor' });
  assert.deepEqual(driveVerdict({ ...softened, tier: 'MEDIUM' }), { state: 'CAUTION', reason: 'sensor' });
});

test('any other worry, or a source we could not check, keeps HIGH at NO', () => {
  const worries: Array<Partial<DriveInputs>> = [
    { ours: null },
    { currentReading: false },
    { allSourcesKnown: false },
    { alerts: null },
    { alerts: [alert('advisory')] },
    { outlook: undefined },
    { outlook: buildOutlook(1, 0.1, rain(0)) },
    { outlook: buildOutlook(1, 0, rain(0.5)) },
  ];
  for (const worry of worries) assert.equal(driveVerdict({ ...softened, ...worry }).state, 'NO', JSON.stringify(worry));
});
