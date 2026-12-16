import { jsx as _jsx, jsxs as _jsxs, Fragment as _Fragment } from "react/jsx-runtime";
/** Live tracking board: every vehicle on site, by stage, updating in real time. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Plus, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../api/client";
import { Flags, LocationBadge, Media, Plate, PlateInput, VehicleTypeSelect } from "../components/domain";
import { Badge, Button, ErrorBox, Field, Input, Modal, Notice, PageHeader, Spinner, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { duration, label, minutesSince, rupees, time } from "../lib/format";
import { useNow } from "../lib/realtime";
const COLUMNS = [
    { status: "ARRIVED", title: "Waiting", tone: "border-t-amber-500" },
    { status: "WASH_STARTED", title: "Washing", tone: "border-t-blue-500" },
    { status: "WASH_COMPLETED", title: "Wash complete", tone: "border-t-cyan-500" },
    { status: "READY_FOR_PICKUP", title: "Ready for pickup", tone: "border-t-emerald-500" },
];
/** The single most likely next step for a card (big touch button). */
function nextAction(v) {
    switch (v.status) {
        case "ARRIVED":
            return { label: "Start wash", status: "WASH_STARTED" };
        case "WASH_STARTED":
            return v.location === "BAY_1" ? { label: "Move to Bay 2", location: "BAY_2" } : { label: "Wash done", status: "WASH_COMPLETED" };
        case "WASH_COMPLETED":
            return { label: "Mark ready", status: "READY_FOR_PICKUP" };
        case "READY_FOR_PICKUP":
            return { label: "Delivered", status: "DELIVERED" };
        default:
            return null;
    }
}
export default function Board() {
    const { user } = useAuth();
    const now = useNow(30000);
    const [q, setQ] = useState("");
    const [checkIn, setCheckIn] = useState(false);
    const board = useQuery({ queryKey: ["board"], queryFn: () => api.get("/visits/board"), refetchInterval: 60000 });
    const filtered = useMemo(() => {
        const term = q.trim().toUpperCase().replace(/\s/g, "");
        const items = board.data?.items ?? [];
        if (!term)
            return items;
        return items.filter((v) => (v.plate_canonical ?? "").includes(term) || v.visit_no.includes(term) || (v.customer?.name ?? "").toUpperCase().includes(term));
    }, [board.data, q]);
    return (_jsxs("div", { children: [_jsx(PageHeader, { title: "Live tracking", sub: board.data ? `${board.data.items.length} vehicle(s) on site` : undefined, actions: _jsxs(_Fragment, { children: [_jsxs("div", { className: "relative", children: [_jsx(Search, { className: "muted absolute top-3 left-3 h-4 w-4" }), _jsx(Input, { value: q, onChange: (e) => setQ(e.target.value), placeholder: "Find plate / customer", className: "w-56 pl-9", "aria-label": "Filter board" })] }), _jsxs(Button, { variant: "primary", size: "lg", onClick: () => setCheckIn(true), children: [_jsx(Plus, { className: "h-5 w-5" }), " Manual check-in"] })] }) }), _jsx(ErrorBox, { error: board.error, className: "mb-4" }), board.isLoading ? (_jsx(Spinner, {})) : (_jsx("div", { className: "grid gap-4 md:grid-cols-2 xl:grid-cols-4", children: COLUMNS.map((col) => {
                    const items = filtered.filter((v) => v.status === col.status);
                    return (_jsxs("section", { className: `panel border-t-4 ${col.tone} flex min-h-40 flex-col`, "aria-label": col.title, children: [_jsxs("header", { className: "flex items-center justify-between px-3 py-2", children: [_jsx("h2", { className: "font-semibold", children: col.title }), _jsx(Badge, { children: items.length })] }), _jsxs("div", { className: "flex flex-1 flex-col gap-2 p-2 pt-0", children: [items.length === 0 && _jsx("p", { className: "muted p-3 text-center text-sm", children: "No vehicles" }), items.map((v) => (_jsx(VisitCard, { v: v, now: now, canDeliver: user?.role !== "BAY" }, v.id)))] })] }, col.status));
                }) })), _jsx(CheckInModal, { open: checkIn, onClose: () => setCheckIn(false) })] }));
}
function VisitCard({ v, now, canDeliver }) {
    const qc = useQueryClient();
    const nav = useNavigate();
    const [error, setError] = useState(null);
    const action = nextAction(v);
    const mins = minutesSince(v.status_changed_at, now);
    const overstay = v.flags.includes("OVERSTAY");
    const run = useMutation({
        mutationFn: async () => {
            if (!action)
                return;
            if (action.location)
                return api.post(`/visits/${v.id}/location`, { location: action.location });
            return api.post(`/visits/${v.id}/status`, { status: action.status, expected_version: v.version });
        },
        onSuccess: () => {
            setError(null);
            qc.invalidateQueries({ queryKey: ["board"] });
        },
        onError: (e) => {
            setError(e);
            qc.invalidateQueries({ queryKey: ["board"] });
        },
    });
    const showAction = action && (action.status !== "DELIVERED" || canDeliver);
    return (_jsxs("article", { className: `rounded-lg border bg-[var(--panel)] p-3 shadow-sm ${v.needs_review ? "border-red-400" : "border-[var(--border)]"}`, children: [_jsxs(Link, { to: `/visits/${v.id}`, className: "block", children: [_jsxs("div", { className: "flex items-start gap-3", children: [v.plate_crop_url ? _jsx(Media, { url: v.plate_crop_url, alt: "plate", className: "h-10 w-24 bg-black/5" }) : null, _jsxs("div", { className: "min-w-0 flex-1", children: [_jsx("div", { className: "text-lg leading-tight", children: _jsx(Plate, { visit: v }) }), _jsxs("div", { className: "muted mt-0.5 truncate text-xs", children: [v.visit_no, " \u00B7 ", label(v.vehicle_type), " \u00B7 in ", time(v.arrived_at)] })] }), _jsx("span", { className: `text-sm font-semibold whitespace-nowrap ${overstay ? "text-red-600" : "muted"}`, title: "Time in this stage", children: duration(mins) })] }), _jsxs("div", { className: "mt-2 flex flex-wrap items-center gap-1 text-xs", children: [v.status === "WASH_STARTED" && _jsx(LocationBadge, { location: v.location }), v.customer ? _jsx("span", { className: "truncate", children: v.customer.name || "Customer" }) : null, v.bill && _jsx(Badge, { tone: v.bill.status === "PAID" ? "green" : "amber", children: v.bill.status === "PAID" ? "Paid" : `Bill ${rupees(v.bill.total_paise)}` }), _jsx(Flags, { flags: v.flags, hide: ["MERGED"] })] })] }), showAction && (_jsxs(Button, { className: "mt-3 w-full", size: "lg", variant: action.status === "DELIVERED" ? "success" : "primary", loading: run.isPending, onClick: () => run.mutate(), children: [action.label, " ", _jsx(ArrowRight, { className: "h-4 w-4" })] })), error ? (_jsxs("div", { className: "mt-2", children: [_jsx(ErrorBox, { error: error }), v.status === "READY_FOR_PICKUP" && (_jsx(Button, { size: "sm", className: "mt-2", onClick: () => nav(`/visits/${v.id}#bill`), children: "Open visit to bill" }))] })) : null] }));
}
export function CheckInModal({ open, onClose }) {
    const qc = useQueryClient();
    const nav = useNavigate();
    const [plate, setPlate] = useState("");
    const [type, setType] = useState("CAR");
    const [notes, setNotes] = useState("");
    const create = useMutation({
        mutationFn: () => api.post("/visits", { plate: plate.trim() || null, vehicle_type: type, notes: notes.trim() || null }),
        onSuccess: (v) => {
            qc.invalidateQueries({ queryKey: ["board"] });
            setPlate("");
            setNotes("");
            onClose();
            if (v.needs_review || !v.customer_id)
                nav(`/visits/${v.id}`);
        },
    });
    const submit = (e) => {
        e.preventDefault();
        create.mutate();
    };
    return (_jsx(Modal, { open: open, onClose: onClose, title: "Manual check-in", children: _jsxs("form", { onSubmit: submit, className: "flex flex-col gap-4", children: [_jsx(Notice, { tone: "blue", children: "Use when the entrance camera missed the vehicle or AI recognition is switched off. Leave the plate empty if it cannot be read \u2014 the visit will be marked for review instead of guessing." }), _jsx(Field, { label: "Number plate (optional)", children: _jsx(PlateInput, { value: plate, onChange: setPlate, autoFocus: true }) }), _jsx(Field, { label: "Vehicle type", children: _jsx(VehicleTypeSelect, { value: type, onChange: setType }) }), _jsx(Field, { label: "Notes", children: _jsx(Textarea, { value: notes, onChange: (e) => setNotes(e.target.value), maxLength: 2000, placeholder: "e.g. interior cleaning requested" }) }), _jsx(ErrorBox, { error: create.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", onClick: onClose, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", size: "lg", loading: create.isPending, children: "Check in" })] })] }) }));
}
