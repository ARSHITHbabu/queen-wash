import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
/** Domain widgets shared by pages: status/flag badges, plate input with live validation, media. */
import { useQuery } from "@tanstack/react-query";
import { ImageOff } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import { VEHICLE_TYPES } from "../api/types";
import { FLAG_LABEL, LOCATION_LABEL, STATUS_LABEL, conf } from "../lib/format";
import { Badge, Input, Select } from "./ui";
const STATUS_TONE = {
    ARRIVED: "amber",
    WASH_STARTED: "blue",
    WASH_COMPLETED: "cyan",
    READY_FOR_PICKUP: "green",
    DELIVERED: "gray",
    CANCELLED: "red",
};
export const StatusBadge = ({ status }) => _jsx(Badge, { tone: STATUS_TONE[status] ?? "gray", children: STATUS_LABEL[status] ?? status });
export const LocationBadge = ({ location }) => _jsx(Badge, { tone: "violet", children: LOCATION_LABEL[location] ?? location });
const FLAG_TONE = { NEEDS_REVIEW: "red", UNIDENTIFIED: "red", POSSIBLE_DUPLICATE: "red", OVERSTAY: "amber", NEW_VEHICLE: "blue", UNREGISTERED: "gray" };
export function Flags({ flags, hide = [] }) {
    const shown = flags.filter((f) => !hide.includes(f));
    if (!shown.length)
        return null;
    return (_jsx("span", { className: "flex flex-wrap gap-1", children: shown.map((f) => (_jsx(Badge, { tone: FLAG_TONE[f] ?? "gray", children: FLAG_LABEL[f] ?? f }, f))) }));
}
const EVENT_TONE = { APPLIED: "green", DUPLICATE: "gray", NEEDS_REVIEW: "amber", IGNORED: "gray", FAILED: "red", PENDING: "blue" };
export const EventStatusBadge = ({ status }) => _jsx(Badge, { tone: EVENT_TONE[status] ?? "gray", children: status.replace("_", " ") });
/** Confidence shown exactly as reported by the model; "n/a" when the model reported none. */
export function Confidence({ value, threshold = 0.85 }) {
    if (value == null)
        return _jsx("span", { className: "muted", title: "No confidence reported by the model", children: "n/a" });
    const tone = value >= threshold ? "text-emerald-600" : value >= 0.6 ? "text-amber-600" : "text-red-600";
    return _jsx("span", { className: `font-mono ${tone}`, children: conf(value) });
}
/** Per-character confidences (lets staff see which characters are uncertain). */
export function CharConfidences({ text, probs }) {
    if (!probs?.length)
        return _jsx("span", { className: "plate", children: text });
    return (_jsx("span", { className: "plate inline-flex", children: text.split("").map((ch, i) => {
            const p = probs[i];
            const cls = p == null ? "" : p >= 0.9 ? "" : p >= 0.6 ? "bg-amber-200 dark:bg-amber-800" : "bg-red-300 dark:bg-red-800";
            return (_jsx("span", { className: `rounded-sm px-[1px] ${cls}`, title: p == null ? "" : `${ch}: ${p.toFixed(2)}`, children: ch }, i));
        }) }));
}
export function Plate({ visit }) {
    return visit.plate_display || visit.plate_canonical ? _jsx("span", { className: "plate", children: visit.plate_display || visit.plate_canonical }) : _jsx("span", { className: "muted italic", children: "no plate" });
}
/** Plate input with server-side validation feedback. Suggestions are never applied automatically. */
export function PlateInput({ value, onChange, autoFocus, required }) {
    const [debounced, setDebounced] = useState(value);
    useEffect(() => {
        const t = window.setTimeout(() => setDebounced(value.trim()), 250);
        return () => window.clearTimeout(t);
    }, [value]);
    const q = useQuery({
        queryKey: ["plate-analyse", debounced],
        queryFn: () => api.get("/plates/analyse", { text: debounced }),
        enabled: debounced.length >= 4,
        staleTime: 60000,
    });
    const a = debounced.length >= 4 ? q.data : undefined;
    return (_jsxs("div", { className: "flex flex-col gap-1", children: [_jsx(Input, { value: value, onChange: (e) => onChange(e.target.value.toUpperCase()), placeholder: "KL 07 AB 1234", className: "plate text-base uppercase", autoFocus: autoFocus, required: required, autoComplete: "off", spellCheck: false, maxLength: 24 }), a && (_jsxs("div", { className: "text-xs", children: [a.is_valid && !a.is_ambiguous && _jsxs("span", { className: "text-emerald-600", children: ["\u2713 ", a.display, " (", a.format.toLowerCase(), ")"] }), a.is_ambiguous && _jsxs("span", { className: "text-amber-600", children: ["Ambiguous: ", a.issues.join("; ")] }), !a.is_valid && _jsx("span", { className: "text-red-600", children: a.issues.join("; ") || "Not a recognised plate format" }), !!a.candidates.length && (_jsxs("div", { className: "mt-1 flex flex-wrap items-center gap-1", children: [_jsx("span", { className: "muted", children: "Did you mean:" }), a.candidates.slice(0, 4).map((c) => (_jsx("button", { type: "button", className: "plate rounded border border-[var(--border)] px-1.5 py-0.5 hover:bg-[var(--panel-2)]", onClick: () => onChange(c.display), title: c.note, children: c.display }, c.canonical)))] }))] }))] }));
}
export function VehicleTypeSelect({ value, onChange, allowEmpty }) {
    return (_jsxs(Select, { value: value, onChange: (e) => onChange(e.target.value), children: [allowEmpty && _jsx("option", { value: "", children: "\u2014" }), VEHICLE_TYPES.map((t) => (_jsx("option", { value: t, children: t.charAt(0) + t.slice(1).toLowerCase() }, t)))] }));
}
/** Authenticated media (same-origin cookie). */
export function Media({ url, alt, className, video }) {
    const [failed, setFailed] = useState(false);
    if (!url || failed)
        return (_jsxs("div", { className: `muted flex items-center justify-center rounded-lg bg-[var(--panel-2)] text-xs ${className ?? "h-24 w-36"}`, children: [_jsx(ImageOff, { className: "mr-1 h-4 w-4" }), " ", url ? "unavailable" : "no image"] }));
    if (video)
        return _jsx("video", { src: url, controls: true, className: className, onError: () => setFailed(true) });
    return _jsx("img", { src: url, alt: alt, loading: "lazy", className: `rounded-lg object-contain ${className ?? ""}`, onError: () => setFailed(true) });
}
/** The branch's consent notice (Settings → business.consent_notice_text), to be read to the
 * customer before recording WhatsApp consent (DPDP: consent must be informed). */
export function ConsentNotice() {
    const q = useQuery({ queryKey: ["settings"], queryFn: () => api.get("/settings"), staleTime: 60_000 });
    const text = q.data?.values["business.consent_notice_text"];
    const version = q.data?.values["business.consent_notice_version"];
    if (typeof text !== "string" || !text.trim())
        return null;
    return (_jsxs("div", { className: "rounded-lg border border-blue-300 bg-blue-50 p-3 text-sm text-blue-900 dark:border-blue-800 dark:bg-blue-950 dark:text-blue-100", children: [_jsxs("div", { className: "mb-1 text-xs font-semibold uppercase tracking-wide", children: ["Read to the customer", typeof version === "string" ? ` (notice ${version})` : ""] }), text] }));
}
