import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
/** One visit: evidence, status control (with audited overrides), corrections, billing, messages, timeline. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Pencil, Receipt, Send, UserPlus } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router";
import { api } from "../api/client";
import { CharConfidences, Confidence, ConsentNotice, EventStatusBadge, Flags, LocationBadge, Media, Plate, PlateInput, StatusBadge, VehicleTypeSelect } from "../components/domain";
import { Badge, Button, Card, Checkbox, Empty, ErrorBox, Field, Input, Modal, Notice, Select, Spinner, Table, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { LOCATION_LABEL, STATUS_LABEL, dateTime, label, rupees, toPaise } from "../lib/format";
export default function VisitDetail() {
    const { id } = useParams();
    const { can } = useAuth();
    const loc = useLocation();
    const validId = /^[1-9]\d{0,9}$/.test(id ?? "");
    const visit = useQuery({ queryKey: ["visit", Number(id)], queryFn: () => api.get(`/visits/${id}`), enabled: validId });
    const events = useQuery({
        queryKey: ["events", "visit", Number(id)],
        queryFn: () => api.get("/recognition/events", { visit_id: id, limit: 50 }),
        enabled: validId,
    });
    const [modal, setModal] = useState(null);
    useEffect(() => {
        if (loc.hash === "#bill")
            document.getElementById("bill")?.scrollIntoView({ behavior: "smooth" });
    }, [loc.hash, visit.data]);
    if (!validId)
        return (_jsxs("div", { className: "flex flex-col gap-4", children: [_jsxs(Link, { to: "/visits", className: "muted inline-flex items-center gap-1 text-sm hover:underline", children: [_jsx(ArrowLeft, { className: "h-4 w-4" }), " Visits"] }), _jsx(Empty, { children: "Visit not found. Check the link or search for the visit on the Visits page." })] }));
    if (visit.isLoading)
        return _jsx(Spinner, {});
    if (visit.error)
        return _jsx(ErrorBox, { error: visit.error });
    const v = visit.data;
    const staff = can("OWNER", "COUNTER");
    const closed = v.status === "DELIVERED" || v.status === "CANCELLED";
    return (_jsxs("div", { className: "flex flex-col gap-4", children: [_jsx("div", { children: _jsxs(Link, { to: "/board", className: "muted inline-flex items-center gap-1 text-sm hover:underline", children: [_jsx(ArrowLeft, { className: "h-4 w-4" }), " Live tracking"] }) }), _jsxs("div", { className: "panel flex flex-wrap items-start gap-4 p-4", children: [_jsxs("div", { className: "min-w-0 flex-1", children: [_jsxs("div", { className: "flex flex-wrap items-center gap-3", children: [_jsx("span", { className: "text-2xl", children: _jsx(Plate, { visit: v }) }), _jsx(StatusBadge, { status: v.status }), !closed && _jsx(LocationBadge, { location: v.location })] }), _jsxs("div", { className: "muted mt-1 text-sm", children: [v.visit_no, " \u00B7 ", label(v.vehicle_type), " \u00B7 arrived ", dateTime(v.arrived_at), " \u00B7 via ", label(v.created_via), v.entry_source_code ? ` (${v.entry_source_code})` : ""] }), _jsx("div", { className: "mt-2", children: _jsx(Flags, { flags: v.flags }) }), v.cancel_reason && _jsxs("p", { className: "mt-2 text-sm text-red-600", children: ["Cancelled: ", v.cancel_reason] }), v.merged_into_visit_id && (_jsxs("p", { className: "mt-2 text-sm", children: ["Merged into ", _jsxs(Link, { className: "underline", to: `/visits/${v.merged_into_visit_id}`, children: ["visit #", v.merged_into_visit_id] })] }))] }), _jsxs("div", { className: "flex flex-wrap gap-2", children: [_jsx(Button, { size: "lg", variant: "primary", onClick: () => setModal("status"), children: "Change status" }), _jsxs(Button, { size: "lg", onClick: () => setModal("plate"), children: [_jsx(Pencil, { className: "h-4 w-4" }), " Correct plate"] }), _jsx(Button, { size: "lg", onClick: () => setModal("details"), children: "Edit details" })] })] }), v.needs_review && (_jsxs(Notice, { children: ["This visit needs review (uncertain or missing plate). WhatsApp messages are held until it is resolved. ", _jsx(Link, { to: "/review", className: "underline", children: "Open review queue" })] })), _jsxs("div", { className: "grid gap-4 lg:grid-cols-3", children: [_jsx(Card, { title: "Camera evidence", className: "lg:col-span-2", children: _jsxs("div", { className: "flex flex-wrap gap-3", children: [_jsx(Media, { url: v.snapshot_url, alt: "vehicle snapshot", className: "max-h-64 w-full max-w-md bg-black/5" }), _jsx(Media, { url: v.plate_crop_url, alt: "plate crop", className: "h-24 w-56 bg-black/5" })] }) }), _jsxs(Card, { title: "Customer & vehicle", children: [v.customer ? (_jsxs("div", { className: "flex flex-col gap-1 text-sm", children: [staff ? (_jsx(Link, { to: `/customers/${v.customer.id}`, className: "font-medium underline", children: v.customer.name || "Unnamed customer" })) : (_jsx("span", { className: "font-medium", children: v.customer.name || "Customer" })), _jsx("span", { children: v.customer.phone }), _jsx("span", { children: v.customer.whatsapp_consent ? _jsx(Badge, { tone: "green", children: "WhatsApp consent" }) : _jsx(Badge, { children: "No WhatsApp consent" }) }), v.vehicle && (_jsx(Link, { to: `/vehicles/${v.vehicle.id}`, className: "muted mt-2 underline", children: [v.vehicle.make, v.vehicle.model, v.vehicle.colour].filter(Boolean).join(" · ") || "Vehicle record" }))] })) : (_jsxs("div", { className: "flex flex-col gap-3 text-sm", children: [_jsx("p", { className: "muted", children: v.plate_canonical ? "This vehicle is not registered to a customer." : "No plate recorded yet — correct the plate first." }), staff && v.plate_canonical && (_jsxs(Button, { onClick: () => setModal("register"), children: [_jsx(UserPlus, { className: "h-4 w-4" }), " Register customer"] }))] })), v.notes && _jsx("p", { className: "mt-3 rounded-lg bg-[var(--panel-2)] p-2 text-sm", children: v.notes })] })] }), staff && _jsx(BillSection, { visitId: v.id, status: v.status }), staff && _jsx(MessagesSection, { visitId: v.id }), _jsx(Card, { title: "Recognition events", padded: false, children: events.data?.items.length ? (_jsx(Table, { head: ["Captured", "Point", "Read", "Confidence", "Support", "Result", "Image"], children: events.data.items.map((e) => (_jsxs("tr", { children: [_jsx("td", { className: "whitespace-nowrap", children: dateTime(e.captured_at) }), _jsx("td", { children: label(e.source_role) }), _jsx("td", { children: e.plate_raw ? _jsx(CharConfidences, { text: e.plate_raw, probs: e.char_confidences }) : _jsx("span", { className: "muted", children: "no plate" }) }), _jsx("td", { children: _jsx(Confidence, { value: e.ocr_confidence }) }), _jsx("td", { children: e.support ?? "—" }), _jsxs("td", { className: "max-w-xs", children: [_jsx(EventStatusBadge, { status: e.processing_status }), _jsx("div", { className: "muted text-xs", children: e.outcome })] }), _jsx("td", { children: _jsx(Media, { url: e.plate_crop_url || e.snapshot_url, alt: "event", className: "h-10 w-24" }) })] }, e.id))) })) : (_jsx(Empty, { children: "No camera events (manual visit)." })) }), _jsx(Card, { title: "Timeline", children: _jsx("ol", { className: "relative flex flex-col gap-3 border-l border-[var(--border)] pl-4", children: [...v.timeline]
                        .sort((a, b) => a.at.localeCompare(b.at))
                        .map((t, i) => (_jsxs("li", { className: "text-sm", children: [_jsx("span", { className: "absolute -left-1.5 mt-1.5 h-3 w-3 rounded-full bg-brand" }), _jsxs("div", { className: "flex flex-wrap items-center gap-2", children: [_jsx("span", { className: "font-medium", children: t.kind === "status" ? STATUS_LABEL[t.to] ?? t.to : t.kind === "location" ? `Moved to ${LOCATION_LABEL[t.to] ?? t.to}` : t.to }), t.is_override && _jsx(Badge, { tone: "red", children: "override" }), t.is_backfill && _jsx(Badge, { tone: "violet", children: "backfilled" }), _jsxs("span", { className: "muted text-xs", children: [dateTime(t.at), " \u00B7 ", label(t.source), " ", t.origin ? `(${label(t.origin)})` : "", " ", t.user ? `· ${t.user}` : ""] })] }), t.reason && _jsxs("div", { className: "muted text-xs", children: ["Reason: ", t.reason] })] }, i))) }) }), _jsx(StatusModal, { open: modal === "status", onClose: () => setModal(null), visit: v }), _jsx(PlateModal, { open: modal === "plate", onClose: () => setModal(null), visit: v }), _jsx(DetailsModal, { open: modal === "details", onClose: () => setModal(null), visit: v }), _jsx(RegisterModal, { open: modal === "register", onClose: () => setModal(null), visit: v })] }));
}
function useInvalidateVisit(id) {
    const qc = useQueryClient();
    return () => {
        qc.invalidateQueries({ queryKey: ["visit", id] });
        qc.invalidateQueries({ queryKey: ["board"] });
        qc.invalidateQueries({ queryKey: ["visits"] });
    };
}
function StatusModal({ open, onClose, visit }) {
    const { user } = useAuth();
    const rules = useQuery({ queryKey: ["visit-rules"], queryFn: () => api.get("/visits/rules"), staleTime: Infinity });
    const refresh = useInvalidateVisit(visit.id);
    const [target, setTarget] = useState("");
    const [reason, setReason] = useState("");
    const [location, setLocation] = useState(visit.location);
    const options = Object.entries(rules.data?.transitions[visit.status] ?? {}).filter(([to, kind]) => kind !== "INVALID" && !(user?.role === "BAY" && (to === "DELIVERED" || to === "CANCELLED")));
    const kind = rules.data?.transitions[visit.status]?.[target];
    const needsReason = kind === "OVERRIDE" || target === "CANCELLED";
    const reasons = target === "CANCELLED" ? rules.data?.cancel_reasons : rules.data?.override_reasons;
    const status = useMutation({
        mutationFn: () => api.post(`/visits/${visit.id}/status`, { status: target, reason: reason || null, override: kind === "OVERRIDE", expected_version: visit.version }),
        onSuccess: () => {
            refresh();
            onClose();
        },
        onError: refresh,
    });
    const move = useMutation({
        mutationFn: () => api.post(`/visits/${visit.id}/location`, { location }),
        onSuccess: () => {
            refresh();
            onClose();
        },
    });
    return (_jsxs(Modal, { open: open, onClose: onClose, title: `Change status – ${visit.plate_display ?? visit.visit_no}`, children: [_jsxs("form", { className: "flex flex-col gap-4", onSubmit: (e) => {
                    e.preventDefault();
                    status.mutate();
                }, children: [_jsx(Field, { label: "New status", hint: kind === "FORWARD_SKIP" ? "A stage will be marked as skipped." : kind === "OVERRIDE" ? "Override: a reason is required and the change is audited." : undefined, children: _jsxs(Select, { value: target, onChange: (e) => setTarget(e.target.value), required: true, children: [_jsx("option", { value: "", children: "Choose\u2026" }), options.map(([to, k]) => (_jsxs("option", { value: to, children: [STATUS_LABEL[to] ?? to, k === "OVERRIDE" ? " (override)" : k === "FORWARD_SKIP" ? " (skips a step)" : ""] }, to)))] }) }), needsReason && (_jsxs(Field, { label: "Reason", children: [_jsxs(Select, { value: reasons?.includes(reason) ? reason : reason ? "__other" : "", onChange: (e) => setReason(e.target.value === "__other" ? " " : e.target.value), required: true, children: [_jsx("option", { value: "", children: "Choose\u2026" }), reasons?.map((r) => (_jsx("option", { children: r }, r))), _jsx("option", { value: "__other", children: "Other\u2026" })] }), reason && !reasons?.includes(reason) && _jsx(Input, { className: "mt-2", value: reason.trimStart(), onChange: (e) => setReason(e.target.value), placeholder: "Describe the reason", required: true, minLength: 3 })] })), _jsx(ErrorBox, { error: status.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", onClick: onClose, children: "Close" }), _jsx(Button, { type: "submit", variant: "primary", disabled: !target, loading: status.isPending, children: "Apply" })] })] }), visit.status !== "DELIVERED" && visit.status !== "CANCELLED" && (_jsxs("div", { className: "mt-6 border-t border-[var(--border)] pt-4", children: [_jsx(Field, { label: "Correct location only (status unchanged)", children: _jsxs("div", { className: "flex gap-2", children: [_jsx(Select, { value: location, onChange: (e) => setLocation(e.target.value), className: "flex-1", children: Object.entries(LOCATION_LABEL).map(([k, l]) => (_jsx("option", { value: k, children: l }, k))) }), _jsx(Button, { onClick: () => move.mutate(), loading: move.isPending, disabled: location === visit.location, children: "Move" })] }) }), _jsx(ErrorBox, { error: move.error, className: "mt-2" })] }))] }));
}
function PlateModal({ open, onClose, visit }) {
    const refresh = useInvalidateVisit(visit.id);
    const [plate, setPlate] = useState(visit.plate_display ?? "");
    const [reason, setReason] = useState("");
    const m = useMutation({
        mutationFn: () => api.post(`/visits/${visit.id}/plate`, { plate, reason: reason || null }),
        onSuccess: () => {
            refresh();
            onClose();
        },
    });
    return (_jsx(Modal, { open: open, onClose: onClose, title: "Correct number plate", children: _jsxs("form", { className: "flex flex-col gap-4", onSubmit: (e) => {
                e.preventDefault();
                m.mutate();
            }, children: [_jsx(Media, { url: visit.plate_crop_url, alt: "plate crop", className: "h-24 w-full bg-black/5" }), _jsx(Field, { label: "Correct plate", children: _jsx(PlateInput, { value: plate, onChange: setPlate, autoFocus: true, required: true }) }), _jsx(Field, { label: "Reason (optional)", children: _jsx(Input, { value: reason, onChange: (e) => setReason(e.target.value), placeholder: "e.g. camera misread 8 as B" }) }), _jsx(ErrorBox, { error: m.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", onClick: onClose, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", loading: m.isPending, children: "Save correction" })] })] }) }));
}
function DetailsModal({ open, onClose, visit }) {
    const refresh = useInvalidateVisit(visit.id);
    const [type, setType] = useState(visit.vehicle_type ?? "");
    const [notes, setNotes] = useState(visit.notes ?? "");
    const m = useMutation({
        mutationFn: () => api.patch(`/visits/${visit.id}`, { vehicle_type: type || null, notes }),
        onSuccess: () => {
            refresh();
            onClose();
        },
    });
    return (_jsx(Modal, { open: open, onClose: onClose, title: "Edit visit details", children: _jsxs("div", { className: "flex flex-col gap-4", children: [_jsx(Field, { label: "Vehicle type", children: _jsx(VehicleTypeSelect, { value: type, onChange: setType, allowEmpty: true }) }), _jsx(Field, { label: "Notes", children: _jsx(Textarea, { value: notes, onChange: (e) => setNotes(e.target.value), maxLength: 2000 }) }), _jsx(ErrorBox, { error: m.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { onClick: onClose, children: "Cancel" }), _jsx(Button, { variant: "primary", loading: m.isPending, onClick: () => m.mutate(), children: "Save" })] })] }) }));
}
function RegisterModal({ open, onClose, visit }) {
    const refresh = useInvalidateVisit(visit.id);
    const [f, setF] = useState({ phone: "", name: "", whatsapp_consent: false, make: "", model: "", colour: "", vehicle_type: visit.vehicle_type || "CAR" });
    const m = useMutation({
        mutationFn: () => api.post("/registrations", { ...f, plate: visit.plate_display ?? visit.plate_canonical, make: f.make || null, model: f.model || null, colour: f.colour || null }),
        onSuccess: () => {
            refresh();
            onClose();
        },
    });
    return (_jsx(Modal, { open: open, onClose: onClose, title: `Register ${visit.plate_display}`, children: _jsxs("form", { className: "flex flex-col gap-3", onSubmit: (e) => {
                e.preventDefault();
                m.mutate();
            }, children: [_jsx(Field, { label: "Mobile number", hint: "Existing customers are matched by phone.", children: _jsx(Input, { value: f.phone, onChange: (e) => setF({ ...f, phone: e.target.value }), inputMode: "tel", required: true, autoFocus: true, placeholder: "98470 12345" }) }), _jsx(Field, { label: "Name", children: _jsx(Input, { value: f.name, onChange: (e) => setF({ ...f, name: e.target.value }) }) }), _jsx(Field, { label: "Vehicle type", hint: "Pre-filled from the camera; it sets the price.", children: _jsx(VehicleTypeSelect, { value: f.vehicle_type, onChange: (vehicle_type) => setF({ ...f, vehicle_type }) }) }), _jsxs("div", { className: "grid grid-cols-3 gap-2", children: [_jsx(Field, { label: "Make", children: _jsx(Input, { value: f.make, onChange: (e) => setF({ ...f, make: e.target.value }) }) }), _jsx(Field, { label: "Model", children: _jsx(Input, { value: f.model, onChange: (e) => setF({ ...f, model: e.target.value }) }) }), _jsx(Field, { label: "Colour", children: _jsx(Input, { value: f.colour, onChange: (e) => setF({ ...f, colour: e.target.value }) }) })] }), _jsx(ConsentNotice, {}), _jsx(Checkbox, { label: "Customer agrees to WhatsApp updates (read the notice above to them)", checked: f.whatsapp_consent, onChange: (c) => setF({ ...f, whatsapp_consent: c }) }), _jsx(ErrorBox, { error: m.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", onClick: onClose, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", loading: m.isPending, children: "Register" })] })] }) }));
}
function BillSection({ visitId, status }) {
    const qc = useQueryClient();
    const draft = useQuery({ queryKey: ["bills", "draft", visitId], queryFn: () => api.get(`/visits/${visitId}/bill-draft`) });
    const [lines, setLines] = useState(null);
    const [notes, setNotes] = useState("");
    const refresh = () => {
        qc.invalidateQueries({ queryKey: ["bills"] });
        qc.invalidateQueries({ queryKey: ["visit", visitId] });
        qc.invalidateQueries({ queryKey: ["board"] });
    };
    const create = useMutation({ mutationFn: () => api.post("/bills", { visit_id: visitId, lines, notes: notes || null }), onSuccess: refresh });
    const pay = useMutation({ mutationFn: (mode) => api.post(`/bills/${draft.data.existing.id}/pay`, { payment_mode: mode }), onSuccess: refresh });
    useEffect(() => {
        if (draft.data && !lines)
            setLines(draft.data.lines);
    }, [draft.data, lines]);
    if (draft.isLoading)
        return _jsx(Spinner, {});
    const b = draft.data?.existing;
    return (_jsx("div", { id: "bill", children: _jsxs(Card, { title: _jsxs("span", { className: "flex items-center gap-2", children: [_jsx(Receipt, { className: "h-4 w-4" }), " Bill"] }), actions: b && _jsx(Link, { to: `/billing/${b.id}`, className: "text-sm underline", children: "Open bill / receipt" }), children: [_jsx(ErrorBox, { error: draft.error }), b ? (_jsxs("div", { className: "flex flex-wrap items-center gap-4", children: [_jsxs("div", { children: [_jsx("div", { className: "font-mono font-semibold", children: b.bill_no }), _jsx("div", { className: "text-2xl font-semibold", children: rupees(b.total_paise) })] }), _jsx(Badge, { tone: b.status === "PAID" ? "green" : "amber", children: b.status === "PAID" ? `Paid (${b.payment_mode})` : "Unpaid" }), b.status === "UNPAID" && (_jsx("div", { className: "flex flex-wrap gap-2", children: ["CASH", "UPI", "CARD"].map((m) => (_jsxs(Button, { size: "lg", variant: "success", loading: pay.isPending && pay.variables === m, onClick: () => pay.mutate(m), children: ["Paid by ", m] }, m))) })), _jsx(ErrorBox, { error: pay.error })] })) : status === "CANCELLED" ? (_jsx(Empty, { children: "Cancelled visits are not billed." })) : (_jsxs("div", { className: "flex flex-col gap-3", children: [(lines ?? []).map((l, i) => (_jsxs("div", { className: "grid grid-cols-[1fr_5rem_7rem_auto] items-end gap-2", children: [_jsx(Field, { label: i === 0 ? "Description" : " ", children: _jsx(Input, { value: l.description, onChange: (e) => setLines(lines.map((x, j) => (j === i ? { ...x, description: e.target.value } : x))) }) }), _jsx(Field, { label: i === 0 ? "Qty" : " ", children: _jsx(Input, { type: "number", min: 1, value: l.quantity, onChange: (e) => setLines(lines.map((x, j) => (j === i ? { ...x, quantity: Number(e.target.value) } : x))) }) }), _jsx(Field, { label: l.kind === "ADJUSTMENT" ? "Discount ₹" : i === 0 ? "Price ₹" : " ", children: _jsx(Input, { type: "number", min: 0, step: "0.01", value: Math.abs(l.unit_paise) / 100, onChange: (e) => {
                                            const amount = toPaise(e.target.value) * (l.kind === "ADJUSTMENT" ? -1 : 1); // discounts are stored negative
                                            setLines(lines.map((x, j) => (j === i ? { ...x, unit_paise: amount, from_price_list: false } : x)));
                                        } }) }), _jsx(Button, { variant: "ghost", onClick: () => setLines(lines.filter((_, j) => j !== i)), disabled: lines.length === 1, "aria-label": "Remove line", children: "\u2715" })] }, i))), _jsxs("div", { className: "flex flex-wrap gap-2", children: [_jsx(Button, { size: "sm", onClick: () => setLines([...(lines ?? []), { kind: "EXTRA", description: "", quantity: 1, unit_paise: 0 }]), children: "+ Extra charge" }), _jsx(Button, { size: "sm", onClick: () => setLines([...(lines ?? []), { kind: "ADJUSTMENT", description: "Discount", quantity: 1, unit_paise: 0 }]), children: "+ Discount" })] }), lines?.some((l) => l.from_price_list === false) && (_jsx(Field, { label: "Reason for price change (required)", children: _jsx(Input, { value: notes, onChange: (e) => setNotes(e.target.value), placeholder: "e.g. extra-dirty vehicle" }) })), _jsxs("div", { className: "flex items-center justify-between", children: [_jsxs("span", { className: "text-lg font-semibold", children: ["Subtotal ", rupees((lines ?? []).reduce((s, l) => s + l.quantity * l.unit_paise, 0))] }), _jsx(Button, { variant: "primary", size: "lg", loading: create.isPending, onClick: () => create.mutate(), children: "Create bill" })] }), _jsx(ErrorBox, { error: create.error })] }))] }) }));
}
function MessagesSection({ visitId }) {
    const qc = useQueryClient();
    const q = useQuery({ queryKey: ["notifications", "visit", visitId], queryFn: () => api.get("/notifications", { visit_id: visitId }) });
    const resend = useMutation({ mutationFn: (id) => api.post(`/notifications/${id}/resend`), onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }) });
    if (!q.data?.items.length)
        return null;
    return (_jsxs(Card, { title: "WhatsApp messages", padded: false, actions: q.data.provider.is_simulated && _jsx(Badge, { tone: "amber", children: "Mock provider \u2013 nothing is really sent" }), children: [_jsx(Table, { head: ["Message", "To", "Status", "When", ""], children: q.data.items.map((n) => (_jsxs("tr", { children: [_jsxs("td", { children: [_jsx("div", { className: "font-medium", children: label(n.template_code) }), _jsx("div", { className: "muted max-w-md truncate text-xs", title: n.rendered_body, children: n.rendered_body })] }), _jsx("td", { className: "whitespace-nowrap", children: n.to_phone ?? "—" }), _jsxs("td", { children: [_jsx(Badge, { tone: n.status === "FAILED" ? "red" : n.is_simulated ? "amber" : n.status === "DELIVERED" || n.status === "READ" ? "green" : "gray", children: n.delivery_label }), n.error && _jsx("div", { className: "text-xs text-red-600", children: n.error })] }), _jsx("td", { className: "whitespace-nowrap", children: dateTime(n.sent_at || n.queued_at) }), _jsx("td", { children: _jsxs(Button, { size: "sm", onClick: () => resend.mutate(n.id), loading: resend.isPending && resend.variables === n.id, children: [_jsx(Send, { className: "h-3 w-3" }), " Resend"] }) })] }, n.id))) }), _jsx(ErrorBox, { error: resend.error, className: "m-3" })] }));
}
