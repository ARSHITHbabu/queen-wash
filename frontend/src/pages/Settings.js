import { jsx as _jsx, jsxs as _jsxs, Fragment as _Fragment } from "react/jsx-runtime";
/** Owner settings: tunable settings, business profile, staff accounts, prices and message templates. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Pencil, Plus, RotateCcw, Save } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { api } from "../api/client";
import { VEHICLE_TYPES } from "../api/types";
import { Badge, Button, Card, Checkbox, Empty, ErrorBox, Field, Input, Modal, Notice, PageHeader, Select, Spinner, Table, Tabs, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { dateTime, label, rupees } from "../lib/format";
const TABS = [
    { id: "general", label: "General settings" },
    { id: "business", label: "Business profile" },
    { id: "staff", label: "Staff accounts" },
    { id: "prices", label: "Prices" },
    { id: "templates", label: "Message templates" },
];
export default function Settings() {
    const [params, setParams] = useSearchParams();
    const raw = params.get("tab");
    const tab = raw && TABS.some((t) => t.id === raw) ? raw : "general";
    return (_jsxs("div", { className: "mx-auto max-w-6xl", children: [_jsx(PageHeader, { title: "Settings", sub: "Changes are saved per branch and recorded in the audit log." }), _jsx(Tabs, { tabs: TABS, value: tab, onChange: (t) => setParams(t === "general" ? {} : { tab: t }, { replace: true }) }), _jsxs("div", { className: "mt-4", children: [tab === "general" && _jsx(SettingsForm, { exclude: ["business."] }), tab === "business" && _jsx(BusinessTab, {}), tab === "staff" && _jsx(StaffTab, {}), tab === "prices" && _jsx(PricesTab, {}), tab === "templates" && _jsx(TemplatesTab, {})] })] }));
}
/** Mirrors backend settings_service bounds (server re-validates). */
const BOUNDS = {
    "recognition.confidence_threshold": [0, 1],
    "recognition.min_plate_detection_confidence": [0.05, 0.99],
    "recognition.min_vehicle_confidence": [0.05, 0.99],
    "recognition.min_vehicle_area_ratio": [0, 0.5],
    "recognition.video_sample_fps": [0.5, 30],
    "recognition.unidentified_min_frames": [1, 100],
    "recognition.min_agreement": [0, 1],
    "recognition.min_support": [1, 20],
    "recognition.uncorroborated_threshold": [0, 1],
    "recognition.unidentified_min_area_ratio": [0, 1],
    "dedup.entry_seconds": [0, 86400],
    "dedup.bay_seconds": [0, 86400],
    "visits.stale_open_visit_hours": [1, 168],
    "workflow.ready_delay_minutes": [0, 240],
    "notifications.max_attempts": [1, 10],
    "billing.gst_rate_percent": [0, 28],
    "health.source_offline_seconds": [30, 3600],
    "retention.media_days": [1, 3650],
    "retention.unregistered_read_days": [1, 3650],
    "retention.upload_days": [1, 3650],
    "retention.inactive_customer_years": [1, 10],
};
/** Settings whose default is a float (JSON loses the int/float distinction). Everything else numeric is an integer. */
const FLOAT_KEYS = new Set([
    "recognition.confidence_threshold",
    "recognition.min_plate_detection_confidence",
    "recognition.min_vehicle_confidence",
    "recognition.min_vehicle_area_ratio",
    "recognition.video_sample_fps",
    "recognition.min_agreement",
    "recognition.uncorroborated_threshold",
    "recognition.unidentified_min_area_ratio",
    "billing.gst_rate_percent",
]);
/** Human labels and explanations. Keys without an entry fall back to a readable key. */
const META = {
    "recognition.enabled": { label: "AI number-plate recognition", hint: "Switch off to run fully manually (camera fault, poor light, model problems)." },
    "recognition.confidence_threshold": { label: "Auto-link confidence", hint: "Plate reads at or above this are applied automatically; lower reads go to the review queue." },
    "recognition.min_support": { label: "Minimum independent reads", hint: "Reads confirmed by fewer frames/engines than this need the stricter threshold below." },
    "recognition.uncorroborated_threshold": { label: "Uncorroborated read threshold", hint: "Confidence required when only one OCR engine/frame supports a read. 1.00 = accept only reads confirmed by two engines or frames (strictest; see docs/ACCURACY_IMPROVEMENTS.md)." },
    "recognition.min_agreement": { label: "Minimum agreement", hint: "Share of valid reads that must agree on the chosen plate." },
    "recognition.min_plate_detection_confidence": { label: "Minimum plate detection confidence" },
    "recognition.min_vehicle_confidence": { label: "Minimum vehicle detection confidence" },
    "recognition.min_vehicle_area_ratio": { label: "Minimum vehicle size", hint: "Fraction of the frame; ignores small background vehicles." },
    "recognition.video_sample_fps": { label: "Video sampling rate (frames/second)" },
    "recognition.unidentified_min_frames": { label: "Frames before an unidentified vehicle is recorded" },
    "recognition.create_unidentified_visits": { label: "Create visits for vehicles without a readable plate" },
    "recognition.unidentified_min_area_ratio": { label: "Minimum size for unidentified vehicles" },
    "recognition.ocr_engines": { label: "OCR engines (JSON list)" },
    "models.vehicle_detector": { label: "Vehicle detector model", hint: "Must exist in the models folder; reload models after changing." },
    "models.plate_detector": { label: "Plate detector model", hint: "Must exist in the models folder; check licence clearance on System health." },
    "models.ocr_model": { label: "OCR model" },
    "dedup.entry_seconds": { label: "Ignore repeat entry reads for (seconds)" },
    "dedup.bay_seconds": { label: "Ignore repeat bay reads for (seconds)" },
    "visits.stale_open_visit_hours": { label: "Treat open visits as stale after (hours)" },
    "workflow.ready_delay_minutes": { label: "Drying / finishing time before “Ready” (minutes)" },
    "workflow.require_paid_bill_for_delivery": { label: "Require a paid bill before delivery" },
    "workflow.allow_bay_skip": { label: "Allow vehicles to skip Bay 2" },
    "workflow.overstay_minutes": { label: "Overstay alert limits per stage (minutes, JSON)" },
    "notifications.checkin_enabled": { label: "Send WhatsApp on check-in" },
    "notifications.ready_enabled": { label: "Send WhatsApp when ready" },
    "notifications.receipt_enabled": { label: "Send WhatsApp receipt" },
    "notifications.language": { label: "Message language code" },
    "notifications.max_attempts": { label: "Maximum send attempts" },
    "notifications.retry_backoff_seconds": { label: "Retry delays (seconds, JSON list)" },
    "notifications.mock_failure_phone_suffix": { label: "Test: simulated failure for numbers ending in", hint: "Only used by the simulated provider." },
    "billing.gst_enabled": { label: "Charge GST" },
    "billing.gst_rate_percent": { label: "GST rate (%)" },
    "billing.sac_code": { label: "SAC code" },
    "billing.counter_cancel_same_day_only": { label: "Counter staff can cancel bills only on the same day" },
    "billing.max_counter_discount_percent": { label: "Largest discount counter staff may give (%)", hint: "Bigger discounts need the owner. Every discount needs a reason." },
    "health.source_offline_seconds": { label: "Alert when a camera is silent for (seconds)" },
    "retention.media_days": { label: "Keep camera images for (days)" },
    "retention.unregistered_read_days": { label: "Keep unregistered plate reads for (days)" },
    "retention.upload_days": { label: "Keep uploaded files for (days)" },
    "retention.inactive_customer_years": { label: "Anonymise inactive customers after (years)" },
    "business.opening_hours": { label: "Opening hours (JSON)", hint: "{\"open\": \"07:00\", \"close\": \"20:00\", \"days\": [0..6]} — Monday is 0. Used for utilisation." },
    "business.consent_notice_version": { label: "Consent notice version", hint: "Change when the notice text changes so new consent is recorded." },
    "business.consent_notice_text": { label: "Consent notice shown to customers" },
};
const GROUPS = {
    recognition: "Recognition",
    models: "AI models",
    dedup: "Duplicate reads",
    visits: "Visits",
    workflow: "Workflow",
    notifications: "WhatsApp notifications",
    billing: "Billing",
    health: "Monitoring",
    retention: "Data retention",
    business: "Business",
};
const kindOf = (def) => typeof def === "boolean" ? "bool" : typeof def === "number" ? "number" : typeof def === "string" ? (def.length > 80 ? "longtext" : "text") : "json";
/** Value -> editable representation. */
const toDraft = (kind, v) => (kind === "bool" ? Boolean(v) : kind === "json" ? JSON.stringify(v, null, 2) : v == null ? "" : String(v));
/** Editable representation -> value, or an error message. */
function parseDraft(key, kind, d) {
    if (kind === "bool")
        return { value: d };
    if (kind === "text" || kind === "longtext")
        return { value: d };
    if (kind === "number") {
        const s = String(d).trim();
        if (s === "" || !Number.isFinite(Number(s)))
            return { error: "Enter a number" };
        const n = Number(s);
        if (!FLOAT_KEYS.has(key) && !Number.isInteger(n))
            return { error: "Enter a whole number" };
        const b = BOUNDS[key];
        if (b && (n < b[0] || n > b[1]))
            return { error: `Must be between ${b[0]} and ${b[1]}` };
        return { value: n };
    }
    try {
        return { value: JSON.parse(String(d)) };
    }
    catch {
        return { error: "Not valid JSON" };
    }
}
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const showDefault = (v) => (typeof v === "string" ? (v.length > 60 ? v.slice(0, 60) + "…" : v || "(empty)") : typeof v === "boolean" ? (v ? "on" : "off") : JSON.stringify(v));
function SettingsForm({ include, exclude, intro }) {
    const qc = useQueryClient();
    const q = useQuery({ queryKey: ["settings"], queryFn: () => api.get("/settings") });
    const [draft, setDraft] = useState({});
    const [saved, setSaved] = useState(null);
    const keys = useMemo(() => {
        if (!q.data)
            return [];
        return Object.keys(q.data.defaults).filter((k) => (!include || include.some((p) => k.startsWith(p))) && !(exclude ?? []).some((p) => k.startsWith(p)));
    }, [q.data, include, exclude]);
    const kinds = useMemo(() => Object.fromEntries(keys.map((k) => [k, kindOf(q.data.defaults[k])])), [keys, q.data]);
    // Pending edits: key -> parsed result (only keys that differ from the stored value).
    const pending = useMemo(() => {
        const out = {};
        if (!q.data)
            return out;
        for (const [k, d] of Object.entries(draft)) {
            if (!kinds[k])
                continue;
            const r = parseDraft(k, kinds[k], d);
            if (r.error || !same(r.value, q.data.values[k]))
                out[k] = r;
        }
        return out;
    }, [draft, kinds, q.data]);
    const errors = Object.entries(pending).filter(([, r]) => r.error);
    const changed = Object.keys(pending);
    const save = useMutation({
        mutationFn: () => api.put("/settings", { values: Object.fromEntries(changed.map((k) => [k, pending[k].value])) }),
        onSuccess: (r) => {
            qc.setQueryData(["settings"], (old) => (old ? { ...old, values: r.values } : old));
            qc.invalidateQueries({ queryKey: ["settings"] });
            setDraft({});
            setSaved(r.changed);
        },
    });
    // Drop the "saved" note when editing again.
    useEffect(() => {
        if (changed.length)
            setSaved(null);
    }, [changed.length]);
    if (q.isPending)
        return _jsx(Spinner, {});
    if (q.error)
        return _jsx(ErrorBox, { error: q.error });
    const { values, defaults } = q.data;
    const valueOf = (k) => (k in draft ? draft[k] : toDraft(kinds[k], values[k]));
    const set = (k, v) => setDraft((p) => ({ ...p, [k]: v }));
    const groups = new Map();
    for (const k of keys) {
        const g = k.split(".")[0];
        groups.set(g, [...(groups.get(g) ?? []), k]);
    }
    const aiWasOn = values["recognition.enabled"] !== false;
    const aiNowOff = keys.includes("recognition.enabled") && valueOf("recognition.enabled") === false;
    const onSubmit = (e) => {
        e.preventDefault();
        if (!changed.length || errors.length)
            return;
        save.mutate();
    };
    return (_jsxs("form", { onSubmit: onSubmit, className: "flex flex-col gap-4", children: [intro, aiNowOff && (_jsxs(Notice, { tone: aiWasOn ? "amber" : "blue", children: [_jsx("strong", { children: aiWasOn ? "You are switching AI recognition off." : "AI recognition is off." }), " Cameras and uploads will no longer read number plates and no visits will be created or moved automatically. ", _jsx("strong", { children: "Manual check-in keeps working" }), ": counter staff can still check vehicles in, bay staff can use the manual buttons on the tablet, and anyone can use \u201CRecord detection manually\u201D on the Cameras page. Billing and WhatsApp messages continue as normal."] })), [...groups.entries()].map(([g, ks]) => (_jsx(Card, { title: GROUPS[g] ?? label(g), children: _jsx("div", { className: "grid gap-x-6 gap-y-4 md:grid-cols-2", children: ks.map((k) => {
                        const kind = kinds[k];
                        const meta = META[k];
                        const dirty = k in pending;
                        const err = pending[k]?.error;
                        const isDefault = same(dirty && !err ? pending[k].value : values[k], defaults[k]);
                        const b = BOUNDS[k];
                        const hint = (_jsxs("span", { className: "flex flex-wrap items-center gap-x-2", children: [meta?.hint && _jsx("span", { children: meta.hint }), _jsxs("span", { children: ["Default: ", _jsx("span", { className: "font-mono", children: showDefault(defaults[k]) }), b && ` · range ${b[0]}–${b[1]}`] }), !isDefault && (_jsxs("button", { type: "button", className: "inline-flex items-center gap-0.5 text-blue-700 underline dark:text-blue-300", onClick: () => set(k, toDraft(kind, defaults[k])), children: [_jsx(RotateCcw, { className: "h-3 w-3" }), " use default"] }))] }));
                        const wide = kind === "json" || kind === "longtext";
                        return (_jsx("div", { className: clsx("rounded-lg", wide && "md:col-span-2", dirty && "ring-2 ring-amber-400 ring-offset-4 ring-offset-[var(--panel)]"), children: kind === "bool" ? (_jsxs("div", { className: "flex flex-col", children: [_jsx(Checkbox, { label: _jsx("span", { className: "font-medium", children: meta?.label ?? label(k.split(".").slice(1).join(" ")) }), checked: Boolean(valueOf(k)), onChange: (v) => set(k, v) }), _jsx("span", { className: "muted text-xs", children: hint })] })) : (_jsx(Field, { label: meta?.label ?? label(k.split(".").slice(1).join(" ")), hint: hint, error: err, children: kind === "number" ? (_jsx(Input, { type: "number", inputMode: "decimal", step: FLOAT_KEYS.has(k) ? (b && b[1] <= 1 ? 0.01 : 0.1) : 1, min: b?.[0], max: b?.[1], value: String(valueOf(k)), onChange: (e) => set(k, e.target.value) })) : kind === "text" ? (_jsx(Input, { value: String(valueOf(k)), onChange: (e) => set(k, e.target.value), maxLength: 4000 })) : (_jsx(Textarea, { className: clsx(kind === "json" && "font-mono text-xs"), rows: kind === "json" ? Math.min(8, String(valueOf(k)).split("\n").length + 1) : 4, value: String(valueOf(k)), onChange: (e) => set(k, e.target.value), spellCheck: kind !== "json" })) })) }, k));
                    }) }) }, g))), _jsxs("div", { className: "panel sticky bottom-0 z-10 flex flex-wrap items-center gap-3 p-3 shadow-lg", children: [_jsxs("span", { className: "muted flex-1 text-sm", children: [changed.length ? `${changed.length} unsaved change${changed.length > 1 ? "s" : ""}` : saved ? (saved.length ? `Saved: ${saved.length} setting${saved.length > 1 ? "s" : ""} changed.` : "Nothing changed.") : "No unsaved changes.", !!errors.length && _jsxs("span", { className: "ml-2 text-red-600", children: ["Fix ", errors.length, " invalid value", errors.length > 1 ? "s" : "", " first."] })] }), _jsx(ErrorBox, { error: save.error, className: "w-full" }), _jsx(Button, { type: "button", variant: "ghost", disabled: !Object.keys(draft).length || save.isPending, onClick: () => setDraft({}), children: "Discard" }), _jsxs(Button, { type: "submit", variant: "primary", disabled: !changed.length || !!errors.length, loading: save.isPending, children: [_jsx(Save, { className: "h-4 w-4" }), " Save changes"] })] })] }));
}
const GSTIN_RE = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;
function BusinessTab() {
    const qc = useQueryClient();
    const q = useQuery({ queryKey: ["settings", "branch"], queryFn: () => api.get("/branch") });
    const [form, setForm] = useState({ name: "", address: "", phone: "", gstin: "" });
    const [ok, setOk] = useState(false);
    useEffect(() => {
        if (q.data)
            setForm({ name: q.data.name ?? "", address: q.data.address ?? "", phone: q.data.phone ?? "", gstin: q.data.gstin ?? "" });
    }, [q.data]);
    const save = useMutation({
        mutationFn: (body) => api.patch("/branch", body),
        onSuccess: (b) => {
            qc.setQueryData(["settings", "branch"], b);
            setOk(true);
        },
    });
    if (q.isPending)
        return _jsx(Spinner, {});
    if (q.error)
        return _jsx(ErrorBox, { error: q.error });
    const b = q.data;
    const gstinErr = form.gstin && !GSTIN_RE.test(form.gstin) ? "GSTIN format: 15 characters, e.g. 32ABCDE1234F1Z5" : null;
    const diff = Object.fromEntries(Object.entries(form).filter(([k, v]) => v !== (b[k] ?? "")));
    const set = (k, v) => {
        setOk(false);
        setForm((p) => ({ ...p, [k]: v }));
    };
    return (_jsxs("div", { className: "flex flex-col gap-4", children: [_jsx(Card, { title: "Business profile", children: _jsxs("form", { className: "grid gap-4 md:grid-cols-2", onSubmit: (e) => {
                        e.preventDefault();
                        if (!gstinErr && form.name.trim() && Object.keys(diff).length)
                            save.mutate(diff);
                    }, children: [_jsx(Field, { label: "Business name", error: !form.name.trim() ? "Required" : null, children: _jsx(Input, { value: form.name, onChange: (e) => set("name", e.target.value), maxLength: 120, required: true }) }), _jsx(Field, { label: "Phone", hint: "Printed on bills and receipts.", children: _jsx(Input, { value: form.phone, onChange: (e) => set("phone", e.target.value), maxLength: 20, inputMode: "tel" }) }), _jsx(Field, { label: "Address", className: "md:col-span-2", children: _jsx(Textarea, { value: form.address, onChange: (e) => set("address", e.target.value), maxLength: 500, rows: 3 }) }), _jsx(Field, { label: "GSTIN", hint: "Leave empty if not GST registered.", error: gstinErr, children: _jsx(Input, { value: form.gstin, onChange: (e) => set("gstin", e.target.value.toUpperCase().trim()), maxLength: 15, className: "font-mono" }) }), _jsxs("div", { className: "muted grid grid-cols-2 gap-2 self-end text-sm", children: [_jsx("span", { children: "Time zone" }), _jsx("span", { children: b.timezone }), _jsx("span", { children: "Bill number prefix" }), _jsx("span", { className: "font-mono", children: b.bill_prefix })] }), _jsxs("div", { className: "flex flex-wrap items-center gap-3 md:col-span-2", children: [_jsxs(Button, { type: "submit", variant: "primary", loading: save.isPending, disabled: !Object.keys(diff).length || !!gstinErr || !form.name.trim(), children: [_jsx(Save, { className: "h-4 w-4" }), " Save profile"] }), ok && !Object.keys(diff).length && _jsx("span", { className: "text-sm text-emerald-600", children: "Saved." }), _jsx(ErrorBox, { error: save.error, className: "w-full" })] })] }) }), _jsx(SettingsForm, { include: ["business."] })] }));
}
// ============================================================================= staff accounts
const ROLES = [
    { id: "OWNER", label: "Owner", hint: "Everything, including settings and reports" },
    { id: "COUNTER", label: "Counter", hint: "Check-in, billing, customers, notifications" },
    { id: "BAY", label: "Bay", hint: "Tablet: wash progress and manual detections" },
];
function StaffTab() {
    const qc = useQueryClient();
    const { user: me } = useAuth();
    const q = useQuery({ queryKey: ["users"], queryFn: () => api.get("/users") });
    const [creating, setCreating] = useState(false);
    const [resetFor, setResetFor] = useState(null);
    const update = useMutation({
        mutationFn: ({ id, body }) => api.patch(`/users/${id}`, body),
        onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }),
    });
    return (_jsxs(Card, { title: "Staff accounts", padded: false, actions: _jsxs(Button, { size: "sm", variant: "primary", onClick: () => setCreating(true), children: [_jsx(Plus, { className: "h-4 w-4" }), " Add staff"] }), children: [update.error && (_jsx("div", { className: "p-3", children: _jsx(ErrorBox, { error: update.error }) })), q.isPending ? (_jsx(Spinner, {})) : q.error ? (_jsx("div", { className: "p-4", children: _jsx(ErrorBox, { error: q.error }) })) : (_jsx(Table, { head: ["Name", "Login", "Role", "Status", "Last sign-in", ""], empty: !q.data.length, children: q.data.map((u) => {
                    const self = u.id === me?.id;
                    const busy = update.isPending && update.variables?.id === u.id;
                    return (_jsxs("tr", { className: clsx(!u.active && "opacity-60"), children: [_jsxs("td", { className: "font-medium", children: [u.name, " ", self && _jsx(Badge, { tone: "blue", children: "you" }), u.must_change_password && _jsx("div", { className: "muted text-xs", children: "must change password" })] }), _jsxs("td", { className: "text-xs", children: [u.email && _jsx("div", { children: u.email }), u.phone && _jsx("div", { children: u.phone })] }), _jsx("td", { children: _jsx(Select, { "aria-label": `Role for ${u.name}`, value: u.role, disabled: busy, className: "h-8", onChange: (e) => update.mutate({ id: u.id, body: { role: e.target.value } }), children: ROLES.map((r) => (_jsx("option", { value: r.id, children: r.label }, r.id))) }) }), _jsxs("td", { children: [u.active ? _jsx(Badge, { tone: "green", children: "Active" }) : _jsx(Badge, { tone: "gray", children: "Disabled" }), u.locked_until && new Date(u.locked_until) > new Date() && _jsxs(Badge, { tone: "red", children: ["Locked until ", dateTime(u.locked_until)] })] }), _jsx("td", { className: "text-xs whitespace-nowrap", children: dateTime(u.last_login_at) }), _jsx("td", { children: _jsxs("div", { className: "flex flex-wrap justify-end gap-2", children: [_jsx(Button, { size: "sm", variant: u.active ? "ghost" : "secondary", loading: busy, onClick: () => update.mutate({ id: u.id, body: { active: !u.active } }), children: u.active ? "Disable" : "Enable" }), !self && (_jsx(Button, { size: "sm", variant: "ghost", onClick: () => setResetFor(u), children: "Reset password" }))] }) })] }, u.id));
                }) })), _jsx("p", { className: "muted p-3 text-xs", children: "Disabling an account or resetting its password signs that person out everywhere. Your own role, status and password cannot be changed here." }), _jsx(CreateUserModal, { open: creating, onClose: () => setCreating(false) }), _jsx(ResetPasswordModal, { user: resetFor, onClose: () => setResetFor(null) })] }));
}
function CreateUserModal({ open, onClose }) {
    const qc = useQueryClient();
    const empty = { name: "", email: "", phone: "", role: "COUNTER", password: "" };
    const [f, setF] = useState(empty);
    const m = useMutation({
        mutationFn: () => api.post("/users", { name: f.name.trim(), email: f.email.trim() || null, phone: f.phone.trim() || null, role: f.role, password: f.password }),
        onSuccess: () => {
            qc.invalidateQueries({ queryKey: ["users"] });
            setF(empty);
            onClose();
        },
    });
    const noLogin = !f.email.trim() && !f.phone.trim();
    const shortPw = f.password.length > 0 && f.password.length < 8;
    return (_jsx(Modal, { open: open, onClose: onClose, title: "Add staff account", children: _jsxs("form", { className: "flex flex-col gap-3", onSubmit: (e) => {
                e.preventDefault();
                if (!noLogin && f.password.length >= 8 && f.name.trim())
                    m.mutate();
            }, children: [_jsx(Field, { label: "Name", children: _jsx(Input, { value: f.name, onChange: (e) => setF({ ...f, name: e.target.value }), required: true, maxLength: 120, autoFocus: true }) }), _jsxs("div", { className: "grid gap-3 sm:grid-cols-2", children: [_jsx(Field, { label: "Email", error: noLogin && f.name ? "Enter an email or a phone number to sign in with" : null, children: _jsx(Input, { type: "email", value: f.email, onChange: (e) => setF({ ...f, email: e.target.value }), autoComplete: "off" }) }), _jsx(Field, { label: "Mobile number", children: _jsx(Input, { type: "tel", inputMode: "tel", value: f.phone, onChange: (e) => setF({ ...f, phone: e.target.value }), maxLength: 20, autoComplete: "off" }) })] }), _jsx(Field, { label: "Role", hint: ROLES.find((r) => r.id === f.role)?.hint, children: _jsx(Select, { value: f.role, onChange: (e) => setF({ ...f, role: e.target.value }), children: ROLES.map((r) => (_jsx("option", { value: r.id, children: r.label }, r.id))) }) }), _jsx(Field, { label: "Temporary password", hint: "At least 8 characters. Share it privately.", error: shortPw ? "At least 8 characters" : null, children: _jsx(Input, { type: "password", value: f.password, onChange: (e) => setF({ ...f, password: e.target.value }), minLength: 8, required: true, autoComplete: "new-password" }) }), _jsx(ErrorBox, { error: m.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", variant: "ghost", onClick: onClose, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", loading: m.isPending, disabled: noLogin || f.password.length < 8 || !f.name.trim(), children: "Create account" })] })] }) }));
}
function ResetPasswordModal({ user, onClose }) {
    const [pw, setPw] = useState("");
    const [done, setDone] = useState(false);
    const m = useMutation({ mutationFn: () => api.patch(`/users/${user.id}`, { password: pw }), onSuccess: () => setDone(true) });
    const close = () => {
        setPw("");
        setDone(false);
        m.reset();
        onClose();
    };
    return (_jsx(Modal, { open: !!user, onClose: close, title: `Reset password — ${user?.name ?? ""}`, children: done ? (_jsxs("div", { className: "flex flex-col gap-3", children: [_jsxs(Notice, { tone: "green", children: ["Password changed. ", user?.name, " has been signed out and must use the new password."] }), _jsx("div", { className: "flex justify-end", children: _jsx(Button, { variant: "primary", onClick: close, children: "Done" }) })] })) : (_jsxs("form", { className: "flex flex-col gap-3", onSubmit: (e) => {
                e.preventDefault();
                if (pw.length >= 8)
                    m.mutate();
            }, children: [_jsx(Field, { label: "New password", hint: "At least 8 characters.", error: pw && pw.length < 8 ? "At least 8 characters" : null, children: _jsx(Input, { type: "password", value: pw, onChange: (e) => setPw(e.target.value), minLength: 8, required: true, autoFocus: true, autoComplete: "new-password" }) }), _jsx(ErrorBox, { error: m.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", variant: "ghost", onClick: close, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", loading: m.isPending, disabled: pw.length < 8, children: "Set password" })] })] })) }));
}
function PricesTab() {
    const q = useQuery({ queryKey: ["prices"], queryFn: () => api.get("/prices") });
    const [editing, setEditing] = useState(null);
    if (q.isPending)
        return _jsx(Spinner, {});
    if (q.error)
        return _jsx(ErrorBox, { error: q.error });
    const { current, history } = q.data;
    return (_jsxs("div", { className: "flex flex-col gap-4", children: [_jsxs(Card, { title: "Wash prices", padded: false, children: [_jsx(Table, { head: ["Vehicle type", "Price", "Since", "Note", ""], children: VEHICLE_TYPES.map((t) => {
                            const p = current[t];
                            return (_jsxs("tr", { children: [_jsx("td", { className: "font-medium", children: label(t) }), _jsx("td", { className: "tabular-nums", children: p ? rupees(p.amount_paise) : _jsx("span", { className: "muted", children: "not set" }) }), _jsx("td", { className: "text-xs whitespace-nowrap", children: p ? dateTime(p.effective_from) : "—" }), _jsx("td", { className: "max-w-xs text-xs", children: p?.note ?? "" }), _jsx("td", { className: "text-right", children: _jsxs(Button, { size: "sm", variant: "ghost", onClick: () => setEditing(t), children: [_jsx(Pencil, { className: "h-4 w-4" }), " Change"] }) })] }, t));
                        }) }), _jsx("p", { className: "muted p-3 text-xs", children: "New prices apply to bills created from now on. Existing bills keep their price." })] }), _jsx(Card, { title: "Price history", padded: false, children: _jsx(Table, { head: ["When", "Vehicle type", "Price", "Note"], empty: !history.length, children: history.slice(0, 50).map((h) => (_jsxs("tr", { children: [_jsx("td", { className: "text-xs whitespace-nowrap", children: dateTime(h.effective_from) }), _jsx("td", { children: label(h.vehicle_type) }), _jsx("td", { className: "tabular-nums", children: rupees(h.amount_paise) }), _jsx("td", { className: "text-xs", children: h.note ?? "" })] }, h.id))) }) }), _jsx(PriceModal, { type: editing, current: editing ? current[editing] : undefined, onClose: () => setEditing(null) })] }));
}
function PriceModal({ type, current, onClose }) {
    const qc = useQueryClient();
    const [amount, setAmount] = useState("");
    const [note, setNote] = useState("");
    useEffect(() => {
        setAmount(current ? String(current.amount_paise / 100) : "");
        setNote("");
    }, [type, current]);
    const valid = /^\d+(\.\d{1,2})?$/.test(amount.trim()) && Number(amount) <= 100000;
    const m = useMutation({
        mutationFn: () => api.post("/prices", { vehicle_type: type, amount_paise: Math.round(Number(amount) * 100), note: note.trim() || null }),
        onSuccess: () => {
            qc.invalidateQueries({ queryKey: ["prices"] });
            onClose();
        },
    });
    const close = () => {
        m.reset();
        onClose();
    };
    return (_jsx(Modal, { open: !!type, onClose: close, title: `Price for ${label(type)}`, children: _jsxs("form", { className: "flex flex-col gap-3", onSubmit: (e) => {
                e.preventDefault();
                if (valid)
                    m.mutate();
            }, children: [_jsx(Field, { label: "Price (\u20B9)", hint: current ? `Currently ${rupees(current.amount_paise)}` : "No price set yet", error: amount && !valid ? "Enter an amount up to ₹1,00,000 with at most 2 decimals" : null, children: _jsx(Input, { inputMode: "decimal", value: amount, onChange: (e) => setAmount(e.target.value), required: true, autoFocus: true }) }), _jsx(Field, { label: "Note (optional)", hint: "Why the price changed \u2014 kept in the audit log.", children: _jsx(Input, { value: note, onChange: (e) => setNote(e.target.value), maxLength: 500 }) }), _jsx(ErrorBox, { error: m.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", variant: "ghost", onClick: close, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", loading: m.isPending, disabled: !valid, children: "Save price" })] })] }) }));
}
/** Highlights {{variables}} in a template body. */
function TemplateBody({ body }) {
    const parts = body.split(/(\{\{[^}]+\}\})/g);
    return (_jsx("p", { className: "text-sm whitespace-pre-wrap", children: parts.map((p, i) => /^\{\{[^}]+\}\}$/.test(p) ? (_jsx("span", { className: "rounded bg-blue-100 px-1 font-mono text-xs text-blue-800 dark:bg-blue-950 dark:text-blue-200", children: p }, i)) : (_jsx("span", { children: p }, i))) }));
}
function TemplatesTab() {
    const qc = useQueryClient();
    const q = useQuery({ queryKey: ["templates"], queryFn: () => api.get("/templates") });
    const [editing, setEditing] = useState(null);
    const toggle = useMutation({
        mutationFn: (t) => api.patch(`/templates/${t.id}`, { enabled: !t.enabled }),
        onSuccess: () => qc.invalidateQueries({ queryKey: ["templates"] }),
    });
    return (_jsxs("div", { className: "flex flex-col gap-4", children: [_jsxs(Notice, { tone: "blue", children: ["WhatsApp business messages must use templates approved by Meta. The \u201Cprovider template name\u201D must match the approved template exactly, and the variables listed here are sent in order as ", "{{1}}", ", ", "{{2}}", ", \u2026 The body below is the preview text used in the app and by the simulated provider."] }), _jsx("div", { className: "flex justify-end", children: _jsxs(Button, { variant: "primary", onClick: () => setEditing("new"), children: [_jsx(Plus, { className: "h-4 w-4" }), " New template"] }) }), _jsx(ErrorBox, { error: toggle.error }), q.isPending ? (_jsx(Spinner, {})) : q.error ? (_jsx(ErrorBox, { error: q.error })) : !q.data.length ? (_jsx(Empty, { children: "No templates yet." })) : (_jsx("div", { className: "grid gap-3 md:grid-cols-2", children: q.data.map((t) => (_jsxs(Card, { title: _jsxs("span", { className: "flex flex-wrap items-center gap-2", children: [_jsx("span", { className: "font-mono", children: t.code }), _jsx(Badge, { tone: "violet", children: t.language }), t.enabled ? _jsx(Badge, { tone: "green", children: "Enabled" }) : _jsx(Badge, { tone: "gray", children: "Disabled" })] }), actions: _jsxs(_Fragment, { children: [_jsx(Button, { size: "sm", variant: "ghost", loading: toggle.isPending && toggle.variables?.id === t.id, onClick: () => toggle.mutate(t), children: t.enabled ? "Disable" : "Enable" }), _jsxs(Button, { size: "sm", onClick: () => setEditing(t), children: [_jsx(Pencil, { className: "h-4 w-4" }), " Edit"] })] }), children: [_jsxs("div", { className: "muted mb-2 text-xs", children: ["Provider template ", _jsx("span", { className: "font-mono", children: t.provider_template_name }), " \u00B7 ", label(t.category)] }), _jsx(TemplateBody, { body: t.body }), !!t.params.length && (_jsxs("div", { className: "muted mt-2 text-xs", children: ["Variables: ", t.params.map((p, i) => `{{${i + 1}}} = ${p}`).join(", ")] }))] }, t.id))) })), _jsx(TemplateModal, { value: editing, onClose: () => setEditing(null) })] }));
}
function TemplateModal({ value, onClose }) {
    const qc = useQueryClient();
    const isNew = value === "new";
    const [f, setF] = useState({ code: "", language: "en", provider_template_name: "", category: "UTILITY", body: "", params: "", enabled: true });
    useEffect(() => {
        if (value && value !== "new")
            setF({ code: value.code, language: value.language, provider_template_name: value.provider_template_name, category: value.category, body: value.body, params: value.params.join(", "), enabled: value.enabled });
        else if (value === "new")
            setF({ code: "", language: "en", provider_template_name: "", category: "UTILITY", body: "", params: "", enabled: true });
    }, [value]);
    const params = f.params
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
    const m = useMutation({
        mutationFn: () => isNew
            ? api.post("/templates", { code: f.code.trim().toUpperCase(), language: f.language.trim(), provider_template_name: f.provider_template_name.trim(), category: f.category, body: f.body, params, enabled: f.enabled })
            : api.patch(`/templates/${value.id}`, { provider_template_name: f.provider_template_name.trim(), body: f.body, params, enabled: f.enabled }),
        onSuccess: () => {
            qc.invalidateQueries({ queryKey: ["templates"] });
            onClose();
        },
    });
    const close = () => {
        m.reset();
        onClose();
    };
    const valid = f.provider_template_name.trim().length >= 2 && f.body.trim().length > 0 && f.body.length <= 1024 && (!isNew || (f.code.trim().length >= 2 && f.language.trim()));
    return (_jsx(Modal, { open: !!value, onClose: close, title: isNew ? "New message template" : `Edit template ${value?.code ?? ""}`, wide: true, children: _jsxs("form", { className: "grid gap-3 md:grid-cols-2", onSubmit: (e) => {
                e.preventDefault();
                if (valid)
                    m.mutate();
            }, children: [_jsx(Field, { label: "Code", hint: "e.g. READY, CHECKIN, RECEIPT", children: _jsx(Input, { value: f.code, onChange: (e) => setF({ ...f, code: e.target.value.toUpperCase() }), disabled: !isNew, maxLength: 40, className: "font-mono" }) }), _jsx(Field, { label: "Language", hint: "e.g. en, ml", children: _jsx(Input, { value: f.language, onChange: (e) => setF({ ...f, language: e.target.value }), disabled: !isNew, maxLength: 10 }) }), _jsx(Field, { label: "Provider template name", hint: "Exactly as approved in WhatsApp Manager.", children: _jsx(Input, { value: f.provider_template_name, onChange: (e) => setF({ ...f, provider_template_name: e.target.value }), maxLength: 100, className: "font-mono", required: true }) }), _jsx(Field, { label: "Category", children: _jsx(Select, { value: f.category, onChange: (e) => setF({ ...f, category: e.target.value }), disabled: !isNew, children: ["UTILITY", "MARKETING", "AUTHENTICATION"].map((c) => (_jsx("option", { value: c, children: label(c) }, c))) }) }), _jsx(Field, { label: "Message body", className: "md:col-span-2", hint: `${f.body.length}/1024 characters. Use {{name}}-style variables.`, error: f.body.length > 1024 ? "Too long" : null, children: _jsx(Textarea, { value: f.body, onChange: (e) => setF({ ...f, body: e.target.value }), rows: 5, required: true }) }), _jsx(Field, { label: "Variables in order (comma separated)", className: "md:col-span-2", hint: params.length ? params.map((p, i) => `{{${i + 1}}} = ${p}`).join(", ") : "e.g. customer_name, plate, amount", children: _jsx(Input, { value: f.params, onChange: (e) => setF({ ...f, params: e.target.value }), className: "font-mono" }) }), _jsx(Checkbox, { label: "Enabled", checked: f.enabled, onChange: (v) => setF({ ...f, enabled: v }) }), f.body && (_jsxs("div", { className: "rounded-lg bg-[var(--panel-2)] p-3 md:col-span-2", children: [_jsx("div", { className: "muted mb-1 text-xs font-medium uppercase", children: "Preview" }), _jsx(TemplateBody, { body: f.body })] })), _jsx(ErrorBox, { error: m.error, className: "md:col-span-2" }), _jsxs("div", { className: "flex justify-end gap-2 md:col-span-2", children: [_jsx(Button, { type: "button", variant: "ghost", onClick: close, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", loading: m.isPending, disabled: !valid, children: isNew ? "Create template" : "Save template" })] })] }) }));
}
