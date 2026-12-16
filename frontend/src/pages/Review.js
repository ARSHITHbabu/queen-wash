import { jsx as _jsx, jsxs as _jsxs, Fragment as _Fragment } from "react/jsx-runtime";
/**
 * Manual review queue: uncertain reads, unmatched bay events, possible duplicates.
 * Suggestions are offered for one-tap confirmation; nothing is applied without a staff action.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Link2, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import { CharConfidences, Confidence, Media, Plate, PlateInput, StatusBadge } from "../components/domain";
import { Badge, Button, Card, Checkbox, Empty, ErrorBox, Field, Input, Modal, PageHeader, Select, Spinner, Tabs } from "../components/ui";
import { useAuth } from "../lib/auth";
import { dateTime, label } from "../lib/format";
const KIND_LABEL = {
    LOW_CONFIDENCE: "Low confidence read",
    INVALID_PLATE: "Invalid plate read",
    AMBIGUOUS_PLATE: "Ambiguous plate",
    NEAR_MATCH: "Close to a known plate",
    UNIDENTIFIED_VEHICLE: "Vehicle without readable plate",
    RETROACTIVE_VISIT: "Entry was missed",
    POSSIBLE_DUPLICATE_VISIT: "Possible duplicate visit",
    CONFLICTING_READS: "Conflicting reads",
    UNMATCHED_BAY_EVENT: "Unmatched bay detection",
};
export default function Review() {
    const [status, setStatus] = useState("OPEN");
    const [kind, setKind] = useState("");
    const q = useQuery({ queryKey: ["review", status, kind], queryFn: () => api.get("/review", { status, kind: kind || undefined, limit: 100 }) });
    return (_jsxs("div", { children: [_jsx(PageHeader, { title: "Review queue", sub: "Confirm uncertain recognitions. The system never guesses a plate \u2014 staff decide.", actions: _jsxs(Select, { value: kind, onChange: (e) => setKind(e.target.value), "aria-label": "Filter by kind", children: [_jsx("option", { value: "", children: "All kinds" }), Object.entries(KIND_LABEL).map(([k, l]) => (_jsx("option", { value: k, children: l }, k)))] }) }), _jsx(Tabs, { value: status, onChange: setStatus, tabs: [
                    { id: "OPEN", label: `Open${status === "OPEN" && q.data ? ` (${q.data.total})` : ""}` },
                    { id: "RESOLVED", label: "Resolved" },
                    { id: "REJECTED", label: "Rejected" },
                ] }), _jsxs("div", { className: "mt-4 flex flex-col gap-4", children: [_jsx(ErrorBox, { error: q.error }), q.isLoading && _jsx(Spinner, {}), q.data?.items.length === 0 && _jsx(Card, { children: _jsx(Empty, { children: status === "OPEN" ? "Nothing to review. 🎉" : "No items." }) }), q.data?.items.map((it) => (_jsx(ReviewCard, { item: it }, it.id)))] })] }));
}
function ReviewCard({ item }) {
    const qc = useQueryClient();
    const { can } = useAuth();
    const [plate, setPlate] = useState(item.event?.plate_display || item.event?.plate_raw || "");
    const [reject, setReject] = useState(false);
    const [assign, setAssign] = useState(false);
    const open = item.status === "OPEN";
    const done = () => {
        ["review", "board", "visits", "visit", "live"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    };
    const act = useMutation({
        mutationFn: (a) => api.post(`/review/${item.id}/${a.path}`, a.body),
        onSuccess: done,
    });
    const ev = item.event;
    const pick = (s) => {
        if (s.type === "open_visit" && s.visit_id)
            act.mutate({ path: "assign", body: { visit_id: s.visit_id, reason: `suggestion: ${s.reason}` } });
        else if (s.type === "merge" && s.visit_id && item.visit_id)
            act.mutate({ path: "merge", body: { keep_visit_id: item.visit_id, remove_visit_id: s.visit_id, reason: s.reason } });
        else if (s.plate)
            act.mutate({ path: "confirm-plate", body: { plate: s.plate, reason: `suggestion: ${s.reason}` } });
    };
    return (_jsxs("section", { className: `panel p-4 ${open ? "" : "opacity-80"}`, children: [_jsxs("div", { className: "flex flex-wrap items-start justify-between gap-2", children: [_jsxs("div", { children: [_jsxs("div", { className: "flex flex-wrap items-center gap-2", children: [_jsx(Badge, { tone: item.kind === "POSSIBLE_DUPLICATE_VISIT" || item.kind === "UNIDENTIFIED_VEHICLE" ? "red" : "amber", children: KIND_LABEL[item.kind] ?? item.kind }), _jsx("span", { className: "muted text-xs", children: dateTime(item.created_at) })] }), _jsx("p", { className: "mt-1 font-medium", children: item.summary })] }), item.visit && (_jsxs(Link, { to: `/visits/${item.visit.id}`, className: "flex items-center gap-2 text-sm underline", children: [item.visit.visit_no, " ", _jsx(StatusBadge, { status: item.visit.status })] }))] }), _jsxs("div", { className: "mt-3 grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]", children: [_jsxs("div", { className: "flex flex-col gap-2", children: [_jsx(Media, { url: ev?.plate_crop_url, alt: "plate crop", className: "h-28 w-full bg-black/5" }), _jsx(Media, { url: ev?.snapshot_url || item.visit?.snapshot_url, alt: "vehicle snapshot", className: "max-h-56 w-full bg-black/5" })] }), _jsxs("div", { className: "flex flex-col gap-3 text-sm", children: [ev && (_jsxs("dl", { className: "grid grid-cols-[8rem_1fr] gap-x-3 gap-y-1", children: [_jsx("dt", { className: "muted", children: "Camera read" }), _jsx("dd", { children: ev.plate_raw ? _jsx(CharConfidences, { text: ev.plate_raw, probs: ev.char_confidences }) : _jsx("span", { className: "muted", children: "nothing readable" }) }), _jsx("dt", { className: "muted", children: "Confidence" }), _jsxs("dd", { children: [_jsx(Confidence, { value: ev.ocr_confidence }), " ", ev.support != null && _jsxs("span", { className: "muted", children: ["\u00B7 ", ev.support, " independent reading(s)"] }), ev.agreement != null && _jsxs("span", { className: "muted", children: [" \u00B7 agreement ", (ev.agreement * 100).toFixed(0), "%"] })] }), _jsx("dt", { className: "muted", children: "Detection point" }), _jsxs("dd", { children: [label(ev.source_role), " \u00B7 ", dateTime(ev.captured_at)] }), !!ev.plate_issues?.length && (_jsxs(_Fragment, { children: [_jsx("dt", { className: "muted", children: "Issues" }), _jsx("dd", { children: ev.plate_issues.join("; ") })] })), !!ev.alternatives?.length && (_jsxs(_Fragment, { children: [_jsx("dt", { className: "muted", children: "Other reads" }), _jsx("dd", { className: "flex flex-wrap gap-1", children: ev.alternatives.map((a) => (_jsx("span", { className: "plate rounded bg-[var(--panel-2)] px-1.5", title: `${a.votes} vote(s), mean ${a.mean_confidence}`, children: a.plate }, a.plate))) })] }))] })), item.related_visit && (_jsxs("p", { children: ["Related visit: ", _jsx(Link, { className: "underline", to: `/visits/${item.related_visit.id}`, children: item.related_visit.visit_no }), " ", _jsx(Plate, { visit: item.related_visit })] })), open ? (_jsxs(_Fragment, { children: [!!item.suggestions?.length && (_jsxs("div", { children: [_jsx("div", { className: "muted mb-1 text-xs font-medium uppercase", children: "Suggestions (tap to confirm)" }), _jsx("div", { className: "flex flex-wrap gap-2", children: item.suggestions.map((s, i) => (_jsxs(Button, { size: "lg", onClick: () => pick(s), loading: act.isPending, title: s.reason, children: [s.type === "open_visit" || s.type === "merge" ? _jsx(Link2, { className: "h-4 w-4" }) : _jsx(Check, { className: "h-4 w-4" }), _jsx("span", { className: "plate", children: s.plate ?? s.visit_no }), _jsx("span", { className: "muted text-xs", children: s.type === "open_visit" ? `visit ${s.visit_no}` : s.type === "merge" ? "merge" : s.registered || s.type === "registered" ? "registered" : "format fix" })] }, i))) })] })), item.kind !== "UNMATCHED_BAY_EVENT" && item.kind !== "POSSIBLE_DUPLICATE_VISIT" && (_jsxs("form", { className: "flex flex-wrap items-end gap-2", onSubmit: (e) => {
                                            e.preventDefault();
                                            act.mutate({ path: "confirm-plate", body: { plate } });
                                        }, children: [_jsx(Field, { label: "Plate as seen in the image", className: "min-w-56 flex-1", children: _jsx(PlateInput, { value: plate, onChange: setPlate }) }), _jsx(Button, { type: "submit", variant: "primary", size: "lg", loading: act.isPending, disabled: !plate.trim(), children: "Confirm plate" })] })), _jsxs("div", { className: "flex flex-wrap gap-2", children: [item.kind === "UNMATCHED_BAY_EVENT" || item.kind === "NEAR_MATCH" ? (_jsxs(Button, { onClick: () => setAssign(true), children: [_jsx(Link2, { className: "h-4 w-4" }), " Assign to visit\u2026"] })) : null, (item.kind === "RETROACTIVE_VISIT" || item.kind === "POSSIBLE_DUPLICATE_VISIT" || item.kind === "NEAR_MATCH") && (_jsxs(Button, { variant: "success", onClick: () => act.mutate({ path: "approve", body: {} }), loading: act.isPending, children: [_jsx(Check, { className: "h-4 w-4" }), " Looks right"] })), _jsxs(Button, { variant: "ghost", onClick: () => setReject(true), children: [_jsx(X, { className: "h-4 w-4" }), " Reject"] })] }), _jsx(ErrorBox, { error: act.error })] })) : (_jsxs("p", { className: "muted", children: [item.status.toLowerCase(), " ", item.resolved_at ? dateTime(item.resolved_at) : "", " ", item.resolution ? `— ${item.resolution}` : ""] }))] })] }), _jsx(RejectModal, { open: reject, onClose: () => setReject(false), item: item, canCancel: !!item.visit_id && can("OWNER", "COUNTER"), onDone: done }), _jsx(AssignModal, { open: assign, onClose: () => setAssign(false), item: item, onDone: done })] }));
}
function RejectModal({ open, onClose, item, canCancel, onDone }) {
    const [reason, setReason] = useState("");
    const [cancelVisit, setCancelVisit] = useState(false);
    const m = useMutation({
        mutationFn: () => api.post(`/review/${item.id}/reject`, { reason, cancel_visit: cancelVisit }),
        onSuccess: () => {
            onDone();
            onClose();
        },
    });
    return (_jsx(Modal, { open: open, onClose: onClose, title: "Reject detection", children: _jsxs("div", { className: "flex flex-col gap-3", children: [_jsx(Field, { label: "Reason", children: _jsx(Input, { value: reason, onChange: (e) => setReason(e.target.value), placeholder: "e.g. false detection (passer-by)", autoFocus: true }) }), canCancel && _jsx(Checkbox, { label: "Also cancel the visit created from this detection", checked: cancelVisit, onChange: setCancelVisit }), _jsx(ErrorBox, { error: m.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { onClick: onClose, children: "Back" }), _jsx(Button, { variant: "danger", disabled: reason.trim().length < 3, loading: m.isPending, onClick: () => m.mutate(), children: "Reject" })] })] }) }));
}
function AssignModal({ open, onClose, item, onDone }) {
    const board = useQuery({ queryKey: ["board"], queryFn: () => api.get("/visits/board"), enabled: open });
    const m = useMutation({
        mutationFn: (visitId) => api.post(`/review/${item.id}/assign`, { visit_id: visitId }),
        onSuccess: () => {
            onDone();
            onClose();
        },
    });
    return (_jsxs(Modal, { open: open, onClose: onClose, title: "Which vehicle was it?", children: [board.isLoading && _jsx(Spinner, {}), _jsxs("div", { className: "flex flex-col gap-2", children: [board.data?.items.map((v) => v && (_jsxs("button", { onClick: () => m.mutate(v.id), className: "flex min-h-12 items-center justify-between gap-2 rounded-lg border border-[var(--border)] px-3 text-left hover:bg-[var(--panel-2)]", children: [_jsxs("span", { children: [_jsx(Plate, { visit: v }), " ", _jsx("span", { className: "muted text-xs", children: v.visit_no })] }), _jsx(StatusBadge, { status: v.status })] }, v.id))), board.data?.items.length === 0 && _jsx(Empty, { children: "No open visits." })] }), _jsx(ErrorBox, { error: m.error, className: "mt-3" })] }));
}
