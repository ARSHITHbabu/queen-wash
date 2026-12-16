import { jsx as _jsx, jsxs as _jsxs, Fragment as _Fragment } from "react/jsx-runtime";
/** Customers: search, walk-in registration, detail with consent ledger and DPDP actions. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Car, Download, Pencil, Plus, Search, ShieldOff, UserPlus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api } from "../api/client";
import { ConsentNotice, PlateInput, VehicleTypeSelect } from "../components/domain";
import { Badge, Button, Card, Checkbox, Empty, ErrorBox, Field, Input, Modal, Notice, PageHeader, Pager, Select, Spinner, Table, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { date, dateTime, label, rupees } from "../lib/format";
import { VehicleFormModal } from "./Vehicles";
import { ReasonModal, VisitTable, linkCls, useDebounced } from "./Visits";
const LIMIT = 50;
const INACTIVE_OPTIONS = [30, 60, 90, 180, 365];
const COUNTER_METHODS = ["COUNTER_VERBAL", "COUNTER_WRITTEN"];
const CONSENT_TEXT = "Customer agrees to receive WhatsApp updates (wash status and receipts)";
function invalidateCustomerData(qc) {
    ["customers", "customer", "vehicles", "vehicle", "visits"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
}
export function ConsentBadge({ c }) {
    if (c.anonymised)
        return _jsx(Badge, { tone: "gray", children: "Anonymised" });
    if (c.whatsapp_consent)
        return _jsx(Badge, { tone: "green", children: "WhatsApp: yes" });
    return c.opted_out_at ? _jsx(Badge, { tone: "red", children: "Opted out" }) : _jsx(Badge, { tone: "gray", children: "WhatsApp: no" });
}
const phoneProps = { type: "tel", inputMode: "tel", autoComplete: "off", maxLength: 20, placeholder: "98470 12345" };
// ----------------------------------------------------------------------------- list
export default function Customers() {
    const [text, setText] = useState("");
    const q = useDebounced(text.trim());
    const [inactive, setInactive] = useState("");
    const [offset, setOffset] = useState(0);
    const [modal, setModal] = useState(null);
    const params = { q: q || undefined, inactive_days: inactive || undefined, limit: LIMIT, offset };
    const list = useQuery({
        queryKey: ["customers", "list", params],
        queryFn: () => api.get("/customers", params),
        placeholderData: keepPreviousData,
    });
    const items = list.data?.items ?? [];
    return (_jsxs("div", { children: [_jsx(PageHeader, { title: "Customers", sub: list.data ? `${list.data.total} customer${list.data.total === 1 ? "" : "s"}${inactive ? ` inactive for ${inactive}+ days` : ""}` : undefined, actions: _jsxs(_Fragment, { children: [_jsxs(Button, { onClick: () => setModal("new"), children: [_jsx(Plus, { className: "h-4 w-4" }), " New customer"] }), _jsxs(Button, { variant: "primary", onClick: () => setModal("walkin"), children: [_jsx(UserPlus, { className: "h-4 w-4" }), " Register walk-in"] })] }) }), _jsx(Card, { className: "mb-4", children: _jsxs("div", { className: "grid gap-3 sm:grid-cols-[1fr_14rem]", children: [_jsx(Field, { label: "Search", children: _jsxs("div", { className: "relative", children: [_jsx(Search, { className: "muted pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2" }), _jsx(Input, { className: "w-full pl-9", type: "search", value: text, onChange: (e) => {
                                            setText(e.target.value);
                                            setOffset(0);
                                        }, placeholder: "Name, phone or plate", autoFocus: true })] }) }), _jsx(Field, { label: "Inactive for", children: _jsxs(Select, { value: inactive, onChange: (e) => {
                                    setInactive(e.target.value);
                                    setOffset(0);
                                }, children: [_jsx("option", { value: "", children: "Any activity" }), INACTIVE_OPTIONS.map((d) => (_jsxs("option", { value: d, children: [d, "+ days"] }, d)))] }) })] }) }), _jsx(ErrorBox, { error: list.error, className: "mb-4" }), _jsx(Card, { padded: false, children: list.isPending ? (_jsx(Spinner, {})) : (_jsxs(_Fragment, { children: [_jsx(Table, { head: ["Customer", "Phone", "Vehicles", "Visits", "Last visit", "Total spend", "WhatsApp"], empty: !items.length, children: items.map((c) => (_jsxs("tr", { children: [_jsx("td", { children: _jsx(Link, { className: linkCls, to: `/customers/${c.id}`, children: c.name || "Unnamed" }) }), _jsx("td", { className: "whitespace-nowrap", children: c.phone ?? "—" }), _jsx("td", { children: c.plates?.length ? _jsx("span", { className: "plate text-xs", children: c.plates.join(", ") }) : _jsx("span", { className: "muted", children: "\u2014" }) }), _jsx("td", { children: c.visit_count ?? "—" }), _jsx("td", { className: "whitespace-nowrap", children: date(c.last_visit_at) }), _jsx("td", { className: "whitespace-nowrap", children: rupees(c.total_spend_paise) }), _jsx("td", { children: _jsx(ConsentBadge, { c: c }) })] }, c.id))) }), _jsx(Pager, { total: list.data?.total ?? 0, limit: LIMIT, offset: offset, onChange: setOffset })] })) }), modal === "new" && _jsx(NewCustomerModal, { onClose: () => setModal(null) }), modal === "walkin" && _jsx(WalkInModal, { onClose: () => setModal(null) })] }));
}
function NewCustomerModal({ onClose }) {
    const qc = useQueryClient();
    const nav = useNavigate();
    const [f, setF] = useState({ phone: "", name: "", consent: false, notes: "" });
    const create = useMutation({
        mutationFn: () => api.post("/customers", { phone: f.phone.trim(), name: f.name.trim() || null, whatsapp_consent: f.consent, notes: f.notes.trim() || null }),
        onSuccess: (c) => {
            invalidateCustomerData(qc);
            onClose();
            nav(`/customers/${c.id}`);
        },
    });
    return (_jsx(Modal, { open: true, onClose: onClose, title: "New customer", children: _jsxs("form", { className: "flex flex-col gap-3", onSubmit: (e) => {
                e.preventDefault();
                create.mutate();
            }, children: [_jsxs("div", { className: "grid gap-3 sm:grid-cols-2", children: [_jsx(Field, { label: "Phone", children: _jsx(Input, { ...phoneProps, value: f.phone, onChange: (e) => setF({ ...f, phone: e.target.value }), required: true, autoFocus: true }) }), _jsx(Field, { label: "Name", children: _jsx(Input, { value: f.name, onChange: (e) => setF({ ...f, name: e.target.value }), maxLength: 120 }) })] }), _jsx(ConsentNotice, {}), _jsx(Checkbox, { label: CONSENT_TEXT, checked: f.consent, onChange: (consent) => setF({ ...f, consent }) }), _jsx(Field, { label: "Notes", children: _jsx(Textarea, { value: f.notes, onChange: (e) => setF({ ...f, notes: e.target.value }), maxLength: 2000 }) }), _jsx(ErrorBox, { error: create.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", onClick: onClose, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", size: "lg", loading: create.isPending, disabled: !f.phone.trim(), children: "Create customer" })] })] }) }));
}
/** Customer + vehicle in one screen; field order follows the counter conversation (plate first). */
export function WalkInModal({ onClose, initialPlate = "" }) {
    const qc = useQueryClient();
    const nav = useNavigate();
    const [f, setF] = useState({ plate: initialPlate, vehicle_type: "CAR", phone: "", name: "", consent: false, make: "", model: "", colour: "" });
    const set = (p) => setF((x) => ({ ...x, ...p }));
    const reg = useMutation({
        mutationFn: () => api.post("/registrations", {
            plate: f.plate.trim(),
            vehicle_type: f.vehicle_type,
            phone: f.phone.trim(),
            name: f.name.trim() || null,
            whatsapp_consent: f.consent,
            make: f.make.trim() || null,
            model: f.model.trim() || null,
            colour: f.colour.trim() || null,
        }),
        onSuccess: (r) => {
            invalidateCustomerData(qc);
            onClose();
            nav(`/customers/${r.customer.id}`);
        },
    });
    return (_jsx(Modal, { open: true, onClose: onClose, title: "Register walk-in", wide: true, children: _jsxs("form", { className: "flex flex-col gap-3", onSubmit: (e) => {
                e.preventDefault();
                reg.mutate();
            }, children: [_jsxs("div", { className: "grid gap-3 md:grid-cols-2", children: [_jsx(Field, { label: "Plate", children: _jsx(PlateInput, { value: f.plate, onChange: (plate) => set({ plate }), autoFocus: true, required: true }) }), _jsx(Field, { label: "Vehicle type", children: _jsx(VehicleTypeSelect, { value: f.vehicle_type, onChange: (vehicle_type) => set({ vehicle_type }) }) }), _jsx(Field, { label: "Phone", hint: "An existing customer with this phone is reused.", children: _jsx(Input, { ...phoneProps, value: f.phone, onChange: (e) => set({ phone: e.target.value }), required: true }) }), _jsx(Field, { label: "Name", children: _jsx(Input, { value: f.name, onChange: (e) => set({ name: e.target.value }), maxLength: 120 }) })] }), _jsx(ConsentNotice, {}), _jsx(Checkbox, { label: CONSENT_TEXT, checked: f.consent, onChange: (consent) => set({ consent }) }), _jsxs("div", { className: "grid gap-3 sm:grid-cols-3", children: [_jsx(Field, { label: "Make (optional)", children: _jsx(Input, { value: f.make, onChange: (e) => set({ make: e.target.value }), maxLength: 60 }) }), _jsx(Field, { label: "Model (optional)", children: _jsx(Input, { value: f.model, onChange: (e) => set({ model: e.target.value }), maxLength: 60 }) }), _jsx(Field, { label: "Colour (optional)", children: _jsx(Input, { value: f.colour, onChange: (e) => set({ colour: e.target.value }), maxLength: 30 }) })] }), _jsx(ErrorBox, { error: reg.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", onClick: onClose, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", size: "lg", loading: reg.isPending, disabled: f.plate.trim().length < 2 || !f.phone.trim(), children: "Register" })] })] }) }));
}
// ----------------------------------------------------------------------------- detail
export function CustomerPage() {
    const id = Number(useParams().id);
    const { can } = useAuth();
    const owner = can("OWNER");
    const qc = useQueryClient();
    const nav = useNavigate();
    const [modal, setModal] = useState(null);
    const [visitOffset, setVisitOffset] = useState(0);
    const [exportErr, setExportErr] = useState(null);
    const [exporting, setExporting] = useState(false);
    const detail = useQuery({ queryKey: ["customer", id], queryFn: () => api.get(`/customers/${id}`), enabled: Number.isFinite(id) });
    // Separate query so visit changes refresh live (visit.* invalidates ["visits"]).
    const visits = useQuery({
        queryKey: ["visits", "customer", id, visitOffset],
        queryFn: () => api.get("/visits", { customer_id: id, limit: 20, offset: visitOffset }),
        enabled: Number.isFinite(id),
        placeholderData: keepPreviousData,
    });
    const anonymise = useMutation({
        mutationFn: (reason) => api.post(`/customers/${id}/anonymise`, { reason }),
        onSuccess: () => {
            invalidateCustomerData(qc);
            setModal(null);
        },
    });
    async function exportData() {
        setExporting(true);
        setExportErr(null);
        try {
            const data = await api.get(`/customers/${id}/export`);
            const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
            const a = document.createElement("a");
            a.href = url;
            a.download = `customer-${id}-export.json`;
            a.click();
            URL.revokeObjectURL(url);
        }
        catch (e) {
            setExportErr(e);
        }
        finally {
            setExporting(false);
        }
    }
    if (detail.isPending)
        return _jsx(Spinner, {});
    if (detail.error)
        return _jsx(ErrorBox, { error: detail.error });
    const c = detail.data;
    const locked = c.anonymised;
    return (_jsxs("div", { className: "flex flex-col gap-4", children: [_jsx(PageHeader, { title: _jsxs("span", { className: "flex flex-wrap items-center gap-2", children: [c.name || "Unnamed customer", " ", _jsx(ConsentBadge, { c: c })] }), sub: _jsxs(_Fragment, { children: [_jsx(Link, { to: "/customers", className: linkCls, children: "Customers" }), " ", "\u00B7 ", c.phone ?? "—", " \u00B7 since ", date(c.created_at)] }), actions: _jsxs(_Fragment, { children: [!locked && (_jsxs(Button, { onClick: () => setModal("edit"), children: [_jsx(Pencil, { className: "h-4 w-4" }), " Edit"] })), _jsxs(Button, { onClick: () => nav(`/notifications?customer_id=${c.id}`), children: [_jsx(Bell, { className: "h-4 w-4" }), " Messages"] }), owner && (_jsxs(Button, { onClick: exportData, loading: exporting, title: "Download all data held about this customer (audited)", children: [_jsx(Download, { className: "h-4 w-4" }), " Export data"] })), owner && !locked && (_jsxs(Button, { variant: "danger", onClick: () => setModal("anonymise"), children: [_jsx(ShieldOff, { className: "h-4 w-4" }), " Anonymise"] }))] }) }), _jsx(ErrorBox, { error: exportErr }), locked && _jsx(Notice, { tone: "blue", children: "This customer has been anonymised. Name and phone were removed; visit and bill totals are kept for accounting." }), _jsxs("div", { className: "grid gap-4 lg:grid-cols-2", children: [_jsx(Card, { title: "Details", children: _jsxs("dl", { className: "grid grid-cols-[7rem_1fr] gap-x-3 gap-y-2 text-sm", children: [_jsx("dt", { className: "muted", children: "Name" }), _jsx("dd", { children: c.name || "—" }), _jsx("dt", { className: "muted", children: "Phone" }), _jsx("dd", { children: c.phone ?? "—" }), _jsx("dt", { className: "muted", children: "Visits" }), _jsx("dd", { children: c.visit_count }), _jsx("dt", { className: "muted", children: "Customer since" }), _jsx("dd", { children: date(c.created_at) }), _jsx("dt", { className: "muted", children: "Notes" }), _jsx("dd", { className: "whitespace-pre-wrap", children: c.notes || "—" })] }) }), _jsxs(Card, { title: "WhatsApp consent", actions: !locked && (_jsx(Button, { size: "sm", variant: c.whatsapp_consent ? "secondary" : "primary", onClick: () => setModal("consent"), children: c.whatsapp_consent ? "Withdraw consent" : "Record consent" })), children: [_jsxs("div", { className: "mb-3 flex flex-wrap items-center gap-2 text-sm", children: [_jsx(ConsentBadge, { c: c }), c.whatsapp_consent && _jsxs("span", { className: "muted", children: ["since ", dateTime(c.consent_at)] }), !c.whatsapp_consent && c.opted_out_at && _jsxs("span", { className: "muted", children: ["opted out ", dateTime(c.opted_out_at)] })] }), c.consent_history.length ? (_jsx("ul", { className: "flex flex-col gap-1 text-sm", children: c.consent_history.map((r) => (_jsxs("li", { className: "flex flex-wrap items-center gap-2 rounded-lg bg-[var(--panel-2)] px-2 py-1.5", children: [_jsx(Badge, { tone: r.action === "GRANT" ? "green" : "red", children: label(r.action) }), _jsx("span", { children: label(r.method) }), _jsx("span", { className: "muted text-xs", children: label(r.purpose) }), r.notice_version && _jsxs("span", { className: "muted text-xs", children: ["notice v", r.notice_version] }), _jsx("span", { className: "muted ml-auto text-xs", children: dateTime(r.created_at) })] }, r.id))) })) : (_jsx("p", { className: "muted text-sm", children: "No consent records." }))] })] }), _jsx(Card, { title: `Vehicles (${c.vehicles.length})`, actions: !locked && (_jsxs(Button, { size: "sm", onClick: () => setModal("vehicle"), children: [_jsx(Car, { className: "h-4 w-4" }), " Add vehicle"] })), padded: false, children: c.vehicles.length ? (_jsx(Table, { head: ["Plate", "Type", "Vehicle", "Registered"], children: c.vehicles.map((v) => (_jsxs("tr", { children: [_jsx("td", { children: _jsx(Link, { to: `/vehicles/${v.id}`, className: "plate hover:underline", children: v.plate_display }) }), _jsx("td", { children: label(v.vehicle_type) }), _jsx("td", { children: [v.colour, v.make, v.model].filter(Boolean).join(" ") || "—" }), _jsx("td", { className: "whitespace-nowrap", children: date(v.created_at) })] }, v.id))) })) : (_jsx(Empty, { children: "No vehicles linked." })) }), _jsxs(Card, { title: `Visits${visits.data ? ` (${visits.data.total})` : ""}`, padded: false, children: [_jsx(ErrorBox, { error: visits.error, className: "m-3" }), visits.isPending ? (_jsx(Spinner, {})) : (_jsxs(_Fragment, { children: [_jsx(VisitTable, { visits: visits.data?.items ?? [], showCustomer: false }), _jsx(Pager, { total: visits.data?.total ?? 0, limit: 20, offset: visitOffset, onChange: setVisitOffset })] }))] }), modal === "edit" && _jsx(EditCustomerModal, { customer: c, onClose: () => setModal(null) }), modal === "consent" && _jsx(ConsentModal, { customer: c, onClose: () => setModal(null) }), _jsx(VehicleFormModal, { open: modal === "vehicle", onClose: () => setModal(null), customerId: c.id }), _jsx(AnonymiseModal, { open: modal === "anonymise", onClose: () => {
                    anonymise.reset();
                    setModal(null);
                }, onConfirm: (r) => anonymise.mutate(r), pending: anonymise.isPending, error: anonymise.error, name: c.name })] }));
}
function AnonymiseModal(props) {
    const [sure, setSure] = useState(false);
    return (_jsxs(ReasonModal, { open: props.open, onClose: () => {
            setSure(false);
            props.onClose();
        }, title: "Anonymise customer", confirmLabel: "Anonymise permanently", onConfirm: props.onConfirm, pending: props.pending, error: props.error, confirmDisabled: !sure, children: [_jsxs(Notice, { children: ["This permanently removes the name, phone and notes of ", _jsx("strong", { children: props.name || "this customer" }), ", unlinks their vehicles, withdraws WhatsApp consent (queued messages are cancelled) and erases message contents. Visit and bill totals are kept. This cannot be undone."] }), _jsx(Checkbox, { label: "I understand this cannot be undone", checked: sure, onChange: setSure })] }));
}
function EditCustomerModal({ customer, onClose }) {
    const qc = useQueryClient();
    const [f, setF] = useState({ name: customer.name ?? "", phone: customer.phone ?? "", notes: customer.notes ?? "" });
    const save = useMutation({
        mutationFn: () => {
            const body = { name: f.name.trim() || null, notes: f.notes.trim() || null };
            if (f.phone.trim() !== (customer.phone ?? ""))
                body.phone = f.phone.trim();
            return api.patch(`/customers/${customer.id}`, body);
        },
        onSuccess: () => {
            invalidateCustomerData(qc);
            onClose();
        },
    });
    return (_jsx(Modal, { open: true, onClose: onClose, title: "Edit customer", children: _jsxs("form", { className: "flex flex-col gap-3", onSubmit: (e) => {
                e.preventDefault();
                save.mutate();
            }, children: [_jsxs("div", { className: "grid gap-3 sm:grid-cols-2", children: [_jsx(Field, { label: "Name", children: _jsx(Input, { value: f.name, onChange: (e) => setF({ ...f, name: e.target.value }), maxLength: 120, autoFocus: true }) }), _jsx(Field, { label: "Phone", children: _jsx(Input, { ...phoneProps, value: f.phone, onChange: (e) => setF({ ...f, phone: e.target.value }), required: true }) })] }), _jsx(Field, { label: "Notes", children: _jsx(Textarea, { value: f.notes, onChange: (e) => setF({ ...f, notes: e.target.value }), maxLength: 2000 }) }), _jsx(ErrorBox, { error: save.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", onClick: onClose, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", loading: save.isPending, disabled: !f.phone.trim(), children: "Save" })] })] }) }));
}
/** Grant (reason optional) or withdraw (reason required, confirmed) WhatsApp consent. */
function ConsentModal({ customer, onClose }) {
    const qc = useQueryClient();
    const granting = !customer.whatsapp_consent;
    const [method, setMethod] = useState(COUNTER_METHODS[0]);
    const save = useMutation({
        mutationFn: (reason) => api.post(`/customers/${customer.id}/consent`, { granted: granting, method, reason: reason || null }),
        onSuccess: () => {
            invalidateCustomerData(qc);
            qc.invalidateQueries({ queryKey: ["notifications"] });
            onClose();
        },
    });
    return (_jsxs(ReasonModal, { open: true, onClose: onClose, title: granting ? "Record WhatsApp consent" : "Withdraw WhatsApp consent", confirmLabel: granting ? "Record consent" : "Withdraw consent", variant: granting ? "primary" : "danger", reasonRequired: !granting, onConfirm: (r) => save.mutate(r), pending: save.isPending, error: save.error, children: [granting && _jsx(ConsentNotice, {}), _jsx(Notice, { tone: granting ? "blue" : "amber", children: granting
                    ? "Confirm the customer has agreed to receive WhatsApp updates about their vehicle and receipts."
                    : "The customer will stop receiving WhatsApp messages. Any queued messages are cancelled." }), _jsx(Field, { label: "How was this recorded?", children: _jsx(Select, { value: method, onChange: (e) => setMethod(e.target.value), children: COUNTER_METHODS.map((m) => (_jsx("option", { value: m, children: label(m) }, m))) }) })] }));
}
