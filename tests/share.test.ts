import assert from 'node:assert/strict';
import { test } from 'node:test';
import { outlookHeadline } from '../lib/describe';
import type { MsgKey, Params } from '../lib/i18n';
import { en } from '../lib/i18n/en';
import { es } from '../lib/i18n/es';
import { vi } from '../lib/i18n/vi';
import { shareText } from '../lib/share';
import type { DriveVerdict, HomeSnapshot, Outlook, Tier } from '../lib/types';

const LANGS = { en, es, vi };
const translator = (messages: Record<MsgKey, string>) => (key: MsgKey, params: Params = {}) =>
  messages[key].replace(/\{(\w+)\}/g, (_, name: string) => String(params[name]));

const snapshot = (tier: Tier, drive: DriveVerdict) =>
  ({ risk: { address: '1 Test St', tier, score: 18 }, drive }) as HomeSnapshot;

test('a share explains the driving answer only when our forecast makes it stricter than the score', () => {
  for (const messages of Object.values(LANGS)) {
    const explained = (tier: Tier, drive: DriveVerdict) =>
      shareText(snapshot(tier, drive), translator(messages)).includes(messages['share.forecastWhy']);
    assert.ok(explained('LOW', { state: 'NO', reason: 'forecast' }));
    assert.ok(explained('MEDIUM', { state: 'NO', reason: 'held' }));
    assert.ok(explained('LOW', { state: 'CAUTION', reason: 'possible' }));
    assert.ok(!explained('LOW', { state: 'YES', reason: 'sensor' }));
    assert.ok(!explained('LOW', { state: 'NO', reason: 'nws' }));
    assert.ok(!explained('LOW', { state: 'CAUTION', reason: 'outlook' }));
    assert.ok(!explained('HIGH', { state: 'NO', reason: 'sensor' }));
  }
});

test('without our forecast the shared words are the usual ones', () => {
  assert.equal(
    shareText(snapshot('LOW', { state: 'YES', reason: 'sensor' }), translator(en)),
    '1 Test St: Low flood risk (18/100). Safe to drive. — BayouGuard',
  );
});

test('held water is only said to rise when the sensor isn’t falling', () => {
  const outlook = (trend: Outlook['trend']): Outlook => ({ level: 'WARNING', kind: 'held', trend, trendFtHr: 0, bufferFt: 3, rain6: 0 });
  for (const messages of Object.values(LANGS)) {
    const t = translator(messages);
    assert.equal(outlookHeadline(outlook('falling'), t), messages['outlook.heldFalling']);
    assert.equal(outlookHeadline(outlook('steady'), t), messages['outlook.held']);
    assert.equal(outlookHeadline(outlook('rising'), t), messages['outlook.held']);
  }
});
