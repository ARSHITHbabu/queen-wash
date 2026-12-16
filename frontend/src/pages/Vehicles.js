import { jsx as _jsx, jsxs as _jsxs, Fragment as _Fragment } from "react/jsx-runtime";
/** Vehicle register: search, detail, edit, ownership transfer. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeftRight, Pencil, Plus, Search } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api } from "../api/client";
import { VEHICLE_TYPES } from "../api/types";
import { PlateInput, VehicleTypeSelect } from "../components/domain";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, Notice, PageHeader, Pager, Select, Spinner, Table, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { date, dateTime, label } from "../lib/format";
import { ReasonModal, VisitTable, linkCls, useDebounced } from "./Visits";
const PLATE_COLOURS = ["WHITE", "YELLOW", "GREEN", "BLACK"];
const LIMIT = 50;
const desc = (v) => [v.colour, v.make, v.model].filter(Boolean).join(" ") || "—";
// ----------------------------------------------------------------------------- shared widgets
/** Search-and-pick a customer (name, phone or plate). */
export function CustomerPicker({ value, onChange, excludeId }) {
    const [text, setText] = useState("");
    const q = useDebounced(text.trim());
    const res = useQuery({
        queryKey: ["customers", "picker", q],
        queryFn: () => api.get("/customers", { q, limit: 8 }),
        enabled: q.length >= 2 && !value,
    });
    if (value)
        return (_jsxs("div", { className: "flex items-center justify-between gap-2 rounded-lg border border-[var(--border)] p-2 text-sm", children: [_jsxs("span", { children: [_jsx("span", { className: "font-medium", children: value.name || "Unnamed" }), " ", _jsx("span", { className: "muted", children: value.phone ?? "—" })] }), _jsx(Button, { size: "sm", variant: "ghost", type: "button", onClick: () => onChange(null), children: "Change" })] }));
    const items = (res.data?.items ?? []).filter((c) => c.id !== excludeId);
    return (_jsxs("div", { className: "flex flex-col gap-1", children: [_jsx(Input, { value: text, onChange: (e) => setText(e.target.value), placeholder: "Search name, phone or plate", type: "search", autoComplete: "off" }), res.isFetching && _jsx("span", { className: "muted text-xs", children: "Searching\u2026" }), _jsx(ErrorBox, { error: res.error }), q.length >= 2 && res.data && (_jsxs("ul", { className: "max-h-56 overflow-y-auto rounded-lg border border-[var(--border)]", children: [items.length === 0 && _jsx("li", { className: "muted p-2 text-sm", children: "No matching customers." }), items.map((c) => (_jsx("li", { children: _jsxs("button", { type: "button", className: "flex min-h-10 w-full flex-col items-start px-3 py-2 text-left text-sm hover:bg-[var(--panel-2)]", onClick: () => onChange(c), children: [_jsx("span", { className: "font-medium", children: c.name || "Unnamed" }), _jsxs("span", { className: "muted text-xs", children: [c.phone ?? "—", c.plates?.length ? ` · ${c.plates.join(", ")}` : ""] })] }) }, c.id)))] }))] }));
}
const formFrom = (v) => ({
    plate: v?.plate_display ?? "",
    vehicle_type: v?.vehicle_type ?? "CAR",
    make: v?.make ?? "",
    model: v?.model ?? "",
    colour: v?.colour ?? "",
    plate_colour: v?.plate_colour ?? "",
    notes: v?.notes ?? "",
});
/** Register a new vehicle (optionally for a fixed customer) or edit an existing one. */
export function VehicleFormModal({ open, onClose, vehicle, customerId }) {
    return open ? _jsx(VehicleFormBody, { onClose: onClose, vehicle: vehicle, customerId: customerId }) : null;
}
function VehicleFormBody({ onClose, vehicle, customerId }) {
    const qc = useQueryClient();
    const nav = useNavigate();
    const [f, setF] = useState(() => formFrom(vehicle));
    const [owner, setOwner] = useState(null);
    const set = (p) => setF((x) => ({ ...x, ...p }));
    const opt = (s) => s.trim() || null;
    const save = useMutation({
        mutationFn: () => {
            const body = { plate: f.plate.trim(), vehicle_type: f.vehicle_type, make: opt(f.make), model: opt(f.model), colour: opt(f.colour), plate_colour: opt(f.plate_colour) };
            return vehicle
                ? api.patch(`/vehicles/${vehicle.id}`, { ...body, notes: opt(f.notes) })
                : api.post("/vehicles", { ...body, customer_id: customerId ?? owner?.id ?? null });
        },
        onSuccess: (v) => {
            qc.invalidateQueries({ queryKey: ["vehicles"] });
            qc.invalidateQueries({ queryKey: ["vehicle"] });
            qc.invalidateQueries({ queryKey: ["customers"] });
            qc.invalidateQueries({ queryKey: ["customer"] });
            onClose();
            if (!vehicle && !customerId)
                nav(`/vehicles/${v.id}`);
        },
    });
    return (_jsx(Modal, { open: true, onClose: onClose, title: vehicle ? "Edit vehicle" : "Register vehicle", children: _jsxs("form", { className: "flex flex-col gap-3", onSubmit: (e) => {
                e.preventDefault();
                save.mutate();
            }, children: [_jsxs("div", { className: "grid gap-3 sm:grid-cols-2", children: [_jsx(Field, { label: "Plate", children: _jsx(PlateInput, { value: f.plate, onChange: (plate) => set({ plate }), autoFocus: true, required: true }) }), _jsx(Field, { label: "Vehicle type", children: _jsx(VehicleTypeSelect, { value: f.vehicle_type, onChange: (vehicle_type) => set({ vehicle_type }) }) }), _jsx(Field, { label: "Make", children: _jsx(Input, { value: f.make, onChange: (e) => set({ make: e.target.value }), maxLength: 60, placeholder: "Maruti" }) }), _jsx(Field, { label: "Model", children: _jsx(Input, { value: f.model, onChange: (e) => set({ model: e.target.value }), maxLength: 60, placeholder: "Swift" }) }), _jsx(Field, { label: "Colour", children: _jsx(Input, { value: f.colour, onChange: (e) => set({ colour: e.target.value }), maxLength: 30 }) }), _jsx(Field, { label: "Plate colour", children: _jsxs(Select, { value: f.plate_colour, onChange: (e) => set({ plate_colour: e.target.value }), children: [_jsx("option", { value: "", children: "\u2014" }), PLATE_COLOURS.map((c) => (_jsx("option", { value: c, children: label(c) }, c)))] }) })] }), vehicle && (_jsx(Field, { label: "Notes", children: _jsx(Textarea, { value: f.notes, onChange: (e) => set({ notes: e.target.value }), maxLength: 2000 }) })), !vehicle && !customerId && (_jsx(Field, { label: "Owner (optional)", hint: "Leave empty to register the plate without a customer.", children: _jsx(CustomerPicker, { value: owner, onChange: setOwner }) })), _jsx(ErrorBox, { error: save.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", onClick: onClose, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", size: "lg", loading: save.isPending, disabled: f.plate.trim().length < 2, children: vehicle ? "Save" : "Register" })] })] }) }));
}
// ----------------------------------------------------------------------------- list
export default function Vehicles() {
    const { can } = useAuth();
    const staff = can("OWNER", "COUNTER");
    const [text, setText] = useState("");
    const q = useDebounced(text.trim());
    const [type, setType] = useState("");
    const [offset, setOffset] = useState(0);
    const [adding, setAdding] = useState(false);
    const params = { q: q || undefined, vehicle_type: type || undefined, limit: LIMIT, offset };
    const list = useQuery({
        queryKey: ["vehicles", "list", params],
        queryFn: () => api.get("/vehicles", params),
        placeholderData: keepPreviousData,
    });
    const items = list.data?.items ?? [];
    return (_jsxs("div", { children: [_jsx(PageHeader, { title: "Vehicles", sub: list.data ? `${list.data.total} registered vehicle${list.data.total === 1 ? "" : "s"}` : undefined, actions: staff && (_jsxs(Button, { variant: "primary", onClick: () => setAdding(true), children: [_jsx(Plus, { className: "h-4 w-4" }), " Register vehicle"] })) }), _jsx(Card, { className: "mb-4", children: _jsxs("div", { className: "grid gap-3 sm:grid-cols-[1fr_12rem]", children: [_jsx(Field, { label: "Search", children: _jsxs("div", { className: "relative", children: [_jsx(Search, { className: "muted pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2" }), _jsx(Input, { className: "w-full pl-9", type: "search", value: text, onChange: (e) => {
                                            setText(e.target.value);
                                            setOffset(0);
                                        }, placeholder: "Plate, owner name or phone" })] }) }), _jsx(Field, { label: "Vehicle type", children: _jsxs(Select, { value: type, onChange: (e) => {
                                    setType(e.target.value);
                                    setOffset(0);
                                }, children: [_jsx("option", { value: "", children: "All types" }), VEHICLE_TYPES.map((t) => (_jsx("option", { value: t, children: label(t) }, t)))] }) })] }) }), _jsx(ErrorBox, { error: list.error, className: "mb-4" }), _jsx(Card, { padded: false, children: list.isPending ? (_jsx(Spinner, {})) : (_jsxs(_Fragment, { children: [_jsx(Table, { head: ["Plate", "Type", "Vehicle", "Owner", "Registered"], empty: !items.length, children: items.map((v) => (_jsxs("tr", { children: [_jsx("td", { className: "whitespace-nowrap", children: _jsx(Link, { to: `/vehicles/${v.id}`, className: "plate hover:underline", children: v.plate_display }) }), _jsx("td", { children: label(v.vehicle_type) }), _jsx("td", { children: desc(v) }), _jsx("td", { children: _jsx(OwnerCell, { owner: v.customer, staff: staff }) }), _jsx("td", { className: "whitespace-nowrap", children: date(v.created_at) })] }, v.id))) }), _jsx(Pager, { total: list.data?.total ?? 0, limit: LIMIT, offset: offset, onChange: setOffset })] })) }), _jsx(VehicleFormModal, { open: adding, onClose: () => setAdding(false) })] }));
}
function OwnerCell({ owner, staff }) {
    if (!owner)
        return _jsx("span", { className: "muted", children: "\u2014" });
    return (_jsxs("div", { className: "flex flex-col", children: [staff ? (_jsx(Link, { className: linkCls, to: `/customers/${owner.id}`, children: owner.name || "Unnamed" })) : (_jsx("span", { children: owner.name || "Unnamed" })), _jsx("span", { className: "muted text-xs", children: owner.phone ?? "—" })] }));
}
// ----------------------------------------------------------------------------- detail
export function VehiclePage() {
    const id = Number(useParams().id);
    const { can } = useAuth();
    const staff = can("OWNER", "COUNTER");
    const [editing, setEditing] = useState(false);
    const [transferring, setTransferring] = useState(false);
    const [visitOffset, setVisitOffset] = useState(0);
    const detail = useQuery({ queryKey: ["vehicle", id], queryFn: () => api.get(`/vehicles/${id}`), enabled: Number.isFinite(id) });
    // Separate query so visit changes refresh live (visit.* invalidates ["visits"]).
    const visits = useQuery({
        queryKey: ["visits", "vehicle", id, visitOffset],
        queryFn: () => api.get("/visits", { vehicle_id: id, limit: 20, offset: visitOffset }),
        enabled: Number.isFinite(id),
        placeholderData: keepPreviousData,
    });
    if (detail.isPending)
        return _jsx(Spinner, {});
    if (detail.error)
        return _jsx(ErrorBox, { error: detail.error });
    const v = detail.data;
    return (_jsxs("div", { className: "flex flex-col gap-4", children: [_jsx(PageHeader, { title: _jsx("span", { className: "plate text-2xl", children: v.plate_display }), sub: _jsxs(_Fragment, { children: [_jsx(Link, { to: "/vehicles", className: linkCls, children: "Vehicles" }), " ", "\u00B7 ", label(v.vehicle_type), " \u00B7 registered ", date(v.created_at)] }), actions: staff && (_jsxs(_Fragment, { children: [_jsxs(Button, { onClick: () => setEditing(true), children: [_jsx(Pencil, { className: "h-4 w-4" }), " Edit"] }), _jsxs(Button, { onClick: () => setTransferring(true), children: [_jsx(ArrowLeftRight, { className: "h-4 w-4" }), " Transfer owner"] })] })) }), _jsxs("div", { className: "grid gap-4 lg:grid-cols-2", children: [_jsx(Card, { title: "Vehicle", children: _jsxs("dl", { className: "grid grid-cols-[8rem_1fr] gap-x-3 gap-y-2 text-sm", children: [_jsx("dt", { className: "muted", children: "Plate" }), _jsx("dd", { className: "plate", children: v.plate_display }), _jsx("dt", { className: "muted", children: "Plate format" }), _jsx("dd", { children: label(v.plate_format) }), _jsx("dt", { className: "muted", children: "Plate colour" }), _jsx("dd", { children: label(v.plate_colour) }), _jsx("dt", { className: "muted", children: "Type" }), _jsx("dd", { children: label(v.vehicle_type) }), _jsx("dt", { className: "muted", children: "Make / model" }), _jsx("dd", { children: [v.make, v.model].filter(Boolean).join(" ") || "—" }), _jsx("dt", { className: "muted", children: "Colour" }), _jsx("dd", { children: v.colour || "—" }), _jsx("dt", { className: "muted", children: "Visits" }), _jsx("dd", { children: v.visit_count }), _jsx("dt", { className: "muted", children: "Notes" }), _jsx("dd", { className: "whitespace-pre-wrap", children: v.notes || "—" })] }) }), _jsxs(Card, { title: "Owner", children: [v.customer ? _jsx(OwnerCell, { owner: v.customer, staff: staff }) : _jsx(Empty, { children: "No owner linked to this vehicle." }), staff && (_jsxs("div", { className: "mt-4", children: [_jsx("h3", { className: "muted mb-2 text-xs font-medium uppercase", children: "Ownership history" }), v.ownership_history.length ? (_jsx("ul", { className: "flex flex-col gap-2 text-sm", children: v.ownership_history.map((o) => (_jsxs("li", { className: "rounded-lg bg-[var(--panel-2)] p-2", children: [_jsxs("div", { className: "flex flex-wrap items-center gap-2", children: [o.customer_id ? (_jsxs(Link, { className: linkCls, to: `/customers/${o.customer_id}`, children: ["Customer #", o.customer_id] })) : (_jsx("span", { className: "muted", children: "No customer" })), !o.valid_to && _jsx(Badge, { tone: "green", children: "Current" })] }), _jsxs("div", { className: "muted text-xs", children: [dateTime(o.valid_from), " \u2192 ", o.valid_to ? dateTime(o.valid_to) : "now"] }), o.reason && _jsxs("div", { className: "text-xs", children: ["Reason: ", o.reason] })] }, o.id))) })) : (_jsx("p", { className: "muted text-sm", children: "No ownership changes recorded." }))] }))] })] }), _jsxs(Card, { title: `Visits${visits.data ? ` (${visits.data.total})` : ""}`, padded: false, children: [_jsx(ErrorBox, { error: visits.error, className: "m-3" }), visits.isPending ? (_jsx(Spinner, {})) : (_jsxs(_Fragment, { children: [_jsx(VisitTable, { visits: visits.data?.items ?? [] }), _jsx(Pager, { total: visits.data?.total ?? 0, limit: 20, offset: visitOffset, onChange: setVisitOffset })] }))] }), _jsx(VehicleFormModal, { open: editing, onClose: () => setEditing(false), vehicle: v }), _jsx(TransferModal, { open: transferring, onClose: () => setTransferring(false), vehicle: v })] }));
}
function TransferModal({ open, onClose, vehicle }) {
    const qc = useQueryClient();
    const [target, setTarget] = useState(null);
    const transfer = useMutation({
        mutationFn: (reason) => api.post(`/vehicles/${vehicle.id}/transfer`, { customer_id: target.id, reason }),
        onSuccess: () => {
            ["vehicle", "vehicles", "customer", "customers"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
            setTarget(null);
            onClose();
        },
    });
    const close = () => {
        setTarget(null);
        transfer.reset();
        onClose();
    };
    return (_jsxs(ReasonModal, { open: open, onClose: close, title: _jsxs(_Fragment, { children: ["Transfer ", _jsx("span", { className: "plate", children: vehicle.plate_display })] }), confirmLabel: "Transfer vehicle", variant: "primary", onConfirm: (reason) => transfer.mutate(reason), pending: transfer.isPending, error: transfer.error, confirmDisabled: !target, children: [_jsxs(Notice, { tone: "blue", children: ["Current owner: ", _jsx("strong", { children: vehicle.customer?.name || (vehicle.customer ? "Unnamed" : "none") }), ". The change is recorded in the ownership history and audit log."] }), _jsx(Field, { label: "New owner", children: _jsx(CustomerPicker, { value: target, onChange: setTarget, excludeId: vehicle.customer_id }) })] }));
}
