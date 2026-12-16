const HAS_TZ_RE = /(?:Z|[+-]\d{2}:\d{2})$/i;

export function parseUtcTimestamp(ts?: string | null): number {
  if (!ts) return NaN;
  const normalized = HAS_TZ_RE.test(ts.trim()) ? ts.trim() : `${ts.trim()}Z`;
  return new Date(normalized).getTime();
}

export function elapsedSecondsSince(ts?: string | null, nowMs = Date.now()): number {
  const start = parseUtcTimestamp(ts);
  if (!Number.isFinite(start)) return 0;
  return Math.max(0, Math.floor((nowMs - start) / 1000));
}

export function elapsedMinutesSince(ts?: string | null, nowMs = Date.now()): number {
  return Math.floor(elapsedSecondsSince(ts, nowMs) / 60);
}

export function formatElapsedTimer(ts?: string | null, nowMs = Date.now()): string {
  const secs = elapsedSecondsSince(ts, nowMs);
  if (secs < 60) {
    return `< 1m (${secs}s)`;
  }
  const mins = Math.floor(secs / 60);
  if (mins < 60) {
    return `${mins}m elapsed`;
  }
  const hrs = Math.floor(mins / 60);
  const rem = mins % 60;
  return `${hrs}h ${rem}m elapsed`;
}

export function formatISTTime(ts?: string | null): string {
  const ms = parseUtcTimestamp(ts);
  if (!Number.isFinite(ms)) return '—';
  return new Date(ms).toLocaleTimeString('en-IN', {
    timeZone: 'Asia/Kolkata',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatISTTimeWithSeconds(ts?: string | null): string {
  const ms = parseUtcTimestamp(ts);
  if (!Number.isFinite(ms)) return '—';
  return new Date(ms).toLocaleTimeString('en-IN', {
    timeZone: 'Asia/Kolkata',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function formatISTDateTime(ts?: string | null): string {
  const ms = parseUtcTimestamp(ts);
  if (!Number.isFinite(ms)) return '—';
  return new Date(ms).toLocaleString('en-IN', {
    timeZone: 'Asia/Kolkata',
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}
