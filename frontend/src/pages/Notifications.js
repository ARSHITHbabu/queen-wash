import { jsx as _jsx, jsxs as _jsxs, Fragment as _Fragment } from "react/jsx-runtime";
/** WhatsApp outbox. Simulated (mock provider) messages are always labelled as such: never shown as delivered. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, RotateCw, X } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api } from "../api/client";
import { Badge, Button, Card, ErrorBox, Field, Input, Modal, Notice, PageHeader, Pager, Select, Spinner, Table, Tabs } from "../components/ui";
import { useAuth } from "../lib/auth";
import { dateTime, label } from "../lib/format";
import { linkCls } from "./Visits";
const LIMIT = 50;
const STATUSES = ["QUEUED", "SENDING", "UNCERTAIN", "SENT", "DELIVERED", "READ", "FAILED", "CANCELLED"];
const STATUS_TONE = { QUEUED: "blue", SENDING: "blue", UNCERTAIN: "amber", SENT: "cyan", DELIVERED: "green", READ: "green", FAILED: "red", CANCELLED: "gray" };
/** Status as reported by the API. Simulated messages get an amber tone and an explicit SIMULATED badge. */
export function DeliveryBadge({ n }) {
    if (n.is_simulated)
        return (_jsxs("span", { className: "flex flex-wrap gap-1", children: [_jsx(Badge, { tone: "violet", title: "Mock provider: nothing was sent to the customer", children: "SIMULATED" }), _jsx(Badge, { tone: "amber", title: "Simulated status, not a real delivery", children: n.delivery_label })] }));
    return _jsx(Badge, { tone: STATUS_TONE[n.status] ?? "gray", children: n.delivery_label });
}
const SimulatedNotice = () => (_jsxs(Notice, { children: [_jsx("strong", { children: "Simulation mode." }), " The mock WhatsApp provider is active: no messages are actually sent to customers. Statuses marked SIMULATED are not real deliveries."] }));
export default function Notifications() {
    const [sp, setSp] = useSearchParams();
    const { can } = useAuth();
    const [tab, setTab] = useState("outbox");
    const [status, setStatus] = useState("");
    const [offset, setOffset] = useState(0);
    const [openId, setOpenId] = useState(null);
    const [simulating, setSimulating] = useState(false);
    const visitId = sp.get("visit_id");
    const customerId = sp.get("customer_id");
    const params = { status: status || undefined, visit_id: visitId || undefined, customer_id: customerId || undefined, limit: LIMIT, offset };
    const list = useQuery({
        queryKey: ["notifications", "list", params],
        queryFn: () => api.get("/notifications", params),
        placeholderData: keepPreviousData,
    });
    const provider = list.data?.provider;
    const items = list.data?.items ?? [];
    const clearScope = () => {
        setSp({});
        setOffset(0);
    };
    return (_jsxs("div", { className: "flex flex-col gap-4", children: [_jsx(PageHeader, { title: "Notifications", sub: provider ? `WhatsApp provider: ${provider.name}${provider.is_simulated ? " (simulated)" : ""}` : "WhatsApp messages", actions: can("OWNER") &&
                    provider?.is_simulated && (_jsxs(Button, { onClick: () => setSimulating(true), children: [_jsx(FlaskConical, { className: "h-4 w-4" }), " Simulate customer reply"] })) }), provider?.is_simulated && _jsx(SimulatedNotice, {}), _jsx(Tabs, { tabs: [
                    { id: "outbox", label: "Outbox" },
                    { id: "templates", label: "Templates" },
                ], value: tab, onChange: setTab }), tab === "templates" ? (_jsx(Templates, {})) : (_jsxs(_Fragment, { children: [_jsxs("div", { className: "flex flex-wrap items-end gap-3", children: [_jsx(Field, { label: "Status", className: "w-48", children: _jsxs(Select, { value: status, onChange: (e) => {
                                        setStatus(e.target.value);
                                        setOffset(0);
                                    }, children: [_jsx("option", { value: "", children: "All" }), STATUSES.map((s) => (_jsx("option", { value: s, children: label(s) }, s)))] }) }), (visitId || customerId) && (_jsxs("span", { className: "flex h-10 items-center gap-2 rounded-lg bg-[var(--panel-2)] px-3 text-sm", children: [visitId ? (_jsxs(_Fragment, { children: ["Visit", " ", _jsxs(Link, { className: linkCls, to: `/visits/${visitId}`, children: ["#", visitId] })] })) : (_jsxs(_Fragment, { children: ["Customer", " ", _jsxs(Link, { className: linkCls, to: `/customers/${customerId}`, children: ["#", customerId] })] })), _jsx("button", { onClick: clearScope, "aria-label": "Show all messages", className: "rounded p-1 hover:bg-[var(--panel)]", children: _jsx(X, { className: "h-4 w-4" }) })] }))] }), _jsx(ErrorBox, { error: list.error }), _jsx(Card, { padded: false, children: list.isPending ? (_jsx(Spinner, {})) : (_jsxs(_Fragment, { children: [_jsx(Table, { head: ["Queued", "Message", "To", "Status", "Attempts", "Visit", "Error"], empty: !items.length, children: items.map((n) => (_jsxs("tr", { className: "cursor-pointer hover:bg-[var(--panel-2)]", onClick: () => setOpenId(n.id), children: [_jsx("td", { className: "whitespace-nowrap", children: dateTime(n.queued_at) }), _jsxs("td", { children: [_jsx("div", { className: "font-medium", children: label(n.template_code) }), _jsx("div", { className: "muted max-w-xs truncate text-xs", title: n.rendered_body, children: n.rendered_body })] }), _jsx("td", { className: "whitespace-nowrap", children: n.to_phone ?? "—" }), _jsx("td", { children: _jsx(DeliveryBadge, { n: n }) }), _jsxs("td", { className: "tabular-nums", children: [n.attempts, "/", n.max_attempts] }), _jsx("td", { onClick: (e) => e.stopPropagation(), children: n.visit_id ? (_jsxs(Link, { className: linkCls, to: `/visits/${n.visit_id}`, children: ["#", n.visit_id] })) : ("—") }), _jsx("td", { className: "max-w-xs text-xs text-red-600", children: n.error || _jsx("span", { className: "muted", children: "\u2014" }) })] }, n.id))) }), _jsx(Pager, { total: list.data?.total ?? 0, limit: LIMIT, offset: offset, onChange: setOffset })] })) })] })), openId != null && _jsx(NotificationModal, { id: openId, onClose: () => setOpenId(null) }), simulating && _jsx(SimulateInboundModal, { onClose: () => setSimulating(false) })] }));
}
function NotificationModal({ id, onClose }) {
    const qc = useQueryClient();
    const q = useQuery({ queryKey: ["notifications", "detail", id], queryFn: () => api.get(`/notifications/${id}`) });
    const resend = useMutation({
        mutationFn: () => api.post(`/notifications/${id}/resend`),
        onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
    });
    const n = q.data;
    return (_jsx(Modal, { open: true, onClose: onClose, title: n ? `${label(n.template_code)} message` : "Message", wide: true, children: q.isPending ? (_jsx(Spinner, {})) : q.error ? (_jsx(ErrorBox, { error: q.error })) : (n && (_jsxs("div", { className: "flex flex-col gap-4", children: [n.is_simulated && _jsx(SimulatedNotice, {}), _jsxs("div", { className: "flex flex-wrap items-center gap-2", children: [_jsx(DeliveryBadge, { n: n }), _jsxs("span", { className: "muted text-sm", children: [n.provider, " \u00B7 ", n.language, " \u00B7 attempt ", n.attempts, "/", n.max_attempts] })] }), _jsx("div", { className: "rounded-lg bg-[var(--panel-2)] p-3 text-sm whitespace-pre-wrap", children: n.rendered_body }), _jsxs("dl", { className: "grid grid-cols-[8rem_1fr] gap-x-3 gap-y-1 text-sm", children: [_jsx("dt", { className: "muted", children: "To" }), _jsx("dd", { children: n.to_phone ?? "—" }), _jsx("dt", { className: "muted", children: "Customer" }), _jsx("dd", { children: n.customer_id ? (_jsxs(Link, { className: linkCls, to: `/customers/${n.customer_id}`, onClick: onClose, children: ["#", n.customer_id] })) : ("—") }), _jsx("dt", { className: "muted", children: "Visit" }), _jsx("dd", { children: n.visit_id ? (_jsxs(Link, { className: linkCls, to: `/visits/${n.visit_id}`, onClick: onClose, children: ["#", n.visit_id] })) : ("—") }), _jsx("dt", { className: "muted", children: "Bill" }), _jsx("dd", { children: n.bill_id ? (_jsxs(Link, { className: linkCls, to: `/billing/${n.bill_id}`, onClick: onClose, children: ["#", n.bill_id] })) : ("—") }), _jsx("dt", { className: "muted", children: "Queued" }), _jsx("dd", { children: dateTime(n.queued_at) }), _jsx("dt", { className: "muted", children: "Sent" }), _jsx("dd", { children: dateTime(n.sent_at) }), _jsx("dt", { className: "muted", children: n.is_simulated ? "Delivered (simulated)" : "Delivered" }), _jsx("dd", { children: dateTime(n.delivered_at) }), _jsx("dt", { className: "muted", children: n.is_simulated ? "Read (simulated)" : "Read" }), _jsx("dd", { children: dateTime(n.read_at) }), _jsx("dt", { className: "muted", children: "Failed" }), _jsx("dd", { children: dateTime(n.failed_at) }), _jsx("dt", { className: "muted", children: "Next attempt" }), _jsx("dd", { children: dateTime(n.next_attempt_at) }), _jsx("dt", { className: "muted", children: "Provider id" }), _jsx("dd", { className: "font-mono text-xs break-all", children: n.provider_message_id ?? "—" }), n.error && (_jsxs(_Fragment, { children: [_jsx("dt", { className: "muted", children: "Error" }), _jsx("dd", { className: "text-red-600", children: n.error })] }))] }), _jsxs("div", { children: [_jsx("h3", { className: "muted mb-2 text-xs font-medium uppercase", children: "Status history" }), n.events.length ? (_jsx("ul", { className: "flex flex-col gap-1 text-sm", children: n.events.map((e) => (_jsxs("li", { className: "flex flex-wrap items-center gap-2", children: [_jsx("span", { className: "muted w-28 shrink-0 text-xs", children: dateTime(e.created_at) }), _jsxs(Badge, { tone: n.is_simulated ? "amber" : (STATUS_TONE[e.status] ?? "gray"), children: [n.is_simulated ? "SIMULATED " : "", e.status] }), e.detail && _jsx("span", { className: "muted text-xs", children: e.detail })] }, e.id))) })) : (_jsx("p", { className: "muted text-sm", children: "No status updates yet." }))] }), resend.isSuccess && _jsx(Notice, { tone: "green", children: "Queued again as a new message." }), _jsx(ErrorBox, { error: resend.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { onClick: onClose, children: "Close" }), _jsxs(Button, { variant: "primary", onClick: () => resend.mutate(), loading: resend.isPending, disabled: resend.isSuccess, children: [_jsx(RotateCw, { className: "h-4 w-4" }), " Resend"] })] })] }))) }));
}
function Templates() {
    const q = useQuery({ queryKey: ["templates"], queryFn: () => api.get("/templates") });
    if (q.isPending)
        return _jsx(Spinner, {});
    if (q.error)
        return _jsx(ErrorBox, { error: q.error });
    return (_jsxs("div", { className: "flex flex-col gap-3", children: [_jsx("p", { className: "muted text-sm", children: "Read-only. The owner edits templates in Settings." }), _jsxs("div", { className: "grid gap-3 md:grid-cols-2", children: [q.data.map((t) => (_jsxs(Card, { title: _jsxs("span", { className: "flex flex-wrap items-center gap-2", children: [label(t.code), " ", _jsx(Badge, { children: t.language }), " ", !t.enabled && _jsx(Badge, { tone: "red", children: "Disabled" })] }), children: [_jsx("div", { className: "rounded-lg bg-[var(--panel-2)] p-3 text-sm whitespace-pre-wrap", children: t.body }), _jsxs("div", { className: "muted mt-2 text-xs", children: ["Provider template: ", _jsx("span", { className: "font-mono", children: t.provider_template_name }), " \u00B7 ", label(t.category), t.params.length ? ` · params: ${t.params.join(", ")}` : ""] })] }, t.id))), !q.data.length && _jsx("p", { className: "muted text-sm", children: "No templates configured." })] })] }));
}
/** Owner + mock provider only: test STOP/START handling as if the customer had replied. */
function SimulateInboundModal({ onClose }) {
    const qc = useQueryClient();
    const [phone, setPhone] = useState("");
    const [body, setBody] = useState("STOP");
    const sim = useMutation({
        mutationFn: () => api.post("/notifications/simulate-inbound", { phone: phone.trim(), body: body.trim() }),
        onSuccess: () => ["notifications", "customers", "customer"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })),
    });
    const r = sim.data;
    return (_jsx(Modal, { open: true, onClose: onClose, title: "Simulate customer reply", children: _jsxs("form", { className: "flex flex-col gap-3", onSubmit: (e) => {
                e.preventDefault();
                sim.mutate();
            }, children: [_jsx(Notice, { tone: "blue", children: "Test only (mock provider). Pretends a customer sent this WhatsApp message to the business. STOP withdraws consent; START re-grants it." }), _jsx(Field, { label: "Customer phone", children: _jsx(Input, { type: "tel", inputMode: "tel", value: phone, onChange: (e) => setPhone(e.target.value), maxLength: 20, required: true, autoFocus: true }) }), _jsx(Field, { label: "Message", children: _jsx(Input, { value: body, onChange: (e) => setBody(e.target.value), maxLength: 500, required: true }) }), _jsx("div", { className: "flex gap-2", children: ["STOP", "START"].map((w) => (_jsx(Button, { type: "button", size: "sm", variant: body === w ? "primary" : "secondary", onClick: () => setBody(w), children: w }, w))) }), r && (_jsxs(Notice, { tone: "green", children: ["Received. Action: ", _jsx("strong", { children: label(r.action) }), r.matched_customer_id ? (_jsxs(_Fragment, { children: [" ", "\u00B7 customer", " ", _jsxs(Link, { className: linkCls, to: `/customers/${r.matched_customer_id}`, onClick: onClose, children: ["#", r.matched_customer_id] })] })) : (" · no matching customer")] })), _jsx(ErrorBox, { error: sim.error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", onClick: onClose, children: "Close" }), _jsx(Button, { type: "submit", variant: "primary", loading: sim.isPending, disabled: !phone.trim() || !body.trim(), children: "Simulate" })] })] }) }));
}
