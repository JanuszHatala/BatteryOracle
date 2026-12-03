/**
 * Parse backend UTC timestamp strings (`YYYY-MM-DD HH:MM:SS` or ISO-8601)
 * as UTC Dates, appending `Z` when no explicit offset is present.
 */
export function parseUtcTimestamp(raw?: string | null): Date | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  let normalized = trimmed.replace(' ', 'T');
  if (!/[Zz]$/.test(normalized) && !/[+-]\d{2}:?\d{2}$/.test(normalized)) {
    normalized += 'Z';
  }
  const d = new Date(normalized);
  return isNaN(d.getTime()) ? null : d;
}

/**
 * Format a UTC timestamp string in the given IANA timezone (e.g. `Europe/Warsaw`).
 */
export function formatDateTime(
  raw?: string | null,
  timeZone?: string,
  opts?: { includeSeconds?: boolean; includeYear?: boolean }
): string {
  if (!raw) return '';
  const d = parseUtcTimestamp(raw);
  if (!d) return raw;
  const now = new Date();
  const sameYear = d.getUTCFullYear() === now.getUTCFullYear();
  const showYear = opts?.includeYear ?? !sameYear;
  const formatOpts: Intl.DateTimeFormatOptions = {
    month: 'short',
    day: 'numeric',
    ...(showYear ? { year: 'numeric' } : {}),
    hour: '2-digit',
    minute: '2-digit',
    ...(opts?.includeSeconds ? { second: '2-digit' } : {}),
    hour12: false
  };
  try {
    return new Intl.DateTimeFormat(undefined, {
      ...formatOpts,
      ...(timeZone ? { timeZone } : {})
    }).format(d);
  } catch {
    return new Intl.DateTimeFormat(undefined, formatOpts).format(d);
  }
}

/**
 * Format a UTC timestamp string as a date in the given IANA timezone.
 */
export function formatDate(raw?: string | null, timeZone?: string): string {
  if (!raw) return '';
  const d = parseUtcTimestamp(raw);
  if (!d) return raw;
  const formatOpts: Intl.DateTimeFormatOptions = {
    month: 'short',
    day: 'numeric',
    year: 'numeric'
  };
  try {
    return new Intl.DateTimeFormat(undefined, {
      ...formatOpts,
      ...(timeZone ? { timeZone } : {})
    }).format(d);
  } catch {
    return new Intl.DateTimeFormat(undefined, formatOpts).format(d);
  }
}

/**
 * Format a UTC timestamp string as `HH:MM` in the given IANA timezone.
 */
export function formatTime(raw?: string | null, timeZone?: string): string {
  if (!raw) return '';
  const d = parseUtcTimestamp(raw);
  if (!d) return raw;
  const formatOpts: Intl.DateTimeFormatOptions = {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  };
  try {
    return new Intl.DateTimeFormat(undefined, {
      ...formatOpts,
      ...(timeZone ? { timeZone } : {})
    }).format(d);
  } catch {
    return new Intl.DateTimeFormat(undefined, formatOpts).format(d);
  }
}

/**
 * Parse a device-local wall-clock timestamp (`YYYY MM DD HH MM SS`, `YYYY-MM-DD HH:MM[:SS]`,
 * `YYYY-MM-DDTHH:MM[:SS]`, or date-only `YYYY-MM-DD`) without UTC shifting.
 */
export function parseLocalTimestamp(raw?: string | null): { date: Date; hasTime: boolean } | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;

  const dtMatch = trimmed.match(
    /^(\d{4})[\s-](\d{2})[\s-](\d{2})[\sT](\d{2})[\s:](\d{2})(?:[\s:](\d{2}))?(?:\.\d+)?$/
  );
  if (dtMatch) {
    const d = new Date(
      Number(dtMatch[1]),
      Number(dtMatch[2]) - 1,
      Number(dtMatch[3]),
      Number(dtMatch[4]),
      Number(dtMatch[5]),
      Number(dtMatch[6] || '0')
    );
    return isNaN(d.getTime()) ? null : { date: d, hasTime: true };
  }

  const dMatch = trimmed.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (dMatch) {
    const d = new Date(Number(dMatch[1]), Number(dMatch[2]) - 1, Number(dMatch[3]));
    return isNaN(d.getTime()) ? null : { date: d, hasTime: false };
  }

  return null;
}

/**
 * Format a device-local wall-clock timestamp in user-friendly format (`Dec 3, 2026, 10:46`).
 */
export function formatLocalDateTime(
  raw?: string | null,
  opts?: { includeYear?: boolean }
): string {
  if (!raw) return '';
  const parsed = parseLocalTimestamp(raw);
  if (!parsed) return raw.trim();
  const showYear = opts?.includeYear ?? true;
  const formatOpts: Intl.DateTimeFormatOptions = {
    month: 'short',
    day: 'numeric',
    ...(showYear ? { year: 'numeric' } : {}),
    ...(parsed.hasTime ? { hour: '2-digit', minute: '2-digit', hour12: false } : {})
  };
  return new Intl.DateTimeFormat(undefined, formatOpts).format(parsed.date);
}

/**
 * Format a device-local wall-clock date only (`Dec 3, 2026`).
 */
export function formatLocalDate(raw?: string | null): string {
  if (!raw) return '';
  const parsed = parseLocalTimestamp(raw);
  if (!parsed) return raw.trim();
  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric'
  }).format(parsed.date);
}

/**
 * Format a device-local wall-clock time as `HH:MM`.
 */
export function formatLocalTime(raw?: string | null): string {
  if (!raw) return '';
  const parsed = parseLocalTimestamp(raw);
  if (!parsed || !parsed.hasTime) return raw.trim();
  return new Intl.DateTimeFormat(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  }).format(parsed.date);
}

/**
 * Format a local date or datetime range (`A -> B`, `A → B`, or `A to B`).
 */
export function formatLocalDateRange(raw?: string | null): string {
  if (!raw) return '';
  const parts = raw.trim().split(/\s*(?:→|->|\bto\b)\s*/i).filter(Boolean);
  if (parts.length !== 2) {
    return formatLocalDateTime(raw);
  }
  const formatted = parts.map((p) => {
    const parsed = parseLocalTimestamp(p);
    if (!parsed) return p;
    return parsed.hasTime
      ? formatLocalDateTime(p, { includeYear: false })
      : formatLocalDate(p);
  });
  return `${formatted[0]} → ${formatted[1]}`;
}

/**
 * Format a bugreport filename/capture timestamp (`YYYY MM DD HH MM SS` or `YYYY-MM-DD HH:MM[:SS]`)
 * as user-friendly local wall-clock time without UTC shifting.
 */
export function formatBugreportTimestamp(raw?: string | null): string {
  return formatLocalDateTime(raw, { includeYear: true });
}
