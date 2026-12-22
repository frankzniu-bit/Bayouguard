import assert from 'node:assert/strict';
import { test } from 'node:test';
import { buildOutlook } from '../lib/outlook';
import type { RainForecast } from '../lib/types';

const rain = (in6h: number): RainForecast => ({ hours: [], inches: [], totalNext6h: in6h, totalNext12h: in6h });
const summary = (buffer: number, trend: number, r: RainForecast | null) => {
  const { level, kind } = buildOutlook(buffer, trend, r);
  return `${level} ${kind}`;
};

test('projected to reach flood level within 6 hours', () => {
  assert.equal(summary(6, 1, null), 'WARNING worsening');
  assert.equal(summary(6.1, 1, null), 'WATCH rising');
});

test('already over flood level stays a warning while falling', () => {
  assert.equal(summary(-0.5, -0.3, null), 'WARNING worsening');
});

test('rising with 3 ft or less of room', () => {
  assert.equal(summary(3, 0.05, null), 'WARNING worsening');
  assert.equal(summary(3, 0.04, null), 'CLEAR steady');
});

test('rain thresholds', () => {
  assert.equal(summary(5, 0, rain(1.5)), 'WARNING worsening');
  assert.equal(summary(5.1, 0, rain(1.5)), 'WATCH rain');
  assert.equal(summary(20, 0, rain(0.5)), 'WATCH rain');
  assert.equal(summary(20, 0, rain(0.49)), 'CLEAR steady');
});

test('falling water with no rain', () => {
  assert.equal(summary(12, -0.2, rain(0)), 'CLEAR receding');
});
