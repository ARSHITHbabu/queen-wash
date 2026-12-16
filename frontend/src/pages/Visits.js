import { jsx as _jsx, jsxs as _jsxs, Fragment as _Fragment } from "react/jsx-runtime";
/** Visit history with filters, plus small helpers shared by the customer/vehicle/billing pages. */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Download, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { API, api, qs } from "../api/client";
import { VEHICLE_TYPES } from "../api/types";
import { Flags, Plate, StatusBadge } from "../components/domain";
import { Button, Card, Checkbox, ErrorBox, Field, Input, Modal, PageHeader, Pager, Select, Spinner, Table, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { FLAG_LABEL, STATUS_LABEL, dateTime, label, rupees } from "../lib/format";
// ----------------------------------------------------------------------------- shared helpers
export function useDebounced(value, ms = 300) {
    const [v, setV] = useState(value);
    useEffect(() => {
        const t = window.setTimeout(() => setV(value), ms);
        return () => window.clearTimeout(t);
    }, [value, ms]);
    return v;
}
export const linkCls = "font-medium text-brand hover:underline dark:text-blue-300";
/** Visit rows; customer and bill columns adapt to the viewer's role. */
export function VisitTable({ visits, showCustomer = true }) {
    const { can } = useAuth();
    const staff = can("OWNER", "COUNTER");
    const head = ["Visit", "Plate", "Type", ...(showCustomer ? ["Customer"] : []), "Status", "Arrived", "Delivered", ...(staff ? ["Bill"] : [])];
    return (_jsx(Table, { head: head, empty: !visits.length, children: visits.map((v) => (_jsxs("tr", { children: [_jsx("td", { className: "whitespace-nowrap", children: _jsx(Link, { className: linkCls, to: `/visits/${v.id}`, children: v.visit_no }) }), _jsx("td", { className: "whitespace-nowrap", children: _jsx(Plate, { visit: v }) }), _jsx("td", { children: label(v.vehicle_type) }), showCustomer && (_jsx("td", { children: v.customer ? (_jsxs("div", { className: "flex flex-col", children: [staff ? (_jsx(Link, { className: linkCls, to: `/customers/${v.customer.id}`, children: v.customer.name || "Unnamed" })) : (_jsx("span", { children: v.customer.name || "Unnamed" })), _jsx("span", { className: "muted text-xs", children: v.customer.phone ?? "—" })] })) : (_jsx("span", { className: "muted", children: "\u2014" })) })), _jsx("td", { children: _jsxs("div", { className: "flex flex-wrap gap-1", children: [_jsx(StatusBadge, { status: v.status }), _jsx(Flags, { flags: v.flags })] }) }), _jsx("td", { className: "whitespace-nowrap", children: dateTime(v.arrived_at) }), _jsx("td", { className: "whitespace-nowrap", children: dateTime(v.delivered_at) }), staff && (_jsx("td", { className: "whitespace-nowrap", children: v.bill ? (_jsxs(Link, { className: linkCls, to: `/billing/${v.bill.id}`, children: [v.bill.bill_no, " \u00B7 ", rupees(v.bill.total_paise), " \u00B7 ", label(v.bill.status)] })) : (_jsx("span", { className: "muted", children: "\u2014" })) }))] }, v.id))) }));
}
/** Confirmation dialog for audited actions; the reason is recorded server-side. */
export function ReasonModal(props) {
    return props.open ? _jsx(ReasonModalBody, { ...props }) : null;
}
function ReasonModalBody({ onClose, title, children, confirmLabel, onConfirm, pending, error, variant = "danger", confirmDisabled, reasonRequired = true }) {
    const [reason, setReason] = useState("");
    const ok = (!reasonRequired || reason.trim().length >= 3) && !confirmDisabled;
    return (_jsx(Modal, { open: true, onClose: onClose, title: title, children: _jsxs("form", { className: "flex flex-col gap-3", onSubmit: (e) => {
                e.preventDefault();
                if (ok)
                    onConfirm(reason.trim());
            }, children: [children, _jsx(Field, { label: reasonRequired ? "Reason" : "Reason (optional)", hint: reasonRequired ? "Required (at least 3 characters). Recorded in the audit log." : "Recorded in the audit log.", children: _jsx(Textarea, { value: reason, onChange: (e) => setReason(e.target.value), maxLength: 500, autoFocus: true }) }), _jsx(ErrorBox, { error: error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", onClick: onClose, children: "Back" }), _jsx(Button, { type: "submit", variant: variant, loading: pending, disabled: !ok, children: confirmLabel })] })] }) }));
}
/** Owner-only CSV/XLSX export links (plain hrefs: same-origin cookie session). */
export function ExportLinks({ dataset, start, end }) {
    const { can } = useAuth();
    if (!can("OWNER"))
        return null;
    const href = (fmt) => `${API}/analytics/export${qs({ dataset, fmt, start: start || undefined, end: end || undefined })}`;
    const cls = "inline-flex h-10 items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--panel)] px-4 text-sm font-medium hover:bg-[var(--panel-2)]";
    const title = start || end ? "Exports the selected date range" : "No dates selected: exports today only";
    return (_jsxs(_Fragment, { children: [_jsxs("a", { className: cls, href: href("csv"), title: title, children: [_jsx(Download, { className: "h-4 w-4" }), " CSV"] }), _jsxs("a", { className: cls, href: href("xlsx"), title: title, children: [_jsx(Download, { className: "h-4 w-4" }), " Excel"] })] }));
}
// ----------------------------------------------------------------------------- page
const LIMIT = 50;
const STATUSES = Object.keys(STATUS_LABEL);
export default function Visits() {
    const { can } = useAuth();
    const [sp] = useSearchParams();
    // Filters can be pre-set by links from other pages (e.g. /visits?status=ARRIVED&date_from=2026-12-01).
    const [f, setF] = useState(() => ({
        status: sp.getAll("status"),
        from: sp.get("date_from") ?? "",
        to: sp.get("date_to") ?? "",
        review: sp.get("needs_review") === "true",
        flag: sp.get("flag") ?? "",
        type: sp.get("vehicle_type") ?? "",
    }));
    const [qText, setQText] = useState(sp.get("q") ?? "");
    const q = useDebounced(qText.trim());
    const [offset, setOffset] = useState(0);
    const patch = (p) => {
        setF((x) => ({ ...x, ...p }));
        setOffset(0);
    };
    const params = {
        q: q || undefined,
        status: f.status,
        date_from: f.from || undefined,
        date_to: f.to || undefined,
        needs_review: f.review || undefined,
        flag: f.flag || undefined,
        vehicle_type: f.type || undefined,
        limit: LIMIT,
        offset,
    };
    const list = useQuery({
        queryKey: ["visits", "history", params],
        queryFn: () => api.get("/visits", params),
        placeholderData: keepPreviousData,
    });
    const toggleStatus = (s) => patch({ status: f.status.includes(s) ? f.status.filter((x) => x !== s) : [...f.status, s] });
    const anyFilter = !!(q || f.status.length || f.from || f.to || f.review || f.flag || f.type);
    return (_jsxs("div", { children: [_jsx(PageHeader, { title: "Visits", sub: (list.data ? `${list.data.total} visit${list.data.total === 1 ? "" : "s"}` : "Visit history") +
                    (can("BAY") ? " · bay staff see today's visits only" : ""), actions: _jsx(ExportLinks, { dataset: "visits", start: f.from, end: f.to }) }), _jsxs(Card, { className: "mb-4", children: [_jsxs("div", { className: "grid gap-3 sm:grid-cols-2 lg:grid-cols-4", children: [_jsx(Field, { label: "Search", className: "sm:col-span-2", children: _jsxs("div", { className: "relative", children: [_jsx(Search, { className: "muted pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2" }), _jsx(Input, { className: "w-full pl-9", value: qText, onChange: (e) => {
                                                setQText(e.target.value);
                                                setOffset(0);
                                            }, placeholder: "Plate, visit no, customer name or phone", type: "search" })] }) }), _jsx(Field, { label: "From", children: _jsx(Input, { type: "date", value: f.from, onChange: (e) => patch({ from: e.target.value }) }) }), _jsx(Field, { label: "To", children: _jsx(Input, { type: "date", value: f.to, min: f.from || undefined, onChange: (e) => patch({ to: e.target.value }) }) }), _jsx(Field, { label: "Vehicle type", children: _jsxs(Select, { value: f.type, onChange: (e) => patch({ type: e.target.value }), children: [_jsx("option", { value: "", children: "All types" }), VEHICLE_TYPES.map((t) => (_jsx("option", { value: t, children: label(t) }, t)))] }) }), _jsx(Field, { label: "Flag", children: _jsxs(Select, { value: f.flag, onChange: (e) => patch({ flag: e.target.value }), children: [_jsx("option", { value: "", children: "Any" }), Object.entries(FLAG_LABEL).map(([k, v]) => (_jsx("option", { value: k, children: v }, k)))] }) }), _jsx("div", { className: "flex items-end", children: _jsx(Checkbox, { label: "Needs review only", checked: f.review, onChange: (v) => patch({ review: v }) }) }), _jsx("div", { className: "flex items-end justify-start lg:justify-end", children: anyFilter && (_jsx(Button, { variant: "ghost", onClick: () => {
                                        setQText("");
                                        patch({ status: [], from: "", to: "", review: false, flag: "", type: "" });
                                    }, children: "Clear filters" })) })] }), _jsx("div", { className: "mt-3 flex flex-wrap gap-2", role: "group", "aria-label": "Status", children: STATUSES.map((s) => {
                            const on = f.status.includes(s);
                            return (_jsx("button", { type: "button", "aria-pressed": on, onClick: () => toggleStatus(s), className: `h-10 rounded-full border px-4 text-sm ${on ? "border-brand bg-brand text-white" : "border-[var(--border)] hover:bg-[var(--panel-2)]"}`, children: STATUS_LABEL[s] }, s));
                        }) })] }), _jsx(ErrorBox, { error: list.error, className: "mb-4" }), _jsx(Card, { padded: false, children: list.isPending ? (_jsx(Spinner, {})) : (_jsxs(_Fragment, { children: [_jsx(VisitTable, { visits: list.data?.items ?? [] }), _jsx(Pager, { total: list.data?.total ?? 0, limit: LIMIT, offset: offset, onChange: setOffset })] })) })] }));
}
