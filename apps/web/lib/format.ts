const CAIRO = "Africa/Cairo";

export function formatCairoDate(serviceDate: string, locale: string): string {
  const date = new Date(`${serviceDate}T12:00:00Z`);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(serviceDate) || !Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== serviceDate) {
    throw new RangeError("Invalid service date");
  }
  return new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: CAIRO, calendar: "gregory" }).format(date);
}

export function formatCairoInstant(instant: string, locale: string): string {
  const date = new Date(instant);
  if (!/T.*(?:Z|[+-]00:00)$/.test(instant) || !Number.isFinite(date.getTime())) throw new RangeError("Invalid UTC instant");
  return new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: CAIRO, calendar: "gregory" }).format(date);
}

export function formatEGP(amount: string, locale: string): string {
  if (!/^-?\d+\.\d{2}$/.test(amount)) throw new RangeError("Invalid EGP decimal");
  const formatter = new Intl.NumberFormat(locale, { style: "currency", currency: "EGP", minimumFractionDigits: 2, maximumFractionDigits: 2 });
  // Intl accepts the decimal string without a binary-float conversion.
  return formatter.format(amount as `${number}`);
}
