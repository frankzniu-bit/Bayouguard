/* getShelters: every list says when its source was asked. */

import assert from 'node:assert/strict';
import { afterEach, beforeEach, mock, test } from 'node:test';
import { getShelters } from '../lib/endpoints';

const SHELTER = { id: 'b1', name: 'Test', address: 'x', lat: 29.7, lng: -95.3, status: 'open', updatedAt: 'x' };
/** How long FEMA takes to answer or fail. */
const FEMA_MS = 2_000;
let clock = Date.parse('2026-12-22T12:00:00Z');
let down: string[];
let backendInit: RequestInit | undefined;

beforeEach(() => {
  // Past every cache lifetime, so tests don't see each other's answers.
  clock += 3_600_000;
  down = [];
  backendInit = undefined;
  mock.timers.enable({ apis: ['Date'], now: clock });
  mock.method(globalThis, 'fetch', async (input: string, init?: RequestInit) => {
    const fema = input.includes('fema.gov');
    if (fema) mock.timers.setTime(Date.now() + FEMA_MS);
    else backendInit = init;
    if (down.some((d) => input.includes(d))) return new Response('down', { status: 503 });
    return Response.json(fema ? { features: [] } : [SHELTER]);
  });
});
afterEach(() => {
  mock.timers.reset();
  mock.restoreAll();
});

test('FEMA list: checkedAt is when FEMA was asked', async () => {
  const r = await getShelters();
  assert.equal(r?.via, 'fema');
  assert.equal(r?.checkedAt, new Date(clock).toISOString());
});

test('backend list: checkedAt is when the backend was asked, and stays put on reuse', async () => {
  down = ['fema.gov'];
  const askedAt = new Date(clock + 3 * FEMA_MS).toISOString();
  const r = await getShelters();
  assert.equal(r?.source, 'live');
  assert.equal(r?.checkedAt, askedAt);
  mock.timers.setTime(clock + 30_000);
  assert.equal((await getShelters())?.checkedAt, askedAt);
});

test('the backend list never comes from Next\'s fetch cache, which would make checkedAt untrue', async () => {
  down = ['fema.gov'];
  await getShelters();
  assert.equal(backendInit?.cache, 'no-store');
  assert.equal((backendInit as { next?: unknown }).next, undefined);
});

test('neither source answers: null, not an empty list', async () => {
  down = ['fema.gov', 'backend.test'];
  assert.equal(await getShelters(), null);
});
