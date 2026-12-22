import assert from 'node:assert/strict';
import { test } from 'node:test';
import { MAX_READING_AGE_MS, isStaleReading, readingAge, remember } from '../lib/freshness';

const now = Date.parse('2026-12-22T12:00:00Z');
const ago = (ms: number) => new Date(now - ms).toISOString();

test('stale only past the limit', () => {
  assert.equal(isStaleReading(ago(MAX_READING_AGE_MS), now), false);
  assert.equal(isStaleReading(ago(MAX_READING_AGE_MS + 1), now), true);
});

test('missing, unreadable and future timestamps', () => {
  assert.equal(readingAge(undefined, now), null);
  assert.equal(readingAge('', now), null);
  assert.equal(readingAge('not a date', now), null);
  assert.equal(readingAge(ago(-60_000), now), 0);
  assert.equal(isStaleReading(undefined, now), false);
});

test('remember reuses a good answer, then waits for a new one once expired', async (t) => {
  t.mock.timers.enable({ apis: ['Date'], now });
  let calls = 0;
  const get = () => remember('k', 1000, async () => ++calls, () => true);
  assert.equal(await get(), 1);
  t.mock.timers.tick(999);
  assert.equal(await get(), 1);
  t.mock.timers.tick(1);
  assert.equal(await get(), 2);
});

test('remember retries after a failure', async () => {
  let calls = 0;
  const get = () => remember('fails', 1000, async () => ++calls, () => false);
  await get();
  assert.equal(await get(), 2);
});

test('callers at the same moment share one request, failures included', async () => {
  let calls = 0;
  const get = () => remember('together', 1000, async () => ++calls, () => false);
  assert.deepEqual(await Promise.all([get(), get(), get()]), [1, 1, 1]);
  assert.equal(await get(), 2);
});

test('age counts from when the request was sent', async (t) => {
  t.mock.timers.enable({ apis: ['Date'], now });
  let calls = 0;
  const get = () =>
    remember('slow', 1000, async () => {
      t.mock.timers.tick(400);
      return ++calls;
    }, () => true);
  await get();
  t.mock.timers.tick(599);
  assert.equal(await get(), 1);
  t.mock.timers.tick(1);
  assert.equal(await get(), 2);
});

test('a request running for too long is not joined, and cannot replace a newer answer', async (t) => {
  t.mock.timers.enable({ apis: ['Date'], now });
  let finishOld = (_: string) => {};
  const old = remember('hung', 60_000, () => new Promise<string>((r) => (finishOld = r)), () => true);
  t.mock.timers.tick(5_000);
  const get = () => remember('hung', 60_000, async () => 'new', () => true);
  assert.equal(await get(), 'new');
  finishOld('old');
  assert.equal(await old, 'old');
  assert.equal(await get(), 'new');
});
