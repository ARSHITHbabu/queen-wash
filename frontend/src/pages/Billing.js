import { jsx as _jsx, jsxs as _jsxs, Fragment as _Fragment } from "react/jsx-runtime";
/** Billing: bills list, price list, bill detail (edit / pay / cancel) and printable receipt. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, IndianRupee, Pencil, Plus, Printer, Search, Trash2 } from "lucide-react";
import { useState } from "react";
import { flushSync } from "react-dom";
import { Link, useParams } from "react-router";
import { api } from "../api/client";
import { VEHICLE_TYPES } from "../api/types";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, Notice, PageHeader, Pager, Select, Spinner, Table, Tabs, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { date, dateTime, label, rupees, toPaise } from "../lib/format";
import { ExportLinks, ReasonModal, linkCls, useDebounced } from "./Visits";
const LIMIT = 50;
const PAYMENT_MODES = ["CASH", "UPI", "CARD"];
const BILL_TONE = { UNPAID: "amber", PAID: "green", CANCELLED: "red" };
/** Signed money: negative amounts (discounts) render as "−₹50". */
const money = (p) => (p != null && p < 0 ? `−${rupees(-p)}` : rupees(p));
const lineAmount = (l) => l.amount_paise ?? l.quantity * l.unit_paise;
const pctFromBp = (bp) => `${(bp / 100).toLocaleString("en-IN", { maximumFractionDigits: 2 })}%`;
export const BillStatusBadge = ({ status }) => _jsx(Badge, { tone: BILL_TONE[status] ?? "gray", children: label(status) });
function usePrices() {
    return useQuery({ queryKey: ["prices"], queryFn: () => api.get("/prices"), staleTime: 60000 });
}
// ----------------------------------------------------------------------------- list page
export default function Billing() {
    const [tab, setTab] = useState("bills");
    return (_jsxs("div", { children: [_jsx(PageHeader, { title: "Billing" }), _jsx("div", { className: "mb-4", children: _jsx(Tabs, { tabs: [
                        { id: "bills", label: "Bills" },
                        { id: "prices", label: "Price list" },
                    ], value: tab, onChange: setTab }) }), tab === "bills" ? _jsx(BillsList, {}) : _jsx(PriceList, {})] }));
}
function BillsList() {
    const [text, setText] = useState("");
    const q = useDebounced(text.trim());
    const [f, setF] = useState({ status: "", mode: "", from: "", to: "" });
    const [offset, setOffset] = useState(0);
    const patch = (p) => {
        setF((x) => ({ ...x, ...p }));
        setOffset(0);
    };
    const params = { q: q || undefined, status: f.status || undefined, payment_mode: f.mode || undefined, date_from: f.from || undefined, date_to: f.to || undefined, limit: LIMIT, offset };
    const list = useQuery({ queryKey: ["bills", "list", params], queryFn: () => api.get("/bills", params), placeholderData: keepPreviousData });
    const items = list.data?.items ?? [];
    return (_jsxs(_Fragment, { children: [_jsx(Card, { className: "mb-4", title: list.data ? `${list.data.total} bill${list.data.total === 1 ? "" : "s"}` : "Bills", actions: _jsx(ExportLinks, { dataset: "bills", start: f.from, end: f.to }), children: _jsxs("div", { className: "grid gap-3 sm:grid-cols-2 lg:grid-cols-5", children: [_jsx(Field, { label: "Search", className: "sm:col-span-2 lg:col-span-1", children: _jsxs("div", { className: "relative", children: [_jsx(Search, { className: "muted pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2" }), _jsx(Input, { className: "w-full pl-9", type: "search", value: text, onChange: (e) => {
                                            setText(e.target.value);
                                            setOffset(0);
                                        }, placeholder: "Bill no or plate" })] }) }), _jsx(Field, { label: "Status", children: _jsxs(Select, { value: f.status, onChange: (e) => patch({ status: e.target.value }), children: [_jsx("option", { value: "", children: "All" }), Object.keys(BILL_TONE).map((s) => (_jsx("option", { value: s, children: label(s) }, s)))] }) }), _jsx(Field, { label: "Payment mode", children: _jsxs(Select, { value: f.mode, onChange: (e) => patch({ mode: e.target.value }), children: [_jsx("option", { value: "", children: "All" }), PAYMENT_MODES.map((m) => (_jsx("option", { value: m, children: m }, m)))] }) }), _jsx(Field, { label: "From", children: _jsx(Input, { type: "date", value: f.from, onChange: (e) => patch({ from: e.target.value }) }) }), _jsx(Field, { label: "To", children: _jsx(Input, { type: "date", value: f.to, min: f.from || undefined, onChange: (e) => patch({ to: e.target.value }) }) })] }) }), _jsx(ErrorBox, { error: list.error, className: "mb-4" }), _jsx(Card, { padded: false, children: list.isPending ? (_jsx(Spinner, {})) : (_jsxs(_Fragment, { children: [_jsx(Table, { head: ["Bill", "Date", "Plate", "Customer", "Type", "Total", "Status", "Paid by"], empty: !items.length, children: items.map((b) => (_jsxs("tr", { children: [_jsx("td", { className: "whitespace-nowrap", children: _jsx(Link, { className: linkCls, to: `/billing/${b.id}`, children: b.bill_no }) }), _jsx("td", { className: "whitespace-nowrap", children: dateTime(b.created_at) }), _jsx("td", { className: "whitespace-nowrap", children: b.plate_snapshot ? _jsx("span", { className: "plate", children: b.plate_snapshot }) : _jsx("span", { className: "muted", children: "\u2014" }) }), _jsx("td", { children: b.customer_name_snapshot || "—" }), _jsx("td", { children: label(b.vehicle_type_snapshot) }), _jsx("td", { className: "text-right whitespace-nowrap tabular-nums", children: rupees(b.total_paise) }), _jsx("td", { children: _jsx(BillStatusBadge, { status: b.status }) }), _jsx("td", { children: b.payment_mode ?? "—" })] }, b.id))) }), _jsx(Pager, { total: list.data?.total ?? 0, limit: LIMIT, offset: offset, onChange: setOffset })] })) })] }));
}
function PriceList() {
    const { can } = useAuth();
    const owner = can("OWNER");
    const prices = usePrices();
    const [editing, setEditing] = useState(null);
    if (prices.isPending)
        return _jsx(Spinner, {});
    if (prices.error)
        return _jsx(ErrorBox, { error: prices.error });
    const { current, history } = prices.data;
    return (_jsxs("div", { className: "flex flex-col gap-4", children: [!owner && _jsx(Notice, { tone: "blue", children: "Only the owner can change prices." }), _jsx(Card, { title: "Current prices", padded: false, children: _jsx(Table, { head: ["Vehicle type", "Price", "Effective from", "Note", ...(owner ? [""] : [])], children: VEHICLE_TYPES.map((t) => {
                        const e = current[t];
                        return (_jsxs("tr", { children: [_jsx("td", { className: "font-medium", children: label(t) }), _jsx("td", { className: "tabular-nums", children: e ? rupees(e.amount_paise) : _jsx("span", { className: "muted", children: "Not set" }) }), _jsx("td", { className: "whitespace-nowrap", children: dateTime(e?.effective_from) }), _jsx("td", { children: e?.note || "—" }), owner && (_jsx("td", { className: "text-right", children: _jsxs(Button, { size: "sm", onClick: () => setEditing(t), children: [_jsx(Pencil, { className: "h-4 w-4" }), " Change"] }) }))] }, t));
                    }) }) }), _jsx(Card, { title: "Price history", padded: false, children: _jsx(Table, { head: ["Effective from", "Vehicle type", "Price", "Note"], empty: !history.length, children: history.map((h) => (_jsxs("tr", { children: [_jsx("td", { className: "whitespace-nowrap", children: dateTime(h.effective_from) }), _jsx("td", { children: label(h.vehicle_type) }), _jsx("td", { className: "tabular-nums", children: rupees(h.amount_paise) }), _jsx("td", { children: h.note || "—" })] }, h.id))) }) }), editing && _jsx(PriceModal, { vehicleType: editing, current: current[editing], onClose: () => setEditing(null) })] }));
}
function PriceModal({ vehicleType, current, onClose }) {
    const qc = useQueryClient();
    const [amount, setAmount] = useState(current ? String(current.amount_paise / 100) : "");
    const [note, setNote] = useState("");
    const valid = amount.trim() !== "" && Number.isFinite(Number(amount)) && Number(amount) >= 0;
    const save = useMutation({
        mutationFn: () => api.post("/prices", { vehicle_type: vehicleType, amount_paise: toPaise(amount), note: note.trim() || null }),
        onSuccess: () => {
            qc.invalidateQueries({ queryKey: ["prices"] });
            onClose();
        },
    });
    return (_jsx(Modal, { open: true, onClose: onClose, title: `Change ${label(vehicleType).toLowerCase()} price`, children: _jsxs("form", { className: "flex flex-col gap-3", onSubmit: (e) => {
                e.preventDefault();
                if (valid)
                    save.mutate();
            }, children: [_jsxs("p", { className: "muted text-sm", children: ["Current: ", current ? rupees(current.amount_paise) : "not set", ". The new price applies to bills created from now on; existing bills are unchanged."] }), _jsx(Field, { label: "New price (\u20B9)", children: _jsx(Input, { type: "number", inputMode: "decimal", min: 0, step: "0.01", value: amount, onChange: (e) => setAmount(e.target.value), required: true, autoFocus: true }) }), _jsx(Field, { label: "Note (optional)", children: _jsx(Input, { value: note, onChange: (e) => setNote(e.target.value), maxLength: 500 }) }), _jsx(ErrorBox, { error: save.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", onClick: onClose, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", loading: save.isPending, disabled: !valid, children: "Save price" })] })] }) }));
}
// ----------------------------------------------------------------------------- bill detail
export function BillPage() {
    const id = Number(useParams().id);
    const qc = useQueryClient();
    const [editing, setEditing] = useState(false);
    const [paying, setPaying] = useState(false);
    const [cancelling, setCancelling] = useState(false);
    // Keys start with "bills" so bill.* live messages refresh them.
    const bill = useQuery({ queryKey: ["bills", "detail", id], queryFn: () => api.get(`/bills/${id}`), enabled: Number.isFinite(id) });
    const receipt = useQuery({ queryKey: ["bills", "receipt", id], queryFn: () => api.get(`/bills/${id}/receipt`), enabled: Number.isFinite(id) });
    const refresh = () => {
        qc.invalidateQueries({ queryKey: ["bills"] });
        qc.invalidateQueries({ queryKey: ["visit"] });
        qc.invalidateQueries({ queryKey: ["visits"] });
        qc.invalidateQueries({ queryKey: ["notifications"] });
    };
    const cancel = useMutation({
        mutationFn: (reason) => api.post(`/bills/${id}/cancel`, { reason }),
        onSuccess: () => {
            refresh();
            setCancelling(false);
        },
    });
    if (bill.isPending)
        return _jsx(Spinner, {});
    if (bill.error)
        return _jsx(ErrorBox, { error: bill.error });
    const b = bill.data;
    const lines = b.lines ?? [];
    const unpaid = b.status === "UNPAID";
    return (_jsxs("div", { className: "flex flex-col gap-4", children: [_jsx(PageHeader, { title: _jsxs("span", { className: "flex flex-wrap items-center gap-2", children: ["Bill ", b.bill_no, " ", _jsx(BillStatusBadge, { status: b.status })] }), sub: _jsxs(_Fragment, { children: [_jsx(Link, { to: "/billing", className: linkCls, children: "Billing" }), " ", "\u00B7", " ", _jsx(Link, { to: `/visits/${b.visit_id}`, className: linkCls, children: "Visit" }), " ", "\u00B7 created ", dateTime(b.created_at)] }), actions: _jsxs(_Fragment, { children: [unpaid && !editing && (_jsxs(Button, { onClick: () => setEditing(true), children: [_jsx(Pencil, { className: "h-4 w-4" }), " Edit lines"] })), b.status !== "CANCELLED" && (_jsxs(Button, { variant: "danger", onClick: () => setCancelling(true), children: [_jsx(Ban, { className: "h-4 w-4" }), " Cancel bill"] })), unpaid && (_jsxs(Button, { variant: "success", size: "lg", onClick: () => setPaying(true), disabled: editing, children: [_jsx(IndianRupee, { className: "h-4 w-4" }), " Take payment \u00B7 ", rupees(b.total_paise)] }))] }) }), b.status === "CANCELLED" && (_jsxs(Notice, { children: ["Cancelled", b.cancelled_at ? ` ${dateTime(b.cancelled_at)}` : "", ". Reason: ", b.cancelled_reason || "—"] })), b.status === "PAID" && (_jsxs(Notice, { tone: "green", children: ["Paid by ", b.payment_mode ?? "—", " on ", dateTime(b.paid_at), "."] })), _jsxs("div", { className: "grid gap-4 xl:grid-cols-[1fr_24rem]", children: [_jsxs("div", { className: "flex flex-col gap-4", children: [editing ? (_jsx(LineEditor, { bill: b, onDone: () => setEditing(false), onSaved: refresh })) : (_jsxs(Card, { title: "Lines", padded: false, children: [_jsx(Table, { head: ["Description", "Kind", "Qty", "Unit", "Amount"], empty: !lines.length, children: lines.map((l, i) => (_jsxs("tr", { children: [_jsxs("td", { children: [l.description, l.note && _jsxs("div", { className: "muted text-xs", children: ["Note: ", l.note] })] }), _jsx("td", { children: _jsx(Badge, { tone: l.kind === "ADJUSTMENT" ? "violet" : l.kind === "EXTRA" ? "blue" : "gray", children: l.kind === "ADJUSTMENT" && l.unit_paise < 0 ? "Discount" : label(l.kind) }) }), _jsx("td", { className: "tabular-nums", children: l.quantity }), _jsx("td", { className: "tabular-nums whitespace-nowrap", children: money(l.unit_paise) }), _jsx("td", { className: "text-right tabular-nums whitespace-nowrap", children: money(lineAmount(l)) })] }, l.id ?? i))) }), _jsx(Totals, { bill: b, cgst: receipt.data?.cgst_paise, sgst: receipt.data?.sgst_paise })] })), _jsx(Card, { title: "Details", children: _jsxs("dl", { className: "grid grid-cols-[8rem_1fr] gap-x-3 gap-y-2 text-sm", children: [_jsx("dt", { className: "muted", children: "Plate" }), _jsx("dd", { children: b.plate_snapshot ? _jsx("span", { className: "plate", children: b.plate_snapshot }) : "—" }), _jsx("dt", { className: "muted", children: "Vehicle type" }), _jsx("dd", { children: label(b.vehicle_type_snapshot) }), _jsx("dt", { className: "muted", children: "Customer" }), _jsx("dd", { children: b.customer_id ? (_jsx(Link, { className: linkCls, to: `/customers/${b.customer_id}`, children: b.customer_name_snapshot || "Unnamed" })) : (b.customer_name_snapshot || "—") }), _jsx("dt", { className: "muted", children: "Financial year" }), _jsx("dd", { children: b.financial_year }), _jsx("dt", { className: "muted", children: "GST" }), _jsx("dd", { children: b.gst_enabled ? `${pctFromBp(b.tax_rate_bp)} · GSTIN ${b.gstin ?? "—"} · SAC ${b.sac_code ?? "—"}` : "Not applied" }), _jsx("dt", { className: "muted", children: "Notes" }), _jsx("dd", { className: "whitespace-pre-wrap", children: b.notes || "—" })] }) })] }), _jsx(ReceiptPanel, { receipt: receipt.data, loading: receipt.isPending, error: receipt.error })] }), paying && (_jsx(PayModal, { bill: b, onClose: () => setPaying(false), onPaid: () => {
                    refresh();
                    setPaying(false);
                } })), _jsx(ReasonModal, { open: cancelling, onClose: () => {
                    cancel.reset();
                    setCancelling(false);
                }, title: `Cancel bill ${b.bill_no}`, confirmLabel: "Cancel bill", onConfirm: (r) => cancel.mutate(r), pending: cancel.isPending, error: cancel.error, children: _jsxs(Notice, { children: ["Bills are never deleted: this bill (", rupees(b.total_paise), b.status === "PAID" ? `, paid by ${b.payment_mode ?? "—"}` : "", ") stays on record as cancelled. A new bill can then be created from the visit."] }) })] }));
}
function Totals({ bill, cgst, sgst }) {
    const half = pctFromBp(bill.tax_rate_bp / 2);
    return (_jsxs("dl", { className: "ml-auto grid max-w-xs grid-cols-[1fr_auto] gap-x-6 gap-y-1 p-4 text-sm tabular-nums", children: [_jsx("dt", { className: "muted", children: "Subtotal" }), _jsx("dd", { className: "text-right", children: money(bill.subtotal_paise) }), bill.gst_enabled && (_jsxs(_Fragment, { children: [_jsxs("dt", { className: "muted", children: ["CGST ", half] }), _jsx("dd", { className: "text-right", children: rupees(cgst) }), _jsxs("dt", { className: "muted", children: ["SGST ", half] }), _jsx("dd", { className: "text-right", children: rupees(sgst) })] })), _jsx("dt", { className: "font-semibold", children: "Total" }), _jsx("dd", { className: "text-right text-base font-semibold", children: rupees(bill.total_paise) })] }));
}
let nextKey = 1;
const toDraft = (l) => ({
    key: nextKey++,
    kind: l.kind,
    description: l.description,
    quantity: String(l.quantity),
    amount: String((l.kind === "ADJUSTMENT" ? -l.unit_paise : l.unit_paise) / 100),
    note: l.note ?? "",
    from_price_list: l.from_price_list ?? null,
});
const unitPaise = (d) => (d.kind === "ADJUSTMENT" ? -toPaise(d.amount) : toPaise(d.amount));
function LineEditor({ bill, onDone, onSaved }) {
    const prices = usePrices();
    const [lines, setLines] = useState(() => (bill.lines ?? []).map(toDraft));
    const [notes, setNotes] = useState(bill.notes ?? "");
    const listPrice = bill.vehicle_type_snapshot ? prices.data?.current[bill.vehicle_type_snapshot]?.amount_paise : undefined;
    const set = (key, p) => setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...p } : l)));
    const add = (kind) => setLines((ls) => [...ls, { key: nextKey++, kind, description: kind === "ADJUSTMENT" ? "Discount" : "", quantity: "1", amount: "", note: "", from_price_list: false }]);
    const invalid = lines.find((l) => {
        const qty = Number(l.quantity);
        const amt = Number(l.amount);
        return !l.description.trim() || !Number.isInteger(qty) || qty < 1 || qty > 100 || l.amount.trim() === "" || !Number.isFinite(amt) || amt < 0;
    });
    const subtotal = lines.reduce((s, l) => s + (Number(l.quantity) || 0) * unitPaise(l), 0);
    const priceChanged = (l) => l.kind === "BASE" && listPrice != null && toPaise(l.amount) !== listPrice;
    const problem = !lines.length
        ? "A bill needs at least one line."
        : invalid
            ? "Each line needs a description, a quantity of 1–100 and a non-negative amount."
            : subtotal < 0
                ? "Discounts cannot exceed the bill amount."
                : null;
    const save = useMutation({
        mutationFn: () => api.put(`/bills/${bill.id}/lines`, {
            lines: lines.map((l) => ({
                kind: l.kind,
                description: l.description.trim(),
                quantity: Number(l.quantity),
                unit_paise: unitPaise(l),
                from_price_list: l.kind === "BASE" ? !priceChanged(l) && l.from_price_list !== false : false,
                note: l.note.trim() || null,
            })),
            notes: notes.trim() || null,
        }),
        onSuccess: () => {
            onSaved();
            onDone();
        },
    });
    return (_jsx(Card, { title: "Edit lines", actions: _jsx("span", { className: "muted text-xs", children: "Only unpaid bills can be edited" }), children: _jsxs("div", { className: "flex flex-col gap-3", children: [lines.map((l) => {
                    const isDiscount = l.kind === "ADJUSTMENT";
                    return (_jsxs("div", { className: "rounded-lg border border-[var(--border)] p-3", children: [_jsxs("div", { className: "grid gap-2 sm:grid-cols-[8rem_1fr_5rem_8rem_auto] sm:items-end", children: [_jsx(Field, { label: "Kind", children: _jsxs(Select, { value: l.kind, onChange: (e) => set(l.key, { kind: e.target.value }), children: [_jsx("option", { value: "BASE", children: "Base wash" }), _jsx("option", { value: "EXTRA", children: "Extra" }), _jsx("option", { value: "ADJUSTMENT", children: "Discount" })] }) }), _jsx(Field, { label: "Description", children: _jsx(Input, { value: l.description, onChange: (e) => set(l.key, { description: e.target.value }), maxLength: 200 }) }), _jsx(Field, { label: "Qty", children: _jsx(Input, { type: "number", inputMode: "numeric", min: 1, max: 100, step: 1, value: l.quantity, onChange: (e) => set(l.key, { quantity: e.target.value }) }) }), _jsx(Field, { label: isDiscount ? "Discount ₹" : "Unit ₹", children: _jsx(Input, { type: "number", inputMode: "decimal", min: 0, step: "0.01", value: l.amount, onChange: (e) => set(l.key, { amount: e.target.value }) }) }), _jsx(Button, { type: "button", variant: "ghost", "aria-label": "Remove line", title: "Remove line", onClick: () => setLines((ls) => ls.filter((x) => x.key !== l.key)), children: _jsx(Trash2, { className: "h-4 w-4" }) })] }), (l.kind === "BASE" || l.note) && (_jsx(Field, { className: "mt-2", label: priceChanged(l) ? "Reason for price change (required)" : "Line note", hint: listPrice != null ? `Price list: ${rupees(listPrice)} for ${label(bill.vehicle_type_snapshot).toLowerCase()}` : undefined, error: priceChanged(l) && !l.note.trim() ? "Explain why this differs from the price list" : null, children: _jsx(Input, { value: l.note, onChange: (e) => set(l.key, { note: e.target.value }), maxLength: 500 }) })), _jsxs("div", { className: "muted mt-2 text-right text-xs tabular-nums", children: ["Line total: ", money((Number(l.quantity) || 0) * unitPaise(l))] })] }, l.key));
                }), !lines.length && _jsx(Empty, { children: "No lines." }), _jsxs("div", { className: "flex flex-wrap gap-2", children: [_jsxs(Button, { type: "button", size: "sm", onClick: () => add("EXTRA"), children: [_jsx(Plus, { className: "h-4 w-4" }), " Extra charge"] }), _jsxs(Button, { type: "button", size: "sm", onClick: () => add("ADJUSTMENT"), children: [_jsx(Plus, { className: "h-4 w-4" }), " Discount"] })] }), _jsx(Field, { label: "Bill notes", children: _jsx(Textarea, { value: notes, onChange: (e) => setNotes(e.target.value), maxLength: 1000 }) }), _jsxs("div", { className: "flex flex-wrap items-center justify-between gap-2", children: [_jsxs("span", { className: "text-sm", children: ["Subtotal: ", _jsx("strong", { className: "tabular-nums", children: money(subtotal) }), bill.gst_enabled && _jsx("span", { className: "muted", children: " + GST (calculated on save)" })] }), _jsxs("div", { className: "flex gap-2", children: [_jsx(Button, { type: "button", onClick: onDone, children: "Discard" }), _jsx(Button, { type: "button", variant: "primary", loading: save.isPending, disabled: !!problem, onClick: () => save.mutate(), children: "Save lines" })] })] }), problem && _jsx("p", { className: "text-sm text-red-600", children: problem }), _jsx(ErrorBox, { error: save.error })] }) }));
}
// ----------------------------------------------------------------------------- payment
function PayModal({ bill, onClose, onPaid }) {
    const [mode, setMode] = useState(null);
    const [receipt, setReceipt] = useState("default");
    const pay = useMutation({
        mutationFn: () => api.post(`/bills/${bill.id}/pay`, { payment_mode: mode, send_receipt: receipt === "default" ? null : receipt === "yes" }),
        onSuccess: onPaid,
    });
    return (_jsx(Modal, { open: true, onClose: onClose, title: `Take payment · ${bill.bill_no}`, children: _jsxs("div", { className: "flex flex-col gap-4", children: [_jsxs("div", { className: "text-center", children: [_jsx("div", { className: "muted text-xs uppercase", children: "Amount due" }), _jsx("div", { className: "text-3xl font-semibold tabular-nums", children: rupees(bill.total_paise) })] }), _jsx("div", { className: "grid grid-cols-3 gap-2", role: "radiogroup", "aria-label": "Payment mode", children: PAYMENT_MODES.map((m) => (_jsx(Button, { size: "lg", role: "radio", "aria-checked": mode === m, variant: mode === m ? "primary" : "secondary", onClick: () => setMode(m), children: m }, m))) }), _jsx(Field, { label: "WhatsApp receipt", hint: "Only sent to customers who have given WhatsApp consent.", children: _jsxs(Select, { value: receipt, onChange: (e) => setReceipt(e.target.value), children: [_jsx("option", { value: "default", children: "As per settings" }), _jsx("option", { value: "yes", children: "Send receipt" }), _jsx("option", { value: "no", children: "Don't send" })] }) }), _jsx(ErrorBox, { error: pay.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { onClick: onClose, children: "Back" }), _jsxs(Button, { variant: "success", size: "lg", disabled: !mode, loading: pay.isPending, onClick: () => pay.mutate(), children: ["Confirm ", mode ? `${mode} ` : "", "payment"] })] })] }) }));
}
// ----------------------------------------------------------------------------- receipt
function ReceiptPanel({ receipt, loading, error }) {
    const [fmt, setFmt] = useState("80mm");
    const print = (f) => {
        flushSync(() => setFmt(f)); // apply the format class before the print dialog snapshots the page
        window.print();
    };
    return (_jsxs(Card, { title: "Receipt", actions: _jsxs(_Fragment, { children: [_jsxs(Button, { size: "sm", onClick: () => print("80mm"), disabled: !receipt, children: [_jsx(Printer, { className: "h-4 w-4" }), " Print 80 mm"] }), _jsxs(Button, { size: "sm", onClick: () => print("a4"), disabled: !receipt, children: [_jsx(Printer, { className: "h-4 w-4" }), " Print A4"] })] }), children: [_jsx(ErrorBox, { error: error }), loading ? (_jsx(Spinner, {})) : receipt ? (_jsxs("div", { className: "overflow-x-auto rounded-lg bg-white p-3 text-black", children: [_jsx("style", { children: fmt === "80mm" ? "@media print { @page { size: 80mm auto; margin: 3mm; } }" : "@media print { @page { size: A4; margin: 15mm; } }" }), _jsx(ReceiptView, { r: receipt, thermal: fmt === "80mm" })] })) : null] }));
}
function ReceiptView({ r, thermal }) {
    const b = r.bill;
    const lines = b.lines ?? [];
    const half = pctFromBp(b.tax_rate_bp / 2);
    const row = "flex justify-between gap-2";
    return (_jsxs("div", { className: `print-area mx-auto font-mono text-xs ${thermal ? "print-80mm max-w-[72mm]" : "max-w-[180mm] p-4 text-sm"}`, children: [_jsxs("div", { className: "text-center", children: [_jsx("div", { className: "text-base font-bold", children: r.business.name || "—" }), r.business.address && _jsx("div", { className: "whitespace-pre-line", children: r.business.address }), r.business.phone && _jsxs("div", { children: ["Ph: ", r.business.phone] }), b.gst_enabled && _jsxs("div", { children: ["GSTIN: ", r.business.gstin || b.gstin || "—"] }), _jsx("div", { className: "mt-1 font-bold", children: b.gst_enabled ? "TAX INVOICE" : "RECEIPT" }), b.status !== "PAID" && _jsx("div", { className: "mt-1 border border-black px-1 font-bold", children: b.status === "CANCELLED" ? "CANCELLED" : "UNPAID" })] }), _jsx("hr", { className: "my-2 border-dashed border-black" }), _jsxs("div", { className: row, children: [_jsx("span", { children: "Bill no" }), _jsx("span", { children: b.bill_no })] }), _jsxs("div", { className: row, children: [_jsx("span", { children: "Date" }), _jsx("span", { children: dateTime(b.paid_at ?? b.created_at) })] }), _jsxs("div", { className: row, children: [_jsx("span", { children: "Vehicle" }), _jsx("span", { children: b.plate_snapshot || "—" })] }), _jsxs("div", { className: row, children: [_jsx("span", { children: "Type" }), _jsx("span", { children: label(b.vehicle_type_snapshot) })] }), _jsxs("div", { className: row, children: [_jsx("span", { children: "Customer" }), _jsx("span", { children: b.customer_name_snapshot || "—" })] }), b.gst_enabled && b.sac_code && (_jsxs("div", { className: row, children: [_jsx("span", { children: "SAC" }), _jsx("span", { children: b.sac_code })] })), _jsx("hr", { className: "my-2 border-dashed border-black" }), lines.map((l, i) => (_jsxs("div", { className: "mb-1", children: [_jsxs("div", { className: row, children: [_jsx("span", { children: l.description }), _jsx("span", { className: "whitespace-nowrap", children: money(lineAmount(l)) })] }), l.quantity > 1 && (_jsxs("div", { className: "pl-2", children: [l.quantity, " \u00D7 ", money(l.unit_paise)] }))] }, l.id ?? i))), _jsx("hr", { className: "my-2 border-dashed border-black" }), _jsxs("div", { className: row, children: [_jsx("span", { children: "Subtotal" }), _jsx("span", { children: money(b.subtotal_paise) })] }), b.gst_enabled && (_jsxs(_Fragment, { children: [_jsxs("div", { className: row, children: [_jsxs("span", { children: ["CGST ", half] }), _jsx("span", { children: rupees(r.cgst_paise) })] }), _jsxs("div", { className: row, children: [_jsxs("span", { children: ["SGST ", half] }), _jsx("span", { children: rupees(r.sgst_paise) })] })] })), _jsxs("div", { className: `${row} mt-1 text-sm font-bold`, children: [_jsx("span", { children: "TOTAL" }), _jsx("span", { children: rupees(b.total_paise) })] }), _jsxs("div", { className: row, children: [_jsx("span", { children: "Payment" }), _jsx("span", { children: b.payment_mode ?? (b.status === "PAID" ? "—" : "Not paid") })] }), _jsx("hr", { className: "my-2 border-dashed border-black" }), _jsxs("div", { className: "text-center", children: ["Thank you! \u00B7 ", date(b.paid_at ?? b.created_at)] })] }));
}
