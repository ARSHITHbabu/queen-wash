/** Formatting helpers. Times are shown in the branch timezone (Asia/Kolkata). */

export const TZ = "Asia/Kolkata";

export const rupees = (paise: number | null | undefined) =>
  paise == null ? "—" : `₹${(paise / 100).toLocaleString("en-IN", { minimumFractionDigits: paise % 100 ? 2 : 0, maximumFractionDigits: 2 })}`;

export const toPaise = (rupeesText: string) => Math.round(parseFloat(rupeesText || "0") * 100);

export function time(iso: string | null | undefined) {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString("en-IN", { timeZone: TZ, hour: "2-digit", minute: "2-digit" });
}

export function dateTime(iso: string | null | undefined) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("en-IN", { timeZone: TZ, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function date(iso: string | null | undefined) {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("en-IN", { timeZone: TZ, day: "2-digit", month: "short", year: "numeric" });
}

/** Local business date (YYYY-MM-DD) in IST. */
export function todayIST(offsetDays = 0): string {
  const d = new Date(Date.now() + offsetDays * 86400000);
  return d.toLocaleDateString("en-CA", { timeZone: TZ });
}

export function minutesSince(iso: string | null | undefined, now = Date.now()): number | null {
  if (!iso) return null;
  return Math.max(0, (now - new Date(iso).getTime()) / 60000);
}

export function duration(mins: number | null | undefined) {
  if (mins == null) return "—";
  if (mins < 1) return "<1 min";
  if (mins < 60) return `${Math.round(mins)} min`;
  const h = Math.floor(mins / 60);
  return `${h} h ${Math.round(mins % 60)} min`;
}

export const pct = (v: number | null | undefined, digits = 0) => (v == null ? "—" : `${(v * 100).toFixed(digits)}%`);
export const conf = (v: number | null | undefined) => (v == null ? "n/a" : v.toFixed(2));
export const label = (s: string | null | undefined) => (s ? s.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase()) : "—");

export const STATUS_LABEL: Record<string, string> = {
  ARRIVED: "Waiting",
  WASH_STARTED: "Washing",
  WASH_COMPLETED: "Wash complete",
  READY_FOR_PICKUP: "Ready",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};

export const LOCATION_LABEL: Record<string, string> = {
  WAITING_AREA: "Waiting area",
  BAY_1: "Bay 1",
  BAY_2: "Bay 2",
  PICKUP_AREA: "Pickup area",
  EXITED: "Left site",
  UNKNOWN: "Unknown",
};

export const FLAG_LABEL: Record<string, string> = {
  NEEDS_REVIEW: "Needs review",
  UNIDENTIFIED: "No plate",
  NEW_VEHICLE: "New vehicle",
  UNREGISTERED: "Unregistered",
  RETROACTIVE: "Entry missed",
  MISSING_STEP: "Step skipped",
  SKIPPED_BAY: "Bay skipped",
  OVERRIDDEN: "Overridden",
  LATE_EVENTS: "Late events",
  POSSIBLE_DUPLICATE: "Possible duplicate",
  MERGED: "Merged",
  OVERSTAY: "Overstay",
  LATE_CLOSE: "Closed late",
  BAY_CONFLICT: "Bay conflict",
};
