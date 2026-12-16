import { jsx as _jsx, jsxs as _jsxs, Fragment as _Fragment } from "react/jsx-runtime";
/**
 * AI Recognition & Testing.
 * - Recognition only: run the real models on an upload and inspect every detection; visits never change.
 * - Operational: the upload behaves as if captured by the chosen detection point (camera role).
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Ban, Cpu, FileVideo, ShieldAlert, Upload } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api, uploadWithProgress } from "../api/client";
import { CharConfidences, Confidence, EventStatusBadge, Media } from "../components/domain";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Notice, PageHeader, Select, Spinner, Table, Tabs } from "../components/ui";
import { conf, dateTime, label } from "../lib/format";
const JOB_TONE = { QUEUED: "gray", RUNNING: "blue", COMPLETED: "green", FAILED: "red", CANCELLED: "gray" };
export default function Recognition() {
    const jobs = useQuery({ queryKey: ["jobs"], queryFn: () => api.get("/recognition/jobs", { limit: 50 }), refetchInterval: (q) => (q.state.data?.some((j) => j.status === "RUNNING" || j.status === "QUEUED") ? 3000 : false) });
    return (_jsxs("div", { className: "flex flex-col gap-4", children: [_jsx(PageHeader, { title: "AI recognition & testing", sub: "Run the real detection and OCR models on images or videos. Results show exactly what the models reported." }), _jsxs("div", { className: "grid gap-4 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]", children: [_jsx(UploadCard, {}), _jsx(ModelsCard, {})] }), _jsxs(Card, { title: "Processing jobs", padded: false, children: [_jsx(ErrorBox, { error: jobs.error, className: "m-3" }), jobs.isLoading ? (_jsx(Spinner, {})) : (_jsx(Table, { head: ["#", "File", "Mode", "Status", "Result", "Created"], empty: !jobs.data?.length, children: jobs.data?.map((j) => (_jsxs("tr", { children: [_jsx("td", { children: _jsx(Link, { className: "underline", to: `/recognition/jobs/${j.id}`, children: j.id }) }), _jsx("td", { children: j.kind === "VIDEO_RECOGNITION" ? "Video" : "Image" }), _jsx("td", { children: j.mode === "OPERATIONAL" ? _jsx(Badge, { tone: "violet", children: "Operational" }) : _jsx(Badge, { children: "Recognition only" }) }), _jsx("td", { children: _jsx(Badge, { tone: JOB_TONE[j.status], children: j.status === "RUNNING" ? `Running ${Math.round(j.progress * 100)}%` : j.status }) }), _jsx("td", { className: "text-xs", children: summaryLine(j) }), _jsx("td", { className: "whitespace-nowrap", children: dateTime(j.created_at) })] }, j.id))) }))] })] }));
}
function summaryLine(j) {
    const s = j.summary;
    if (j.error)
        return _jsx("span", { className: "text-red-600", children: j.error });
    if (!s)
        return "—";
    if (s.type === "image")
        return `${s.vehicles} vehicle(s), ${s.plates} plate(s), ${s.plates_accepted} accepted`;
    if (s.type === "video")
        return `${s.frames_processed} frames, ${s.tracks.length} track(s), ${s.events.length} event(s)`;
    return "—";
}
/** Convert a datetime-local value (interpreted as IST) to ISO with +05:30. */
const istToIso = (v) => (v ? `${v}:00+05:30` : "");
function UploadCard() {
    const qc = useQueryClient();
    const nav = useNavigate();
    const sources = useQuery({ queryKey: ["sources"], queryFn: () => api.get("/sources") });
    const [file, setFile] = useState(null);
    const [mode, setMode] = useState("RECOGNITION_ONLY");
    const [sourceId, setSourceId] = useState("");
    const [recordedAt, setRecordedAt] = useState("");
    const [fps, setFps] = useState("");
    const [progress, setProgress] = useState(null);
    const isVideo = !!file && file.type.startsWith("video/");
    const opSources = (sources.data ?? []).filter((s) => s.role !== "DIAGNOSTIC" && s.enabled);
    const up = useMutation({
        mutationFn: () => {
            const f = new FormData();
            f.append("file", file);
            f.append("mode", mode);
            if (sourceId)
                f.append("source_id", sourceId);
            if (recordedAt)
                f.append("recorded_at", istToIso(recordedAt));
            if (fps)
                f.append("sample_fps", fps);
            return uploadWithProgress("/recognition/jobs", f, setProgress);
        },
        onSuccess: (j) => {
            qc.invalidateQueries({ queryKey: ["jobs"] });
            nav(`/recognition/jobs/${j.id}`);
        },
        onSettled: () => setProgress(null),
    });
    const submit = (e) => {
        e.preventDefault();
        up.mutate();
    };
    return (_jsx(Card, { title: "Upload image or video", children: _jsxs("form", { onSubmit: submit, className: "flex flex-col gap-4", children: [_jsxs("label", { className: "flex min-h-28 cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed border-[var(--border)] p-4 text-center text-sm hover:bg-[var(--panel-2)]", onDragOver: (e) => e.preventDefault(), onDrop: (e) => {
                        e.preventDefault();
                        if (e.dataTransfer.files[0])
                            setFile(e.dataTransfer.files[0]);
                    }, children: [isVideo ? _jsx(FileVideo, { className: "h-6 w-6" }) : _jsx(Upload, { className: "h-6 w-6" }), file ? (_jsxs("span", { children: [_jsx("b", { children: file.name }), " \u00B7 ", (file.size / 1048576).toFixed(1), " MB"] })) : (_jsx("span", { className: "muted", children: "Drop a JPEG/PNG/WebP image or MP4/WebM/MOV/AVI/MKV video here, or click to choose" })), _jsx("input", { type: "file", className: "hidden", accept: "image/jpeg,image/png,image/webp,video/*", onChange: (e) => setFile(e.target.files?.[0] ?? null) })] }), _jsx(Tabs, { value: mode, onChange: setMode, tabs: [
                        { id: "RECOGNITION_ONLY", label: "Recognition only" },
                        { id: "OPERATIONAL", label: "Operational (affects visits)" },
                    ] }), mode === "OPERATIONAL" ? (_jsx(Notice, { tone: "blue", children: "The upload is processed as if seen by the selected detection point. Entry creates visits; bay points move vehicles through the wash \u2014 exactly like a live camera." })) : (_jsx("p", { className: "muted text-sm", children: "Shows detections, plate readings and confidence. No visits or customers are changed." })), _jsxs("div", { className: "grid gap-3 sm:grid-cols-3", children: [_jsx(Field, { label: mode === "OPERATIONAL" ? "Detection point (required)" : "Source (optional)", children: _jsxs(Select, { value: sourceId, onChange: (e) => setSourceId(e.target.value), required: mode === "OPERATIONAL", children: [_jsx("option", { value: "", children: mode === "OPERATIONAL" ? "Choose…" : "None" }), (mode === "OPERATIONAL" ? opSources : sources.data ?? []).map((s) => (_jsxs("option", { value: s.id, children: [s.code, " \u2013 ", s.name, " (", label(s.role), ")"] }, s.id)))] }) }), _jsx(Field, { label: "Captured at (IST)", hint: "Defaults to upload time", children: _jsx(Input, { type: "datetime-local", value: recordedAt, onChange: (e) => setRecordedAt(e.target.value) }) }), _jsx(Field, { label: "Video frames / second", hint: "Default from settings", children: _jsx(Input, { type: "number", min: 0.5, max: 30, step: 0.5, value: fps, onChange: (e) => setFps(e.target.value), disabled: !isVideo }) })] }), progress != null && (_jsx("div", { className: "h-2 overflow-hidden rounded bg-[var(--panel-2)]", "aria-label": "Upload progress", children: _jsx("div", { className: "h-full bg-brand transition-all", style: { width: `${progress}%` } }) })), _jsx(ErrorBox, { error: up.error }), _jsx("div", { className: "flex justify-end", children: _jsx(Button, { type: "submit", variant: "primary", size: "lg", disabled: !file, loading: up.isPending, children: "Upload & process" }) })] }) }));
}
function ModelsCard() {
    const q = useQuery({ queryKey: ["models"], queryFn: () => api.get("/recognition/models") });
    return (_jsxs(Card, { title: _jsxs("span", { className: "flex items-center gap-2", children: [_jsx(Cpu, { className: "h-4 w-4" }), " Models"] }), actions: q.data && (q.data.recognition_enabled ? _jsx(Badge, { tone: "green", children: "AI enabled" }) : _jsx(Badge, { tone: "red", children: "AI switched off" })), children: [_jsx(ErrorBox, { error: q.error }), q.isLoading && _jsx(Spinner, {}), _jsx("div", { className: "flex flex-col gap-3", children: q.data?.components.map((c) => (_jsxs("div", { className: "rounded-lg border border-[var(--border)] p-3 text-sm", children: [_jsxs("div", { className: "flex flex-wrap items-center justify-between gap-2", children: [_jsx("span", { className: "font-medium", children: label(c.role) }), c.loaded ? _jsx(Badge, { tone: "green", children: "loaded" }) : _jsx(Badge, { tone: c.error ? "red" : "gray", children: c.error ? "failed" : "not loaded yet" })] }), _jsx("div", { className: "muted mt-1 break-all text-xs", children: c.name }), _jsxs("div", { className: "mt-1 text-xs", children: ["Licence: ", c.licence] }), _jsxs("div", { className: `mt-1 flex items-center gap-1 text-xs ${c.commercial.startsWith("NOT") ? "font-semibold text-red-600" : "text-emerald-700 dark:text-emerald-400"}`, children: [c.commercial.startsWith("NOT") && _jsx(ShieldAlert, { className: "h-3 w-3" }), " ", c.commercial] }), c.error && _jsx("div", { className: "mt-1 text-xs text-red-600", children: c.error })] }, c.role))) })] }));
}
export function JobPage() {
    const { id } = useParams();
    const qc = useQueryClient();
    const q = useQuery({
        queryKey: ["job", Number(id)],
        queryFn: () => api.get(`/recognition/jobs/${id}`),
        refetchInterval: (query) => (query.state.data && ["QUEUED", "RUNNING"].includes(query.state.data.status) ? 2000 : false),
    });
    const cancel = useMutation({ mutationFn: () => api.post(`/recognition/jobs/${id}/cancel`), onSuccess: () => qc.invalidateQueries({ queryKey: ["job", Number(id)] }) });
    if (q.isLoading)
        return _jsx(Spinner, {});
    if (q.error)
        return _jsx(ErrorBox, { error: q.error });
    const j = q.data;
    const s = j.summary;
    const running = j.status === "QUEUED" || j.status === "RUNNING";
    return (_jsxs("div", { className: "flex flex-col gap-4", children: [_jsxs(Link, { to: "/recognition", className: "muted inline-flex items-center gap-1 text-sm hover:underline", children: [_jsx(ArrowLeft, { className: "h-4 w-4" }), " AI recognition"] }), _jsx(PageHeader, { title: `Job #${j.id} – ${j.kind === "VIDEO_RECOGNITION" ? "video" : "image"}`, sub: `${j.mode === "OPERATIONAL" ? "Operational" : "Recognition only"} · created ${dateTime(j.created_at)}`, actions: _jsxs(_Fragment, { children: [_jsx(Badge, { tone: JOB_TONE[j.status], children: j.status }), running && (_jsxs(Button, { variant: "danger", onClick: () => cancel.mutate(), loading: cancel.isPending, children: [_jsx(Ban, { className: "h-4 w-4" }), " Cancel"] }))] }) }), running && (_jsxs(Card, { children: [_jsx("div", { className: "text-sm", children: j.status === "QUEUED" ? "Waiting for a worker…" : `Processing… ${j.frames_processed}${j.frames_total ? ` / ${j.frames_total}` : ""} frame(s)` }), _jsx("div", { className: "mt-2 h-2 overflow-hidden rounded bg-[var(--panel-2)]", children: _jsx("div", { className: "h-full bg-brand transition-all", style: { width: `${Math.round(j.progress * 100)}%` } }) })] })), j.error && _jsx(ErrorBox, { error: new Error(j.error) }), _jsxs("div", { className: "grid gap-4 lg:grid-cols-2", children: [_jsx(Card, { title: "Original", children: _jsx(Media, { url: j.media_url, alt: "original upload", video: j.kind === "VIDEO_RECOGNITION", className: "max-h-[28rem] w-full bg-black/5" }) }), _jsx(Card, { title: "Annotated by the models", children: j.annotated_url ? (_jsx(Media, { url: j.annotated_url, alt: "annotated result", video: j.kind === "VIDEO_RECOGNITION", className: "max-h-[28rem] w-full bg-black/5" })) : (_jsx(Empty, { children: running ? "Available when processing finishes." : "Not available." })) })] }), s?.type === "image" && _jsx(ImageResults, { s: s }), s?.type === "video" && _jsx(VideoResults, { s: s }), !!j.events?.length && (_jsx(Card, { title: "Recognition events produced", padded: false, children: _jsx(Table, { head: ["Track", "Plate read", "Confidence", "Support", "Result", "Visit"], children: j.events.map((e) => (_jsxs("tr", { children: [_jsx("td", { children: e.track_id ?? "—" }), _jsx("td", { children: e.plate_raw ? _jsx(CharConfidences, { text: e.plate_raw, probs: e.char_confidences }) : _jsx("span", { className: "muted", children: "no plate" }) }), _jsx("td", { children: _jsx(Confidence, { value: e.ocr_confidence }) }), _jsx("td", { children: e.support ?? "—" }), _jsxs("td", { className: "max-w-sm", children: [_jsx(EventStatusBadge, { status: e.processing_status }), _jsx("div", { className: "muted text-xs", children: e.outcome })] }), _jsx("td", { children: e.visit_id ? _jsx(Link, { className: "underline", to: `/visits/${e.visit_id}`, children: "open" }) : "—" })] }, e.id))) }) }))] }));
}
function Timings({ t }) {
    return (_jsx("div", { className: "flex flex-wrap gap-2 text-xs", children: Object.entries(t).map(([k, v]) => (_jsxs(Badge, { children: [label(k), ": ", Math.round(v), " ms"] }, k))) }));
}
function ImageResults({ s }) {
    const dets = s.detections ?? [];
    return (_jsx(Card, { title: `Detections (${s.vehicles} vehicle(s), ${s.plates} plate(s), ${s.plates_read} read, ${s.plates_accepted} auto-accepted)`, actions: s.timings_ms && _jsx(Timings, { t: s.timings_ms }), padded: false, children: dets.length === 0 ? (_jsx(Empty, { children: "No vehicles or plates detected in this image." })) : (_jsx(Table, { head: ["#", "Vehicle", "Plate box", "Reading", "Engines", "Validation", "Decision", "Crop"], children: dets.map((d, i) => (_jsxs("tr", { className: "align-top", children: [_jsx("td", { children: i + 1 }), _jsx("td", { className: "whitespace-nowrap", children: d.vehicle ? (_jsxs(_Fragment, { children: [label(d.vehicle.type), " ", _jsxs("span", { className: "muted text-xs", children: ["(", d.vehicle.class, ")"] }), _jsxs("div", { className: "text-xs", children: ["det ", conf(d.vehicle.confidence)] })] })) : (_jsx("span", { className: "muted", children: "\u2014" })) }), _jsx("td", { className: "text-xs whitespace-nowrap", children: d.plate ? (_jsxs(_Fragment, { children: [d.plate.method === "full_frame" ? "whole image (no detector box)" : "detector", _jsxs("div", { children: ["conf ", d.plate.confidence == null ? "n/a" : conf(d.plate.confidence)] })] })) : (_jsx("span", { className: "muted", children: "no plate" })) }), _jsx("td", { children: d.ocr ? (_jsxs(_Fragment, { children: [_jsx(CharConfidences, { text: d.ocr.raw, probs: d.ocr.char_confidences }), _jsxs("div", { className: "text-xs", children: [_jsx(Confidence, { value: d.ocr.confidence }), " \u00B7 ", d.ocr.engine, d.ocr.lines > 1 ? ` · ${d.ocr.lines} lines` : "", d.ocr.low_light_enhanced ? " · low-light enhanced" : ""] })] })) : (_jsx("span", { className: "muted", children: "not read" })) }), _jsx("td", { className: "text-xs", children: d.ocr?.readings.map((r, k) => (_jsxs("div", { className: "whitespace-nowrap", children: [r.engine, ": ", _jsx("span", { className: "plate", children: r.raw || "∅" }), " (", conf(r.confidence), ")"] }, k))) }), _jsx("td", { className: "text-xs", children: d.plate_analysis ? (_jsxs(_Fragment, { children: [d.plate_analysis.canonical ? _jsx("span", { className: "plate", children: d.plate_analysis.display }) : _jsx("span", { className: "muted", children: "no valid plate" }), _jsxs("div", { children: [label(d.plate_analysis.format), d.plate_analysis.is_ambiguous ? " · ambiguous" : ""] }), !!d.plate_analysis.issues.length && _jsx("div", { className: "text-amber-700 dark:text-amber-400", children: d.plate_analysis.issues.join("; ") })] })) : ("—") }), _jsxs("td", { className: "text-xs", children: [d.accepted ? _jsx(Badge, { tone: "green", children: "auto-accept" }) : _jsx(Badge, { tone: "amber", children: "needs staff" }), d.support != null && _jsxs("div", { children: ["support ", d.support] }), d.not_accepted_reason && _jsx("div", { className: "muted", children: d.not_accepted_reason }), d.event && (d.event.emitted ? _jsxs("div", { children: ["event: ", d.event.status] }) : _jsxs("div", { className: "muted", children: ["no event: ", d.event.reason] }))] }), _jsx("td", { children: d.plate_crop_media_id ? _jsx(Media, { url: `/api/v1/media/${d.plate_crop_media_id}`, alt: "plate crop", className: "h-10 w-28" }) : null })] }, i))) })) }));
}
function VideoResults({ s }) {
    const tracks = s.tracks ?? [];
    const skipped = s.tracks_skipped ?? [];
    return (_jsxs(_Fragment, { children: [_jsxs("div", { className: "grid grid-cols-2 gap-3 md:grid-cols-4", children: [_jsxs("div", { className: "panel p-3 text-sm", children: [_jsx("div", { className: "muted text-xs", children: "Frames analysed" }), _jsx("div", { className: "text-xl font-semibold", children: s.frames_processed }), _jsxs("div", { className: "muted text-xs", children: ["at ", s.sample_fps, " fps of ", s.duration_seconds?.toFixed?.(1) ?? "?", " s"] })] }), _jsxs("div", { className: "panel p-3 text-sm", children: [_jsx("div", { className: "muted text-xs", children: "Vehicles tracked" }), _jsx("div", { className: "text-xl font-semibold", children: tracks.length }), _jsxs("div", { className: "muted text-xs", children: [skipped.length, " ignored"] })] }), _jsxs("div", { className: "panel p-3 text-sm", children: [_jsx("div", { className: "muted text-xs", children: "Processing speed" }), _jsxs("div", { className: "text-xl font-semibold", children: [s.stats?.processing_fps ?? "—", " fps"] }), _jsxs("div", { className: "muted text-xs", children: [s.stats?.avg_ms_per_frame, " ms / frame (CPU)"] })] }), _jsxs("div", { className: "panel p-3 text-sm", children: [_jsx("div", { className: "muted text-xs", children: "OCR runs" }), _jsx("div", { className: "text-xl font-semibold", children: s.stats?.ocr_runs }), _jsxs("div", { className: "muted text-xs", children: [s.stats?.plate_detections, " plate detections"] })] })] }), _jsx(Card, { title: "Tracked vehicles (one event per vehicle, not per frame)", padded: false, children: _jsx(Table, { head: ["Track", "Seen", "Type", "Chosen plate", "Confidence", "Agreement", "Support", "Alternatives", "Event"], empty: !tracks.length, children: tracks.map((t) => (_jsxs("tr", { className: "align-top", children: [_jsx("td", { children: t.track_id }), _jsxs("td", { className: "text-xs whitespace-nowrap", children: [t.first_t.toFixed(1), "\u2013", t.last_t.toFixed(1), " s \u00B7 ", t.frames, " fr"] }), _jsx("td", { children: label(t.vehicle_type) }), _jsx("td", { children: t.plate ? _jsx("span", { className: "plate", children: t.plate }) : t.plate_raw ? _jsxs("span", { className: "muted", children: [t.plate_raw, " (invalid)"] }) : _jsx("span", { className: "muted", children: "none" }) }), _jsx("td", { children: _jsx(Confidence, { value: t.ocr_confidence }) }), _jsx("td", { children: t.agreement == null ? "—" : `${Math.round(t.agreement * 100)}%` }), _jsx("td", { children: t.support ?? "—" }), _jsx("td", { className: "text-xs", children: t.alternatives?.map((a) => (_jsxs("div", { children: [_jsx("span", { className: "plate", children: a.plate }), " \u00D7", a.votes] }, a.plate))) }), _jsx("td", { className: "max-w-xs text-xs", children: t.event ? (_jsxs(_Fragment, { children: [_jsx(EventStatusBadge, { status: t.event.status }), " ", _jsx("div", { className: "muted", children: t.event.outcome })] })) : ("—") })] }, t.track_id))) }) }), !!skipped.length && (_jsx(Card, { title: "Ignored tracks", padded: false, children: _jsx(Table, { head: ["Track", "Frames", "Type", "Plate read", "Why ignored"], children: skipped.map((t) => (_jsxs("tr", { children: [_jsx("td", { children: t.track_id }), _jsx("td", { children: t.frames }), _jsx("td", { children: label(t.vehicle_type) }), _jsx("td", { children: t.plate_raw ?? "—" }), _jsx("td", { className: "muted text-xs", children: t.reason })] }, t.track_id))) }) }))] }));
}
