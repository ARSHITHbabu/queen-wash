/** Domain widgets shared by pages: status/flag badges, plate input with live validation, media. */
import { useQuery } from "@tanstack/react-query";
import { ImageOff } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import { VEHICLE_TYPES, type Visit } from "../api/types";
import { FLAG_LABEL, LOCATION_LABEL, STATUS_LABEL, conf } from "../lib/format";
import { Badge, Input, Select, type Tone } from "./ui";

const STATUS_TONE: Record<string, Tone> = {
  ARRIVED: "amber",
  WASH_STARTED: "blue",
  WASH_COMPLETED: "cyan",
  READY_FOR_PICKUP: "green",
  DELIVERED: "gray",
  CANCELLED: "red",
};

export const StatusBadge = ({ status }: { status: string }) => <Badge tone={STATUS_TONE[status] ?? "gray"}>{STATUS_LABEL[status] ?? status}</Badge>;
export const LocationBadge = ({ location }: { location: string }) => <Badge tone="violet">{LOCATION_LABEL[location] ?? location}</Badge>;

const FLAG_TONE: Record<string, Tone> = { NEEDS_REVIEW: "red", UNIDENTIFIED: "red", POSSIBLE_DUPLICATE: "red", OVERSTAY: "amber", NEW_VEHICLE: "blue", UNREGISTERED: "gray" };
export function Flags({ flags, hide = [] }: { flags: string[]; hide?: string[] }) {
  const shown = flags.filter((f) => !hide.includes(f));
  if (!shown.length) return null;
  return (
    <span className="flex flex-wrap gap-1">
      {shown.map((f) => (
        <Badge key={f} tone={FLAG_TONE[f] ?? "gray"}>
          {FLAG_LABEL[f] ?? f}
        </Badge>
      ))}
    </span>
  );
}

const EVENT_TONE: Record<string, Tone> = { APPLIED: "green", DUPLICATE: "gray", NEEDS_REVIEW: "amber", IGNORED: "gray", FAILED: "red", PENDING: "blue" };
export const EventStatusBadge = ({ status }: { status: string }) => <Badge tone={EVENT_TONE[status] ?? "gray"}>{status.replace("_", " ")}</Badge>;

/** Confidence shown exactly as reported by the model; "n/a" when the model reported none. */
export function Confidence({ value, threshold = 0.85 }: { value: number | null | undefined; threshold?: number }) {
  if (value == null) return <span className="muted" title="No confidence reported by the model">n/a</span>;
  const tone = value >= threshold ? "text-emerald-600" : value >= 0.6 ? "text-amber-600" : "text-red-600";
  return <span className={`font-mono ${tone}`}>{conf(value)}</span>;
}

/** Per-character confidences (lets staff see which characters are uncertain). */
export function CharConfidences({ text, probs }: { text: string; probs: number[] | null | undefined }) {
  if (!probs?.length) return <span className="plate">{text}</span>;
  return (
    <span className="plate inline-flex">
      {text.split("").map((ch, i) => {
        const p = probs[i];
        const cls = p == null ? "" : p >= 0.9 ? "" : p >= 0.6 ? "bg-amber-200 dark:bg-amber-800" : "bg-red-300 dark:bg-red-800";
        return (
          <span key={i} className={`rounded-sm px-[1px] ${cls}`} title={p == null ? "" : `${ch}: ${p.toFixed(2)}`}>
            {ch}
          </span>
        );
      })}
    </span>
  );
}

export function Plate({ visit }: { visit: { plate_display: string | null; plate_canonical: string | null } }) {
  return visit.plate_display || visit.plate_canonical ? <span className="plate">{visit.plate_display || visit.plate_canonical}</span> : <span className="muted italic">no plate</span>;
}

interface Analysis {
  canonical: string | null;
  display: string | null;
  format: string;
  is_valid: boolean;
  is_ambiguous: boolean;
  issues: string[];
  candidates: { canonical: string; display: string; note: string }[];
}

