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
 * Format a bugreport filename/capture timestamp (`YYYY MM DD HH MM SS` or `YYYY-MM-DD HH:MM[:SS]`)
 * as user-friendly local wall-clock time without UTC shifting.
 */
export function formatBugreportTimestamp(raw?: string | null): string {
  if (!raw) return '';
  const trimmed = raw.trim();
  const m = trimmed.match(/^(\d{4})[\s-](\d{2})[\s-](\d{2})[\sT](\d{2})[\s:](\d{2})(?:[\s:](\d{2}))?$/);
  if (!m) return trimmed;
  const d = new Date(
    Number(m[1]),
    Number(m[2]) - 1,
    Number(m[3]),
    Number(m[4]),
    Number(m[5]),
    Number(m[6] || '0')
  );
  if (isNaN(d.getTime())) return trimmed;
  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  }).format(d);
}
