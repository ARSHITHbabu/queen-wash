import { jsx as _jsx, jsxs as _jsxs, Fragment as _Fragment } from "react/jsx-runtime";
/** Cameras & input sources: status for all staff, configuration for the owner, manual detections for everyone. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, Copy, KeyRound, Keyboard, Pencil, Play, Plus, Square } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import { Confidence, EventStatusBadge, Media, PlateInput, VehicleTypeSelect } from "../components/domain";
import { Badge, Button, Card, Checkbox, Empty, ErrorBox, Field, Input, Modal, Notice, PageHeader, Select, Spinner, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { dateTime, label } from "../lib/format";
const ROLES = [
    { id: "ENTRY", label: "Entry gate", effect: "Vehicle arrives (visit created)" },
    { id: "BAY1_ENTRY", label: "Bay 1 entry", effect: "Wash starts in Bay 1" },
    { id: "BAY1_TO_BAY2", label: "Bay 1 → Bay 2", effect: "Vehicle moves to Bay 2" },
    { id: "BAY2_EXIT", label: "Bay 2 exit", effect: "Wash complete" },
    { id: "PICKUP_EXIT", label: "Site exit", effect: "Vehicle leaves the site (does not mark delivered)" },
    { id: "DIAGNOSTIC", label: "Diagnostic", effect: "Recognition only — never changes visits" },
];
const KINDS = [
    { id: "VIRTUAL", label: "Virtual (uploads)", hint: "Images or videos uploaded on the AI recognition page are treated as coming from this point." },
    { id: "RTSP", label: "IP camera (RTSP)", hint: "Live stream from an IP camera or NVR channel; the server reads frames." },
    { id: "WEBCAM", label: "USB / local webcam", hint: "Capture device attached to the server." },
    { id: "FILE", label: "Recorded file", hint: "Footage on the server's disk, replayed as a stream (testing)." },
    { id: "EXTERNAL", label: "External device (API)", hint: "Edge box or ANPR camera posting events with an API key." },
];
const LIVE_KINDS = ["RTSP", "WEBCAM", "FILE"];
const roleLabel = (r) => ROLES.find((x) => x.id === r)?.label ?? label(r);
const kindLabel = (k) => KINDS.find((x) => x.id === k)?.label ?? k;
const STATUS_TONE = { ONLINE: "green", IDLE: "blue", OFFLINE: "red", ERROR: "red", DISABLED: "gray" };
function ago(iso) {
    if (!iso)
        return "never";
    const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    if (s < 60)
        return `${Math.round(s)} s ago`;
    if (s < 3600)
        return `${Math.round(s / 60)} min ago`;
    return dateTime(iso);
}
export default function Sources() {
    const { can } = useAuth();
    const owner = can("OWNER");
    const q = useQuery({ queryKey: ["sources"], queryFn: () => api.get("/sources"), refetchInterval: 30000 });
    const settings = useQuery({ queryKey: ["settings"], queryFn: () => api.get("/settings") });
    const aiOff = settings.data?.values["recognition.enabled"] === false;
    const [editing, setEditing] = useState(null);
    const [manualFor, setManualFor] = useState(null);
    const [newKey, setNewKey] = useState(null);
    return (_jsxs("div", { className: "mx-auto max-w-7xl", children: [_jsx(PageHeader, { title: "Cameras & sources", sub: "Each source is a detection point on the wash line. If a camera is down, record what it should have seen with \u201CRecord detection manually\u201D.", actions: owner && (_jsxs(Button, { variant: "primary", onClick: () => setEditing("new"), children: [_jsx(Plus, { className: "h-4 w-4" }), " Add source"] })) }), aiOff && (_jsx("div", { className: "mb-4", children: _jsxs(Notice, { children: ["AI recognition is ", _jsx("strong", { children: "switched off" }), ". Cameras will not read plates \u2014 use \u201CRecord detection manually\u201D or the manual buttons on the tablet."] }) })), q.isPending ? (_jsx(Spinner, {})) : q.error ? (_jsx(ErrorBox, { error: q.error })) : !q.data.length ? (_jsxs(Empty, { children: ["No sources configured yet.", owner && " Add one for each detection point (entry, bay 1, bay 2, exit)."] })) : (_jsx("div", { className: "grid gap-4 md:grid-cols-2 xl:grid-cols-3", children: q.data.map((s) => (_jsx(SourceCard, { s: s, owner: owner, onEdit: () => setEditing(s), onManual: () => setManualFor(s), onKey: (key) => setNewKey({ source: s.name, key }) }, s.id))) })), owner && _jsx(SourceModal, { value: editing, onClose: () => setEditing(null), onKey: (source, key) => setNewKey({ source, key }) }), _jsx(ManualModal, { source: manualFor, onClose: () => setManualFor(null) }), _jsx(ApiKeyModal, { value: newKey, onClose: () => setNewKey(null) })] }));
}
function SourceCard({ s, owner, onEdit, onManual, onKey }) {
    const qc = useQueryClient();
    const isLive = LIVE_KINDS.includes(s.kind);
    const running = !!s.stream?.running;
    const stream = useMutation({
        mutationFn: (action) => api.post(`/sources/${s.id}/${action}`),
        onSuccess: () => {
            qc.invalidateQueries({ queryKey: ["sources"] });
            qc.invalidateQueries({ queryKey: ["health"] });
        },
    });
    const rotate = useMutation({
        mutationFn: () => api.post(`/sources/${s.id}/api-key`),
        onSuccess: (r) => {
            qc.invalidateQueries({ queryKey: ["sources"] });
            onKey(r.api_key);
        },
    });
    const ev = s.latest_event;
    const status = s.enabled ? s.status : "DISABLED";
    return (_jsx(Card, { title: _jsxs("span", { className: "flex flex-wrap items-center gap-2", children: [s.name, _jsx("span", { className: "muted font-mono text-xs font-normal", children: s.code })] }), actions: _jsx(Badge, { tone: STATUS_TONE[status] ?? "gray", children: status }), className: clsx(!s.enabled && "opacity-75"), children: _jsxs("div", { className: "flex flex-col gap-3 text-sm", children: [_jsxs("div", { className: "flex flex-wrap gap-1", children: [_jsx(Badge, { tone: s.role === "DIAGNOSTIC" ? "gray" : "violet", title: ROLES.find((r) => r.id === s.role)?.effect, children: roleLabel(s.role) }), _jsx(Badge, { children: kindLabel(s.kind) }), s.kind === "EXTERNAL" && _jsx(Badge, { tone: s.has_api_key ? "green" : "amber", children: s.has_api_key ? "API key set" : "no API key" })] }), _jsx("p", { className: "muted text-xs", children: ROLES.find((r) => r.id === s.role)?.effect }), s.status_message && _jsx("p", { className: clsx("text-xs", ["OFFLINE", "ERROR"].includes(s.status) ? "text-red-600" : "muted"), children: s.status_message }), _jsxs("dl", { className: "grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs", children: [_jsx("dt", { className: "muted", children: "Last seen" }), _jsx("dd", { children: s.kind === "VIRTUAL" ? "takes uploads" : ago(s.last_seen_at) }), _jsx("dt", { className: "muted", children: "Last event" }), _jsx("dd", { children: ago(s.last_event_at) }), _jsx("dt", { className: "muted", children: "Events (24 h)" }), _jsx("dd", { children: s.event_count }), s.stream_url_masked && (_jsxs(_Fragment, { children: [_jsx("dt", { className: "muted", children: "Stream" }), _jsx("dd", { className: "font-mono break-all", children: s.stream_url_masked })] })), s.kind === "WEBCAM" && (_jsxs(_Fragment, { children: [_jsx("dt", { className: "muted", children: "Device" }), _jsxs("dd", { children: ["#", s.device_index ?? 0] })] })), isLive && (_jsxs(_Fragment, { children: [_jsx("dt", { className: "muted", children: "Reader" }), _jsx("dd", { children: s.stream ? (_jsxs(_Fragment, { children: [running ? _jsx("span", { className: "text-emerald-600", children: "running" }) : "stopped", " \u00B7 ", s.stream.frames, " frames \u00B7 ", s.stream.events, " events", s.stream.last_error && _jsx("div", { className: "text-red-600", children: s.stream.last_error })] })) : ("not started") })] })), _jsx("dt", { className: "muted", children: "Geometry" }), _jsxs("dd", { children: [s.roi?.length ? `region (${s.roi.length} points)` : "whole frame", s.trigger_line ? ` · trigger line (${s.trigger_line.direction ?? "any"})` : ""] }), (s.min_confidence != null || s.dedup_window_seconds != null || s.sample_fps != null) && (_jsxs(_Fragment, { children: [_jsx("dt", { className: "muted", children: "Overrides" }), _jsx("dd", { children: [
                                        s.min_confidence != null && `confidence ≥ ${s.min_confidence}`,
                                        s.dedup_window_seconds != null && `dedup ${s.dedup_window_seconds} s`,
                                        s.sample_fps != null && `${s.sample_fps} fps`,
                                    ]
                                        .filter(Boolean)
                                        .join(" · ") })] }))] }), ev && _jsx(LatestEvent, { ev: ev }), s.notes && _jsx("p", { className: "muted text-xs whitespace-pre-wrap", children: s.notes }), _jsx(ErrorBox, { error: stream.error || rotate.error }), _jsxs("div", { className: "flex flex-wrap gap-2 border-t border-[var(--border)] pt-3", children: [s.role !== "DIAGNOSTIC" && (_jsxs(Button, { size: "sm", onClick: onManual, disabled: !s.enabled, title: s.enabled ? undefined : "Source is disabled", children: [_jsx(Keyboard, { className: "h-4 w-4" }), " Record detection manually"] })), owner && isLive && (_jsxs(Button, { size: "sm", variant: running ? "danger" : "success", loading: stream.isPending, disabled: !s.enabled && !running, onClick: () => stream.mutate(running ? "stop" : "start"), children: [running ? _jsx(Square, { className: "h-4 w-4" }) : _jsx(Play, { className: "h-4 w-4" }), " ", running ? "Stop" : "Start"] })), owner && s.kind === "EXTERNAL" && (_jsxs(Button, { size: "sm", variant: "ghost", loading: rotate.isPending, onClick: () => {
                                if (!s.has_api_key || window.confirm(`Create a new API key for ${s.name}? The current key stops working immediately.`))
                                    rotate.mutate();
                            }, children: [_jsx(KeyRound, { className: "h-4 w-4" }), " ", s.has_api_key ? "Rotate API key" : "Create API key"] })), owner && (_jsxs(Button, { size: "sm", variant: "ghost", onClick: onEdit, children: [_jsx(Pencil, { className: "h-4 w-4" }), " Edit"] }))] })] }) }));
}
function LatestEvent({ ev }) {
    return (_jsxs("div", { className: "flex gap-3 rounded-lg bg-[var(--panel-2)] p-2", children: [_jsx(Media, { url: ev.plate_crop_url || ev.snapshot_url, alt: "Latest detection", className: "h-14 w-24 shrink-0" }), _jsxs("div", { className: "min-w-0 flex-1 text-xs", children: [_jsxs("div", { className: "flex flex-wrap items-center gap-2", children: [ev.plate_display || ev.plate_raw ? _jsx("span", { className: "plate text-sm", children: ev.plate_display || ev.plate_raw }) : _jsx("span", { className: "muted italic", children: "no plate" }), _jsx(EventStatusBadge, { status: ev.processing_status }), ev.method === "MANUAL" && _jsx(Badge, { tone: "gray", children: "manual" })] }), _jsxs("div", { className: "muted mt-0.5", children: [dateTime(ev.captured_at), " \u00B7 confidence ", _jsx(Confidence, { value: ev.ocr_confidence })] }), ev.visit_id && (_jsx(Link, { className: "text-blue-700 underline dark:text-blue-300", to: `/visits/${ev.visit_id}`, children: "Open visit" }))] })] }));
}
// ----------------------------------------------------------------------------- manual detection
function ManualModal({ source, onClose }) {
    const qc = useQueryClient();
    const [plate, setPlate] = useState("");
    const [type, setType] = useState("");
    const m = useMutation({
        mutationFn: () => api.post("/recognition/manual-event", { source_id: source.id, plate: plate.trim(), vehicle_type: type || null }),
        onSuccess: () => {
            for (const k of ["sources", "live", "board", "visits", "events", "review"])
                qc.invalidateQueries({ queryKey: [k] });
        },
    });
    const close = () => {
        setPlate("");
        setType("");
        m.reset();
        onClose();
    };
    const role = ROLES.find((r) => r.id === source?.role);
    return (_jsx(Modal, { open: !!source, onClose: close, title: `Record detection — ${source?.name ?? ""}`, children: m.data ? (_jsxs("div", { className: "flex flex-col gap-3", children: [_jsxs(Notice, { tone: m.data.processing_status === "APPLIED" ? "green" : "amber", children: [_jsxs("div", { className: "flex flex-wrap items-center gap-2", children: [_jsx("span", { className: "plate", children: m.data.plate_display || m.data.plate_raw }), _jsx(EventStatusBadge, { status: m.data.processing_status })] }), m.data.outcome && _jsx("div", { className: "mt-1", children: label(m.data.outcome) }), m.data.processing_status === "NEEDS_REVIEW" && _jsx("div", { className: "mt-1", children: "This detection was sent to the review queue." })] }), _jsxs("div", { className: "flex flex-wrap justify-end gap-2", children: [m.data.visit_id && (_jsx(Link, { to: `/visits/${m.data.visit_id}`, className: "inline-flex h-10 items-center rounded-lg border border-[var(--border)] px-4 text-sm font-medium hover:bg-[var(--panel-2)]", children: "Open visit" })), _jsx(Button, { onClick: () => {
                                setPlate("");
                                setType("");
                                m.reset();
                            }, children: "Record another" }), _jsx(Button, { variant: "primary", onClick: close, children: "Done" })] })] })) : (_jsxs("form", { className: "flex flex-col gap-3", onSubmit: (e) => {
                e.preventDefault();
                if (plate.trim().length >= 2)
                    m.mutate();
            }, children: [_jsxs("p", { className: "muted text-sm", children: ["Use this when the camera is down or AI recognition is off. It is processed exactly like a camera read at ", _jsx("strong", { children: role?.label ?? source?.role }), " (", role?.effect.toLowerCase(), ") and recorded as a manual entry."] }), _jsx(Field, { label: "Number plate", children: _jsx(PlateInput, { value: plate, onChange: setPlate, autoFocus: true, required: true }) }), _jsx(Field, { label: "Vehicle type (optional)", children: _jsx(VehicleTypeSelect, { value: type, onChange: setType, allowEmpty: true }) }), _jsx(ErrorBox, { error: m.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", variant: "ghost", onClick: close, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", size: "lg", loading: m.isPending, disabled: plate.trim().length < 2, children: "Record detection" })] })] })) }));
}
// ----------------------------------------------------------------------------- API key (shown once)
function ApiKeyModal({ value, onClose }) {
    const [copied, setCopied] = useState(false);
    const [manual, setManual] = useState(false);
    useEffect(() => {
        setCopied(false);
        setManual(false);
    }, [value]);
    const copy = async () => {
        if (!value)
            return;
        try {
            await navigator.clipboard.writeText(value.key);
            setCopied(true);
        }
        catch {
            setManual(true); // clipboard blocked (e.g. plain HTTP on the LAN): user copies by hand
        }
    };
    return (_jsx(Modal, { open: !!value, onClose: onClose, title: `API key for ${value?.source ?? ""}`, children: _jsxs("div", { className: "flex flex-col gap-3", children: [_jsxs(Notice, { children: [_jsx("strong", { children: "Copy this key now \u2014 it will not be shown again." }), " Only a hash is stored. If it is lost, rotate the key and update the device."] }), _jsxs("div", { className: "flex gap-2", children: [_jsx(Input, { readOnly: true, value: value?.key ?? "", className: "flex-1 font-mono text-xs", onFocus: (e) => e.currentTarget.select(), "aria-label": "API key" }), _jsxs(Button, { onClick: copy, variant: copied ? "success" : "primary", children: [copied ? _jsx(Check, { className: "h-4 w-4" }) : _jsx(Copy, { className: "h-4 w-4" }), " ", copied ? "Copied" : "Copy"] })] }), manual && _jsx("p", { className: "text-xs text-amber-700 dark:text-amber-300", children: "Copying is blocked by the browser here \u2014 select the key above and copy it manually." }), _jsxs("div", { className: "muted text-xs", children: ["The device sends events to ", _jsx("code", { className: "font-mono", children: "POST /api/v1/ingest/events" }), " (and optionally ", _jsx("code", { className: "font-mono", children: "/api/v1/ingest/heartbeat" }), ",", " ", _jsx("code", { className: "font-mono", children: "/api/v1/ingest/media" }), ") with the header ", _jsx("code", { className: "font-mono", children: "X-API-Key" }), "."] }), _jsx("div", { className: "flex justify-end", children: _jsx(Button, { variant: "primary", onClick: onClose, children: "I have saved the key" }) })] }) }));
}
const r3 = (v) => Math.round(Math.min(1, Math.max(0, v)) * 1000) / 1000;
function toForm(s) {
    const tl = s?.trigger_line;
    return {
        code: s?.code ?? "",
        name: s?.name ?? "",
        role: s?.role ?? "ENTRY",
        kind: s?.kind ?? "VIRTUAL",
        enabled: s?.enabled ?? true,
        stream_url: "",
        device_index: s?.device_index != null ? String(s.device_index) : "",
        dedup_window_seconds: s?.dedup_window_seconds != null ? String(s.dedup_window_seconds) : "",
        min_confidence: s?.min_confidence != null ? String(s.min_confidence) : "",
        sample_fps: s?.sample_fps != null ? String(s.sample_fps) : "",
        notes: s?.notes ?? "",
        roi: s?.roi ?? [],
        line: tl?.start && tl?.end ? { start: tl.start, end: tl.end, direction: tl.direction ?? "any" } : null,
    };
}
/** Optional number field: "" -> null; returns an error string when out of range. */
function optNum(v, lo, hi, int = false) {
    if (v.trim() === "")
        return { value: null };
    const n = Number(v);
    if (!Number.isFinite(n) || (int && !Number.isInteger(n)))
        return { value: null, error: int ? "Whole number" : "Number" };
    if (n < lo || n > hi)
        return { value: null, error: `${lo}–${hi}` };
    return { value: n };
}
function SourceModal({ value, onClose, onKey }) {
    const qc = useQueryClient();
    const isNew = value === "new";
    const src = value && value !== "new" ? value : null;
    const [f, setF] = useState(() => toForm(null));
    useEffect(() => {
        if (value)
            setF(toForm(src));
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [value]);
    const set = (k, v) => setF((p) => ({ ...p, [k]: v }));
    const dedup = optNum(f.dedup_window_seconds, 0, 86400, true);
    const minConf = optNum(f.min_confidence, 0, 1);
    const fps = optNum(f.sample_fps, 0.5, 30);
    const dev = optNum(f.device_index, 0, 16, true);
    const codeErr = isNew && f.code && !/^[A-Za-z0-9_-]{1,30}$/.test(f.code) ? "Letters, digits, - and _ only (max 30)" : null;
    const roiErr = f.roi.length > 0 && f.roi.length < 3 ? "A region needs at least 3 points" : null;
    const needsUrl = (f.kind === "RTSP" || f.kind === "FILE") && isNew && !f.stream_url.trim();
    const invalid = !f.name.trim() || (isNew && !f.code) || !!codeErr || !!roiErr || !!dedup.error || !!minConf.error || !!fps.error || !!dev.error || needsUrl;
    const m = useMutation({
        mutationFn: () => {
            const body = {
                name: f.name.trim(),
                role: f.role,
                kind: f.kind,
                enabled: f.enabled,
                device_index: f.kind === "WEBCAM" ? (dev.value ?? 0) : null,
                dedup_window_seconds: dedup.value,
                min_confidence: minConf.value,
                sample_fps: fps.value,
                notes: f.notes.trim() || null,
                roi: f.roi.length ? f.roi : null,
                trigger_line: f.line,
            };
            if (f.stream_url.trim())
                body.stream_url = f.stream_url.trim();
            return isNew ? api.post("/sources", { ...body, code: f.code.trim() }) : api.patch(`/sources/${src.id}`, body);
        },
        onSuccess: (r) => {
            qc.invalidateQueries({ queryKey: ["sources"] });
            qc.invalidateQueries({ queryKey: ["health"] });
            onClose();
            if (r.api_key)
                onKey(r.name, r.api_key);
        },
    });
    const close = () => {
        m.reset();
        onClose();
    };
    const kind = KINDS.find((k) => k.id === f.kind);
    return (_jsx(Modal, { open: !!value, onClose: close, title: isNew ? "Add source" : `Edit ${src?.name ?? ""}`, wide: true, children: _jsxs("form", { className: "grid gap-4 md:grid-cols-2", onSubmit: (e) => {
                e.preventDefault();
                if (!invalid)
                    m.mutate();
            }, children: [_jsx(Field, { label: "Code", hint: "Short unique id, e.g. CAM-ENTRY. Cannot be changed later.", error: codeErr, children: _jsx(Input, { value: f.code, onChange: (e) => set("code", e.target.value), disabled: !isNew, maxLength: 30, className: "font-mono", required: isNew }) }), _jsx(Field, { label: "Name", children: _jsx(Input, { value: f.name, onChange: (e) => set("name", e.target.value), maxLength: 120, required: true }) }), _jsx(Field, { label: "Detection point (role)", hint: ROLES.find((r) => r.id === f.role)?.effect, children: _jsx(Select, { value: f.role, onChange: (e) => set("role", e.target.value), children: ROLES.map((r) => (_jsx("option", { value: r.id, children: r.label }, r.id))) }) }), _jsx(Field, { label: "Kind", hint: kind?.hint, children: _jsx(Select, { value: f.kind, onChange: (e) => set("kind", e.target.value), children: KINDS.map((k) => (_jsx("option", { value: k.id, children: k.label }, k.id))) }) }), (f.kind === "RTSP" || f.kind === "FILE") && (_jsx(Field, { label: f.kind === "RTSP" ? "Stream URL" : "File path on server", className: "md:col-span-2", hint: src?.stream_url_masked ? `Current: ${src.stream_url_masked} — leave empty to keep it. Stored encrypted.` : "Stored encrypted; passwords are never shown again.", error: needsUrl && f.name ? "Required" : null, children: _jsx(Input, { value: f.stream_url, onChange: (e) => set("stream_url", e.target.value), maxLength: 500, className: "font-mono text-xs", autoComplete: "off", placeholder: f.kind === "RTSP" ? "rtsp://user:pass@192.168.1.10:554/stream1" : "D:\\footage\\entry.mp4" }) })), f.kind === "WEBCAM" && (_jsx(Field, { label: "Device index", hint: "0 is the first camera attached to the server.", error: dev.error, children: _jsx(Input, { type: "number", min: 0, max: 16, step: 1, value: f.device_index, onChange: (e) => set("device_index", e.target.value), placeholder: "0" }) })), f.kind === "EXTERNAL" && isNew && _jsx(Notice, { tone: "blue", children: "An API key is generated when you save and shown once." }), _jsxs("div", { className: "grid gap-3 sm:grid-cols-3 md:col-span-2", children: [_jsx(Field, { label: "Min. confidence", hint: "Blank = global setting", error: minConf.error, children: _jsx(Input, { type: "number", min: 0, max: 1, step: 0.01, value: f.min_confidence, onChange: (e) => set("min_confidence", e.target.value) }) }), _jsx(Field, { label: "Ignore repeats for (s)", hint: "Blank = global setting", error: dedup.error, children: _jsx(Input, { type: "number", min: 0, max: 86400, step: 1, value: f.dedup_window_seconds, onChange: (e) => set("dedup_window_seconds", e.target.value) }) }), _jsx(Field, { label: "Sampling (frames/s)", hint: "Blank = global setting", error: fps.error, children: _jsx(Input, { type: "number", min: 0.5, max: 30, step: 0.5, value: f.sample_fps, onChange: (e) => set("sample_fps", e.target.value) }) })] }), _jsxs("div", { className: "md:col-span-2", children: [_jsx(GeometryEditor, { roi: f.roi, line: f.line, onRoi: (v) => set("roi", v), onLine: (v) => set("line", v), background: src?.latest_event?.snapshot_url ?? null }), roiErr && _jsx("p", { className: "mt-1 text-xs text-red-600", children: roiErr })] }), _jsx(Field, { label: "Notes", className: "md:col-span-2", children: _jsx(Textarea, { value: f.notes, onChange: (e) => set("notes", e.target.value), maxLength: 2000, rows: 2 }) }), _jsx(Checkbox, { label: "Enabled", checked: f.enabled, onChange: (v) => set("enabled", v) }), !f.enabled && src?.enabled && _jsx("p", { className: "muted self-center text-xs", children: "Disabling stops any running stream and ignores its events." }), _jsx(ErrorBox, { error: m.error, className: "md:col-span-2" }), _jsxs("div", { className: "flex justify-end gap-2 md:col-span-2", children: [_jsx(Button, { type: "button", variant: "ghost", onClick: close, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", loading: m.isPending, disabled: invalid, children: isNew ? "Add source" : "Save changes" })] })] }) }));
}
/**
 * Click-to-draw editor for the detection region (polygon) and trigger line, in normalised
 * 0..1 coordinates as the backend expects. Uses the latest snapshot as a backdrop when available.
 */
function GeometryEditor({ roi, line, onRoi, onLine, background }) {
    const [mode, setMode] = useState("none");
    const [pending, setPending] = useState(null);
    const [roiText, setRoiText] = useState(JSON.stringify(roi));
    const [roiTextErr, setRoiTextErr] = useState(null);
    useEffect(() => setRoiText(JSON.stringify(roi)), [roi]);
    const click = (e) => {
        if (mode === "none")
            return;
        const r = e.currentTarget.getBoundingClientRect();
        const p = [r3((e.clientX - r.left) / r.width), r3((e.clientY - r.top) / r.height)];
        if (mode === "roi")
            onRoi([...roi, p]);
        else if (!pending)
            setPending(p);
        else {
            onLine({ start: pending, end: p, direction: line?.direction ?? "any" });
            setPending(null);
            setMode("none");
        }
    };
    const applyRoiText = (t) => {
        setRoiText(t);
        try {
            const v = JSON.parse(t || "[]");
            if (!Array.isArray(v) || !v.every((p) => Array.isArray(p) && p.length === 2 && p.every((n) => typeof n === "number" && n >= 0 && n <= 1)))
                throw new Error("Use [[x, y], …] with values between 0 and 1");
            setRoiTextErr(null);
            onRoi(v);
        }
        catch (err) {
            setRoiTextErr(err instanceof SyntaxError ? "Not valid JSON" : err.message);
        }
    };
    const setLinePt = (which, i, v) => {
        if (!line)
            return;
        const n = Number(v);
        if (!Number.isFinite(n))
            return;
        const p = [...line[which]];
        p[i] = r3(n);
        onLine({ ...line, [which]: p });
    };
    return (_jsxs("fieldset", { className: "rounded-lg border border-[var(--border)] p-3", children: [_jsx("legend", { className: "px-1 text-sm font-medium", children: "Detection region & trigger line (optional)" }), _jsx("p", { className: "muted mb-2 text-xs", children: "Only vehicles inside the region are read; with a trigger line, an event fires when a vehicle crosses it. Coordinates are fractions of the frame (0 = left/top, 1 = right/bottom)." }), _jsxs("div", { className: "mb-2 flex flex-wrap gap-2", children: [_jsx(Button, { type: "button", size: "sm", variant: mode === "roi" ? "primary" : "secondary", onClick: () => setMode(mode === "roi" ? "none" : "roi"), children: mode === "roi" ? "Finish region" : "Draw region" }), _jsx(Button, { type: "button", size: "sm", variant: "ghost", disabled: !roi.length, onClick: () => onRoi(roi.slice(0, -1)), children: "Undo point" }), _jsx(Button, { type: "button", size: "sm", variant: "ghost", disabled: !roi.length, onClick: () => onRoi([]), children: "Clear region" }), _jsx(Button, { type: "button", size: "sm", variant: mode === "line" ? "primary" : "secondary", onClick: () => {
                            setPending(null);
                            setMode(mode === "line" ? "none" : "line");
                        }, children: mode === "line" ? (pending ? "Click the end point" : "Click the start point") : "Draw trigger line" }), _jsx(Button, { type: "button", size: "sm", variant: "ghost", disabled: !line, onClick: () => onLine(null), children: "Clear line" })] }), _jsxs("div", { className: "relative aspect-video w-full max-w-xl overflow-hidden rounded-md border border-[var(--border)] bg-[var(--panel-2)]", children: [background && _jsx("img", { src: background, alt: "", className: "absolute inset-0 h-full w-full object-cover opacity-70", onError: (e) => (e.currentTarget.style.display = "none") }), _jsxs("svg", { viewBox: "0 0 1 1", preserveAspectRatio: "none", className: clsx("absolute inset-0 h-full w-full", mode !== "none" && "cursor-crosshair"), onClick: click, role: "img", "aria-label": "Frame geometry preview", children: [roi.length >= 2 && _jsx("polygon", { points: roi.map((p) => p.join(",")).join(" "), fill: "rgba(37,125,224,0.2)", stroke: "#257de0", strokeWidth: 0.004, vectorEffect: "non-scaling-stroke" }), line && _jsx("line", { x1: line.start[0], y1: line.start[1], x2: line.end[0], y2: line.end[1], stroke: "#f47230", strokeWidth: 3, vectorEffect: "non-scaling-stroke" }), pending && _jsx("circle", { cx: pending[0], cy: pending[1], r: 0.01, fill: "#f47230" }), roi.map((p, i) => (_jsx("circle", { cx: p[0], cy: p[1], r: 0.008, fill: "#257de0" }, i)))] }), !background && !roi.length && !line && _jsx("span", { className: "muted pointer-events-none absolute inset-0 flex items-center justify-center text-xs", children: "Whole frame" })] }), _jsxs("div", { className: "mt-3 grid gap-3 md:grid-cols-2", children: [_jsx(Field, { label: "Region points (JSON)", error: roiTextErr, children: _jsx(Textarea, { className: "font-mono text-xs", rows: 2, value: roiText, onChange: (e) => applyRoiText(e.target.value), spellCheck: false }) }), line ? (_jsxs("div", { className: "flex flex-col gap-2 text-sm", children: [_jsx("span", { className: "font-medium", children: "Trigger line" }), ["start", "end"].map((w) => (_jsxs("div", { className: "flex items-center gap-2", children: [_jsx("span", { className: "muted w-10 text-xs", children: w }), [0, 1].map((i) => (_jsx(Input, { type: "number", min: 0, max: 1, step: 0.01, "aria-label": `${w} ${i ? "y" : "x"}`, value: line[w][i], onChange: (e) => setLinePt(w, i, e.target.value), className: "h-8 w-24" }, i)))] }, w))), _jsxs(Select, { value: line.direction, onChange: (e) => onLine({ ...line, direction: e.target.value }), className: "h-8", "aria-label": "Crossing direction", children: [_jsx("option", { value: "any", children: "Either direction" }), _jsx("option", { value: "in", children: "Inward only" }), _jsx("option", { value: "out", children: "Outward only" })] })] })) : (_jsx("p", { className: "muted self-center text-xs", children: "No trigger line: events are emitted when a vehicle has been read in the region." }))] })] }));
}
