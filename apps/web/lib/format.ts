const CAIRO = "Africa/Cairo";

export function formatCairoDate(serviceDate: string, locale: string): string {
  const date = new Date(`${serviceDate}T12:00:00Z`);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(serviceDate) || !Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== serviceDate) {
    throw new RangeError("Invalid service date");
  }
  return new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: CAIRO, calendar: "gregory" }).format(date);
}

export function parseQualifiedInstant(instant: string): Date {
  const match = /^(\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01]))T(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/.exec(instant);
  const date = new Date(instant);
  if (!match || !Number.isFinite(date.getTime()) || new Date(`${match[1]}T12:00:00Z`).toISOString().slice(0, 10) !== match[1]) {
    throw new RangeError("Invalid qualified instant");
  }
  return date;
}

export function formatCairoInstant(instant: string, locale: string): string {
  const date = parseQualifiedInstant(instant);
  return new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: CAIRO, calendar: "gregory" }).format(date);
}

export function formatEGP(amount: string, locale: string): string {
  if (!/^-?\d+\.\d{2}$/.test(amount)) throw new RangeError("Invalid EGP decimal");
  const formatter = new Intl.NumberFormat(locale, { style: "currency", currency: "EGP", minimumFractionDigits: 2, maximumFractionDigits: 2 });
  // Intl accepts the decimal string without a binary-float conversion.
  return formatter.format(amount as `${number}`);
}
