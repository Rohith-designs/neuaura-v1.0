import { describe, expect, it } from 'vitest';
import {
  elapsedMinutesSince,
  formatElapsedTimer,
  formatISTTime,
  parseUtcTimestamp,
} from './time';

describe('UTC / IST Time Utilities', () => {
  it('parses UTC ISO strings with explicit +00:00 and Z accurately without 330-minute drift', () => {
    const nowMs = Date.UTC(2026, 3, 10, 12, 0, 0);
    const created30SecAgo = '2026-04-10T11:59:30+00:00';
    expect(elapsedMinutesSince(created30SecAgo, nowMs)).toBe(0);
    expect(formatElapsedTimer(created30SecAgo, nowMs)).toBe('< 1m (30s)');

    const created5MinAgo = '2026-04-10T11:55:00Z';
    expect(elapsedMinutesSince(created5MinAgo, nowMs)).toBe(5);
  });

  it('treats legacy naive timestamps without timezone offset as UTC rather than local IST', () => {
    const nowMs = Date.UTC(2026, 3, 10, 12, 0, 0);
    const naiveUtc = '2026-04-10T11:59:10';
    expect(elapsedMinutesSince(naiveUtc, nowMs)).toBe(0);
    expect(new Date(parseUtcTimestamp(naiveUtc)).toISOString()).toBe('2026-04-10T11:59:10.000Z');
  });

  it('formats server UTC timestamps into Asia/Kolkata (IST)', () => {
    const formatted = formatISTTime('2026-04-10T12:00:00+00:00');
    // 12:00 UTC == 17:30 IST (05:30 pm)
    expect(formatted).toMatch(/5:30/i);
  });
});
