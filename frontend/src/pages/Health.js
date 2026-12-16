import { jsx as _jsx, jsxs as _jsxs, Fragment as _Fragment } from "react/jsx-runtime";
/** System health, alerts, application logs and the audit log (owner only). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { AlertTriangle, CheckCircle2, RefreshCw, ShieldAlert, XCircle } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api } from "../api/client";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Notice, PageHeader, Pager, Select, Spinner, Table, Tabs } from "../components/ui";
import { dateTime, duration, label } from "../lib/format";
// ----------------------------------------------------------------------------- helpers
export function bytes(n) {
    if (n == null)
        return "—";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let v = n;
    let i = 0;
    while (v >= 1024 && i < units.length - 1) {
        v /= 1024;
        i++;
    }
    return `${v.toFixed(i ? 1 : 0)} ${units[i]}`;
}
export function seconds(s) {
    if (s == null)
        return "—";
    if (s < 60)
        return `${Math.round(s)} s`;
    return duration(s / 60);
}
const isCleared = (c) => !/not\s*cleared/i.test(c.commercial) && /cleared/i.test(c.commercial);
const SEVERITY_TONE = { critical: "red", error: "red", warning: "amber", info: "blue" };
const SOURCE_STATUS_TONE = { ONLINE: "green", IDLE: "blue", OFFLINE: "red", ERROR: "red", DISABLED: "gray" };
export const sourceStatusTone = (s) => SOURCE_STATUS_TONE[s] ?? "gray";
// ----------------------------------------------------------------------------- alerts (shared with Dashboard)
/** Open alerts with acknowledge / resolve. Uses the ["alerts"] key so it refreshes live. */
export function AlertList({ limit, compact }) {
    const qc = useQueryClient();
    const q = useQuery({ queryKey: ["alerts"], queryFn: () => api.get("/alerts", { limit: 200 }) });
    const ack = useMutation({
        mutationFn: ({ id, resolve }) => api.post(`/alerts/${id}/ack`, { resolve }),
        onSuccess: () => {
            qc.invalidateQueries({ queryKey: ["alerts"] });
            qc.invalidateQueries({ queryKey: ["live"] });
            qc.invalidateQueries({ queryKey: ["health"] });
        },
    });
    if (q.isPending)
        return _jsx(Spinner, {});
    if (q.error)
        return _jsx(ErrorBox, { error: q.error });
    const items = limit ? q.data.slice(0, limit) : q.data;
    if (!items.length)
        return (_jsxs(Empty, { children: [_jsx(CheckCircle2, { className: "mx-auto mb-1 h-5 w-5 text-emerald-600" }), " No open alerts."] }));
    return (_jsxs("div", { className: "flex flex-col gap-2", children: [_jsx(ErrorBox, { error: ack.error }), _jsx("ul", { className: "divide-y divide-[var(--border)]", children: items.map((a) => (_jsxs("li", { className: "flex flex-wrap items-start gap-3 py-3", children: [_jsxs("div", { className: "min-w-0 flex-1", children: [_jsxs("div", { className: "flex flex-wrap items-center gap-2", children: [_jsxs(Badge, { tone: SEVERITY_TONE[a.severity] ?? "gray", children: [a.severity === "critical" ? _jsx(XCircle, { className: "h-3 w-3" }) : _jsx(AlertTriangle, { className: "h-3 w-3" }), a.severity] }), _jsx("span", { className: "text-xs font-medium", children: label(a.kind) }), a.status === "ACKNOWLEDGED" && _jsx(Badge, { tone: "gray", children: "Acknowledged" }), _jsx("span", { className: "muted text-xs", children: dateTime(a.created_at) })] }), _jsx("p", { className: clsx("mt-1 text-sm", compact && "line-clamp-2"), children: a.message }), a.entity === "visit" && a.entity_id && (_jsx(Link, { className: "text-xs text-blue-700 underline dark:text-blue-300", to: `/visits/${a.entity_id}`, children: "Open visit" }))] }), _jsxs("div", { className: "flex gap-2", children: [a.status === "OPEN" && (_jsx(Button, { size: "sm", loading: ack.isPending && ack.variables?.id === a.id && !ack.variables.resolve, onClick: () => ack.mutate({ id: a.id, resolve: false }), children: "Acknowledge" })), _jsx(Button, { size: "sm", variant: "ghost", loading: ack.isPending && ack.variables?.id === a.id && ack.variables.resolve, onClick: () => ack.mutate({ id: a.id, resolve: true }), children: "Resolve" })] })] }, a.id))) }), limit && q.data.length > limit && (_jsxs(Link, { to: "/health?tab=alerts", className: "text-sm text-blue-700 underline dark:text-blue-300", children: ["View all ", q.data.length, " alerts"] }))] }));
}
export default function Health() {
    const [params, setParams] = useSearchParams();
    const raw = params.get("tab");
    const tab = raw && ["health", "alerts", "logs", "audit"].includes(raw) ? raw : "health";
    const setTab = (t) => setParams(t === "health" ? {} : { tab: t }, { replace: true });
    return (_jsxs("div", { className: "mx-auto max-w-7xl", children: [_jsx(PageHeader, { title: "System health", sub: "Server, AI models, cameras, alerts and the record of every manual change." }), _jsx(Tabs, { value: tab, onChange: setTab, tabs: [
                    { id: "health", label: "System health" },
                    { id: "alerts", label: "Alerts" },
                    { id: "logs", label: "Logs" },
                    { id: "audit", label: "Audit log" },
                ] }), _jsxs("div", { className: "mt-4", children: [tab === "health" && _jsx(HealthTab, {}), tab === "alerts" && (_jsx(Card, { title: "Open alerts", children: _jsx(AlertList, {}) })), tab === "logs" && _jsx(LogsTab, {}), tab === "audit" && _jsx(AuditTab, {})] })] }));
}
function KV({ rows }) {
    return (_jsx("dl", { className: "grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm", children: rows.map(([k, v]) => (_jsxs("div", { className: "contents", children: [_jsx("dt", { className: "muted", children: k }), _jsx("dd", { className: "min-w-0 break-words", children: v })] }, k))) }));
}
function Counts({ data }) {
    const entries = Object.entries(data);
    if (!entries.length)
        return _jsx("span", { className: "muted", children: "none" });
    return (_jsx("span", { className: "flex flex-wrap gap-1", children: entries.map(([k, n]) => (_jsxs(Badge, { tone: /FAIL/.test(k) ? "red" : "gray", children: [label(k), ": ", n] }, k))) }));
}
function HealthTab() {
    const q = useQuery({ queryKey: ["health", "system"], queryFn: () => api.get("/system/health"), refetchInterval: 30000 });
    if (q.isPending)
        return _jsx(Spinner, {});
    if (q.error)
        return _jsx(ErrorBox, { error: q.error });
    const h = q.data;
    const notCleared = h.models.components.filter((c) => !isCleared(c));
    const diskUsedPct = h.storage.disk_total_bytes ? Math.round((100 * (h.storage.disk_total_bytes - h.storage.disk_free_bytes)) / h.storage.disk_total_bytes) : null;
    return (_jsxs("div", { className: "flex flex-col gap-4", children: [_jsx("div", { className: "flex justify-end", children: _jsxs(Button, { size: "sm", variant: "ghost", onClick: () => q.refetch(), loading: q.isFetching, children: [_jsx(RefreshCw, { className: "h-4 w-4" }), " Refresh"] }) }), !!h.config_problems.length && (_jsxs("div", { role: "alert", className: "rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950 dark:text-red-200", children: [_jsx("div", { className: "mb-1 font-semibold", children: "Configuration problems (must be fixed before production)" }), _jsx("ul", { className: "list-disc pl-5", children: h.config_problems.map((p) => (_jsx("li", { children: p }, p))) })] })), !!notCleared.length && (_jsxs("div", { role: "alert", className: "flex gap-2 rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950 dark:text-red-200", children: [_jsx(ShieldAlert, { className: "h-5 w-5 shrink-0" }), _jsxs("div", { children: [_jsxs("div", { className: "font-semibold", children: [notCleared.length, " AI model component", notCleared.length > 1 ? "s are" : " is", " NOT CLEARED for commercial production use"] }), _jsxs("div", { children: [notCleared.map((c) => `${label(c.role.replace(":", " "))} (${c.name ?? "unknown"})`).join(", "), " \u2014 replace the weights or obtain licence clearance before going live."] })] })] })), h.notifications.is_simulated && (_jsxs(Notice, { children: ["WhatsApp provider is ", _jsx("strong", { children: h.notifications.provider }), " \u2014 messages are ", _jsx("strong", { children: "SIMULATED" }), " and are not delivered to customers."] })), _jsxs("div", { className: "grid gap-4 md:grid-cols-2 xl:grid-cols-3", children: [_jsx(Card, { title: "Server", children: _jsx(KV, { rows: [
                                ["Environment", _jsx(Badge, { tone: h.server.environment === "production" ? "green" : "amber", children: h.server.environment })],
                                ["Uptime", seconds(h.server.uptime_seconds)],
                                ["Live clients", h.server.websocket_clients],
                                ["Python", h.server.python],
                                ["Platform", _jsx("span", { className: "text-xs", children: h.server.platform })],
                                ["Server time", dateTime(h.server.time_utc)],
                            ] }) }), _jsx(Card, { title: "Database & storage", children: _jsx(KV, { rows: [
                                ["Database", _jsx(Badge, { tone: h.database.ok ? "green" : "red", children: h.database.ok ? "OK" : "Error" })],
                                ["Engine", h.database.engine],
                                ["Latency", `${h.database.latency_ms} ms`],
                                ["Staff accounts", h.database.users],
                                ["Storage", h.storage.backend],
                                ["Media stored", bytes(h.storage.used_bytes)],
                                [
                                    "Disk free",
                                    _jsxs("span", { className: clsx(diskUsedPct != null && diskUsedPct >= 90 && "font-semibold text-red-600"), children: [bytes(h.storage.disk_free_bytes), " of ", bytes(h.storage.disk_total_bytes), diskUsedPct != null && ` (${diskUsedPct}% used)`] }),
                                ],
                            ] }) }), _jsx(Card, { title: "Background work", children: _jsx(KV, { rows: [
                                ["Scheduler", h.scheduler.enabled ? `On, every ${h.scheduler.interval_seconds} s` : _jsx(Badge, { tone: "amber", children: "Off" })],
                                ["Active jobs", h.jobs.active],
                                ["Jobs", _jsx(Counts, { data: h.jobs.by_status })],
                                [
                                    "WhatsApp",
                                    _jsxs("span", { className: "flex flex-wrap items-center gap-1", children: [h.notifications.provider, h.notifications.is_simulated ? _jsx(Badge, { tone: "amber", children: "SIMULATED" }) : _jsx(Badge, { tone: "green", children: "Live" })] }),
                                ],
                                ["Messages", _jsx(Counts, { data: h.notifications.by_status })],
                            ] }) })] }), _jsxs(Card, { title: "AI models", padded: false, actions: _jsxs(_Fragment, { children: [_jsx(Badge, { tone: h.models.ready ? "green" : "red", children: h.models.ready ? "Ready" : "Not ready" }), h.models.load_seconds != null && _jsxs("span", { className: "muted text-xs", children: ["loaded in ", h.models.load_seconds.toFixed(1), " s"] })] }), children: [_jsxs("div", { className: "muted px-4 pt-3 text-xs", children: ["ONNX runtime ", h.models.runtime.onnxruntime ?? "unavailable", !!h.models.runtime.providers.length && ` · ${h.models.runtime.providers.join(", ")}`, h.models.runtime.error && _jsxs("span", { className: "text-red-600", children: [" \u00B7 ", h.models.runtime.error] })] }), _jsx(Table, { head: ["Component", "Model", "Loaded", "Licence", "Commercial use"], children: h.models.components.map((c) => {
                            const ok = isCleared(c);
                            return (_jsxs("tr", { className: clsx(!ok && "bg-red-50 dark:bg-red-950/40"), children: [_jsx("td", { className: "font-medium whitespace-nowrap", children: label(c.role.replace(":", " ")) }), _jsxs("td", { children: [_jsx("div", { className: "font-mono text-xs", children: c.name ?? "—" }), c.error && _jsx("div", { className: "text-xs text-red-600", children: c.error })] }), _jsx("td", { children: c.loaded ? _jsx(Badge, { tone: "green", children: "Loaded" }) : _jsx(Badge, { tone: "red", children: "Not loaded" }) }), _jsxs("td", { className: "max-w-xs text-xs", children: [c.licence, c.source && (_jsx("a", { className: "ml-1 text-blue-700 underline dark:text-blue-300", href: c.source, target: "_blank", rel: "noreferrer noopener", children: "source" }))] }), _jsx("td", { className: "max-w-xs", children: ok ? (_jsx(Badge, { tone: "green", children: c.commercial })) : (_jsxs("span", { className: "inline-flex items-start gap-1 text-sm font-semibold text-red-700 dark:text-red-300", children: [_jsx(ShieldAlert, { className: "mt-0.5 h-4 w-4 shrink-0" }), " ", c.commercial] })) })] }, c.role));
                        }) })] }), _jsx(Card, { title: "Cameras & sources", padded: false, actions: _jsx(Link, { className: "text-sm text-blue-700 underline dark:text-blue-300", to: "/sources", children: "Manage" }), children: _jsx(Table, { head: ["Source", "Role", "Kind", "Status", "Last seen", "Last event", "Stream"], empty: !h.sources.length, children: h.sources.map((s) => (_jsxs("tr", { children: [_jsxs("td", { children: [_jsx("div", { className: "font-medium", children: s.name }), _jsx("div", { className: "muted font-mono text-xs", children: s.code })] }), _jsx("td", { className: "text-xs", children: label(s.role) }), _jsx("td", { className: "text-xs", children: s.kind }), _jsxs("td", { children: [_jsx(Badge, { tone: s.enabled ? sourceStatusTone(s.status) : "gray", children: s.enabled ? s.status : "DISABLED" }), s.status_message && _jsx("div", { className: "muted mt-0.5 text-xs", children: s.status_message })] }), _jsx("td", { className: "whitespace-nowrap", children: s.last_seen_seconds == null ? "never" : `${seconds(s.last_seen_seconds)} ago` }), _jsx("td", { className: "whitespace-nowrap", children: dateTime(s.last_event_at) }), _jsx("td", { className: "text-xs", children: s.stream ? (_jsxs(_Fragment, { children: [s.stream.running ? _jsx(Badge, { tone: "green", children: "Running" }) : _jsx(Badge, { tone: "gray", children: "Stopped" }), " ", s.stream.frames, " frames, ", s.stream.events, " events", s.stream.last_error && _jsx("div", { className: "text-red-600", children: s.stream.last_error })] })) : (_jsx("span", { className: "muted", children: "\u2014" })) })] }, s.id))) }) })] }));
}
const LEVEL_TONE = { DEBUG: "gray", INFO: "blue", WARNING: "amber", ERROR: "red", CRITICAL: "red" };
function LogsTab() {
    const [level, setLevel] = useState("INFO");
    const q = useQuery({ queryKey: ["health", "logs", level], queryFn: () => api.get("/system/logs", { level, limit: 500 }), refetchInterval: 15000 });
    return (_jsx(Card, { title: "Recent application logs", padded: false, actions: _jsxs(_Fragment, { children: [_jsx(Select, { value: level, onChange: (e) => setLevel(e.target.value), "aria-label": "Minimum level", className: "h-8", children: ["DEBUG", "INFO", "WARNING", "ERROR"].map((l) => (_jsxs("option", { value: l, children: [l, " and above"] }, l))) }), _jsxs(Button, { size: "sm", variant: "ghost", onClick: () => q.refetch(), loading: q.isFetching, children: [_jsx(RefreshCw, { className: "h-4 w-4" }), " Refresh"] })] }), children: q.isPending ? (_jsx(Spinner, {})) : q.error ? (_jsx("div", { className: "p-4", children: _jsx(ErrorBox, { error: q.error }) })) : !q.data.length ? (_jsx(Empty, { children: "No log entries at this level since the server started." })) : (_jsx("ul", { className: "divide-y divide-[var(--border)] font-mono text-xs", children: q.data.map((e, i) => (_jsxs("li", { className: "flex flex-col gap-1 px-4 py-2 sm:flex-row sm:gap-3", children: [_jsx("span", { className: "muted shrink-0 whitespace-nowrap", children: dateTime(e.ts) }), _jsx("span", { className: "shrink-0", children: _jsx(Badge, { tone: LEVEL_TONE[e.level] ?? "gray", children: e.level }) }), _jsx("span", { className: "muted shrink-0", children: e.logger }), _jsxs("span", { className: "min-w-0 break-words", children: [e.message, e.exception && _jsx("span", { className: "block text-red-600", children: e.exception })] })] }, `${e.ts}-${i}`))) })) }));
}
function Json({ value }) {
    if (value == null)
        return _jsx("span", { className: "muted", children: "\u2014" });
    const text = typeof value === "string" ? value : JSON.stringify(value);
    return _jsx("code", { className: "block max-w-xs text-xs break-all whitespace-pre-wrap", children: text.length > 400 ? text.slice(0, 400) + "…" : text });
}
function AuditTab() {
    const LIMIT = 50;
    const [f, setF] = useState({ action: "", entity: "", date_from: "", date_to: "" });
    const [offset, setOffset] = useState(0);
    const q = useQuery({
        queryKey: ["audit", f, offset],
        queryFn: () => api.get("/audit", { ...f, limit: LIMIT, offset }),
        placeholderData: (prev) => prev,
    });
    const set = (k, v) => {
        setF((p) => ({ ...p, [k]: v }));
        setOffset(0);
    };
    return (_jsxs(Card, { title: "Audit log", padded: false, children: [_jsxs("div", { className: "grid gap-3 border-b border-[var(--border)] p-4 sm:grid-cols-2 lg:grid-cols-4", children: [_jsx(Field, { label: "Action starts with", children: _jsx(Input, { value: f.action, onChange: (e) => set("action", e.target.value.trim()), placeholder: "e.g. visit. or settings" }) }), _jsx(Field, { label: "Entity", children: _jsx(Input, { value: f.entity, onChange: (e) => set("entity", e.target.value.trim()), placeholder: "e.g. visit, bill, user" }) }), _jsx(Field, { label: "From", children: _jsx(Input, { type: "date", value: f.date_from, onChange: (e) => set("date_from", e.target.value) }) }), _jsx(Field, { label: "To", children: _jsx(Input, { type: "date", value: f.date_to, onChange: (e) => set("date_to", e.target.value) }) })] }), q.isPending ? (_jsx(Spinner, {})) : q.error ? (_jsx("div", { className: "p-4", children: _jsx(ErrorBox, { error: q.error }) })) : (_jsxs(_Fragment, { children: [_jsx(Table, { head: ["When", "Who", "Action", "Entity", "Before", "After", "Reason"], empty: !q.data.items.length, children: q.data.items.map((a) => (_jsxs("tr", { className: "align-top", children: [_jsx("td", { className: "whitespace-nowrap", children: dateTime(a.created_at) }), _jsxs("td", { children: [a.actor_label, a.ip && _jsx("div", { className: "muted text-xs", children: a.ip })] }), _jsx("td", { className: "font-mono text-xs whitespace-nowrap", children: a.action }), _jsx("td", { className: "text-xs whitespace-nowrap", children: a.entity === "visit" && a.entity_id ? (_jsxs(Link, { className: "text-blue-700 underline dark:text-blue-300", to: `/visits/${a.entity_id}`, children: ["visit #", a.entity_id] })) : (_jsxs(_Fragment, { children: [a.entity, a.entity_id && ` #${a.entity_id}`] })) }), _jsx("td", { children: _jsx(Json, { value: a.old_value }) }), _jsx("td", { children: _jsx(Json, { value: a.new_value }) }), _jsx("td", { className: "max-w-xs text-xs", children: a.reason ?? _jsx("span", { className: "muted", children: "\u2014" }) })] }, a.id))) }), _jsx(Pager, { total: q.data.total, limit: LIMIT, offset: offset, onChange: setOffset })] }))] }));
}
