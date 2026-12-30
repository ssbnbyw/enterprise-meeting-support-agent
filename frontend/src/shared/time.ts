// Backend stores timestamps as UTC and SQLite returns naive ISO strings.
// Treat strings without an explicit offset as UTC so the browser converts
// them to the user's local timezone instead of showing UTC as local time.
export function parseServerDate(value: string | null | undefined): Date | null {
  if (!value) return null;
  const normalized = value.trim();
  if (!normalized) return null;
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(normalized);
  const date = new Date(hasZone ? normalized : `${normalized}Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDateTime(value: string | null | undefined, fallback = "—"): string {
  const date = parseServerDate(value);
  return date ? date.toLocaleString("zh-CN", { hour12: false }) : fallback;
}