/** Plate input with server-side validation feedback. Suggestions are never applied automatically. */
export function PlateInput({ value, onChange, autoFocus, required }: { value: string; onChange: (v: string) => void; autoFocus?: boolean; required?: boolean }) {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setDebounced(value.trim()), 250);
    return () => window.clearTimeout(t);
  }, [value]);
  const q = useQuery({
    queryKey: ["plate-analyse", debounced],
    queryFn: () => api.get<Analysis>("/plates/analyse", { text: debounced }),
    enabled: debounced.length >= 4,
    staleTime: 60000,
  });
  const a = debounced.length >= 4 ? q.data : undefined;
  return (
    <div className="flex flex-col gap-1">
      <Input
        value={value}
        onChange={(e) => onChange(e.target.value.toUpperCase())}
        placeholder="KL 07 AB 1234"
        className="plate text-base uppercase"
        autoFocus={autoFocus}
        required={required}
        autoComplete="off"
        spellCheck={false}
        maxLength={24}
      />
      {a && (
        <div className="text-xs">
          {a.is_valid && !a.is_ambiguous && <span className="text-emerald-600">✓ {a.display} ({a.format.toLowerCase()})</span>}
          {a.is_ambiguous && <span className="text-amber-600">Ambiguous: {a.issues.join("; ")}</span>}
          {!a.is_valid && <span className="text-red-600">{a.issues.join("; ") || "Not a recognised plate format"}</span>}
          {!!a.candidates.length && (
            <div className="mt-1 flex flex-wrap items-center gap-1">
              <span className="muted">Did you mean:</span>
              {a.candidates.slice(0, 4).map((c) => (
                <button key={c.canonical} type="button" className="plate rounded border border-[var(--border)] px-1.5 py-0.5 hover:bg-[var(--panel-2)]" onClick={() => onChange(c.display)} title={c.note}>
                  {c.display}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function VehicleTypeSelect({ value, onChange, allowEmpty }: { value: string; onChange: (v: string) => void; allowEmpty?: boolean }) {
  return (
    <Select value={value} onChange={(e) => onChange(e.target.value)}>
      {allowEmpty && <option value="">—</option>}
      {VEHICLE_TYPES.map((t) => (
        <option key={t} value={t}>
          {t.charAt(0) + t.slice(1).toLowerCase()}
        </option>
      ))}
    </Select>
  );
}

/** Vehicle category with its confirmation state. An AI suggestion is never shown as a confirmed type. */
export function CategoryBadge({ visit }: { visit: Pick<Visit, "vehicle_type" | "vehicle_type_status" | "vehicle_type_source" | "ai_vehicle_class"> }) {
  const t = visit.vehicle_type ? visit.vehicle_type.charAt(0) + visit.vehicle_type.slice(1).toLowerCase() : "Type unknown";
  if (visit.vehicle_type_status === "CONFIRMED")
    return (
      <Badge tone="green" title={`Confirmed (${visit.vehicle_type_source === "VEHICLE_RECORD" ? "registered vehicle" : "staff"})`}>
        {t}
      </Badge>
    );
  if (visit.vehicle_type_status === "SUGGESTED")
    return (
      <Badge tone="amber" title={`AI suggestion from detector class "${visit.ai_vehicle_class ?? "?"}" - confirm before billing`}>
        {t}? (AI suggestion)
      </Badge>
    );
  return <Badge tone="red">Type unknown - confirm</Badge>;
}

/** Authenticated media (same-origin cookie). */
export function Media({ url, alt, className, video }: { url: string | null | undefined; alt: string; className?: string; video?: boolean }) {
  const [failed, setFailed] = useState(false);
  if (!url || failed)
    return (
      <div className={`muted flex items-center justify-center rounded-lg bg-[var(--panel-2)] text-xs ${className ?? "h-24 w-36"}`}>
        <ImageOff className="mr-1 h-4 w-4" /> {url ? "unavailable" : "no image"}
      </div>
    );
  if (video) return <video src={url} controls className={className} onError={() => setFailed(true)} />;
  return <img src={url} alt={alt} loading="lazy" className={`rounded-lg object-contain ${className ?? ""}`} onError={() => setFailed(true)} />;
}

/** The branch's consent notice (Settings → business.consent_notice_text), to be read to the
 * customer before recording WhatsApp consent (DPDP: consent must be informed). */
export function ConsentNotice() {
  const q = useQuery({ queryKey: ["settings"], queryFn: () => api.get<{ values: Record<string, unknown> }>("/settings"), staleTime: 60_000 });
  const text = q.data?.values["business.consent_notice_text"];
  const version = q.data?.values["business.consent_notice_version"];
  if (typeof text !== "string" || !text.trim()) return null;
  return (
    <div className="rounded-lg border border-blue-300 bg-blue-50 p-3 text-sm text-blue-900 dark:border-blue-800 dark:bg-blue-950 dark:text-blue-100">
      <div className="mb-1 text-xs font-semibold uppercase tracking-wide">Read to the customer{typeof version === "string" ? ` (notice ${version})` : ""}</div>
      {text}
    </div>
  );
}
