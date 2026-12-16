import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
/** Owner home: what is on site right now, today's numbers, open alerts and shortcuts. */
import { useQuery } from "@tanstack/react-query";
import { Activity, BarChart3, Bell, Camera, ClipboardCheck, Receipt, Settings as SettingsIcon, Users } from "lucide-react";
import { Link } from "react-router";
import { api } from "../api/client";
import { Card, ErrorBox, Notice, PageHeader, Spinner, Stat } from "../components/ui";
import { dateTime, duration, rupees, todayIST } from "../lib/format";
import { Delta, DurationKpi, Kpi } from "./Analytics";
import { AlertList } from "./Health";
const LINKS = [
    { to: "/board", label: "Live tracking", icon: Activity },
    { to: "/review", label: "Review queue", icon: ClipboardCheck },
    { to: "/billing", label: "Billing", icon: Receipt },
    { to: "/customers", label: "Customers", icon: Users },
    { to: "/analytics", label: "Reports", icon: BarChart3 },
    { to: "/sources", label: "Cameras", icon: Camera },
    { to: "/health", label: "System health", icon: Bell },
    { to: "/settings", label: "Settings", icon: SettingsIcon },
];
function LiveTile({ to, label, value, sub, tone }) {
    return (_jsx(Link, { to: to, className: "rounded-xl focus-visible:outline-2 [&>div]:h-full [&>div]:transition-colors [&>div:hover]:bg-[var(--panel-2)]", children: _jsx(Stat, { label: label, value: value, sub: sub, tone: tone }) }));
}
export default function Dashboard() {
    const today = todayIST();
    const live = useQuery({ queryKey: ["live"], queryFn: () => api.get("/analytics/live"), refetchInterval: 60000 });
    const kpis = useQuery({ queryKey: ["kpis", today, today], queryFn: () => api.get("/analytics/kpis", { start: today, end: today }), refetchInterval: 120000 });
    const settings = useQuery({ queryKey: ["settings"], queryFn: () => api.get("/settings") });
    const aiOff = settings.data?.values["recognition.enabled"] === false;
    return (_jsxs("div", { className: "mx-auto flex max-w-7xl flex-col gap-6", children: [_jsx(PageHeader, { title: "Dashboard", sub: `Today, ${new Date().toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata", weekday: "long", day: "numeric", month: "long" })}` }), aiOff && (_jsxs(Notice, { children: ["AI number-plate recognition is ", _jsx("strong", { children: "switched off" }), ". Staff are recording vehicles manually; turn it back on in", " ", _jsx(Link, { to: "/settings", className: "underline", children: "Settings" }), "."] })), _jsxs("section", { "aria-labelledby": "live-h", children: [_jsx("h2", { id: "live-h", className: "mb-2 text-sm font-semibold", children: "Right now" }), live.isPending ? (_jsx(Spinner, {})) : live.error ? (_jsx(ErrorBox, { error: live.error })) : (_jsxs("div", { className: "grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-8", children: [_jsx(LiveTile, { to: "/board", label: "On site", value: live.data.on_site }), _jsx(LiveTile, { to: "/board", label: "Waiting", value: live.data.waiting }), _jsx(LiveTile, { to: "/board", label: "Bay 1", value: live.data.bay1, sub: "washing" }), _jsx(LiveTile, { to: "/board", label: "Bay 2", value: live.data.bay2, sub: "washing" }), _jsx(LiveTile, { to: "/board", label: "Wash complete", value: live.data.wash_completed, sub: "not yet ready" }), _jsx(LiveTile, { to: "/board", label: "Ready, not collected", value: live.data.ready_not_collected, sub: live.data.longest_ready_minutes != null ? `longest ${duration(live.data.longest_ready_minutes)}` : undefined, tone: live.data.ready_not_collected ? "green" : undefined }), _jsx(LiveTile, { to: "/review", label: "Needs review", value: live.data.needs_review, tone: live.data.needs_review ? "amber" : undefined }), _jsx(LiveTile, { to: "/health?tab=alerts", label: "Open alerts", value: live.data.open_alerts, tone: live.data.open_alerts ? "red" : undefined })] }))] }), _jsxs("section", { "aria-labelledby": "today-h", children: [_jsxs("div", { className: "mb-2 flex flex-wrap items-baseline justify-between gap-2", children: [_jsxs("h2", { id: "today-h", className: "text-sm font-semibold", children: ["Today so far ", _jsx("span", { className: "muted font-normal", children: "(compared with yesterday)" })] }), _jsx(Link, { to: "/analytics", className: "text-sm text-blue-700 underline dark:text-blue-300", children: "Full reports" })] }), kpis.isPending ? (_jsx(Spinner, {})) : kpis.error ? (_jsx(ErrorBox, { error: kpis.error })) : ((() => {
                        const { current: c, previous: p } = kpis.data;
                        return (_jsxs("div", { className: "grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5", children: [_jsx(Kpi, { label: "Arrivals", value: c.arrivals, delta: _jsx(Delta, { cur: c.arrivals, prev: p.arrivals }) }), _jsx(Kpi, { label: "Vehicles washed", value: c.vehicles_washed, delta: _jsx(Delta, { cur: c.vehicles_washed, prev: p.vehicles_washed }) }), _jsx(Kpi, { label: "Revenue", value: rupees(c.revenue_paise), sub: `${c.bills_paid} bill${c.bills_paid === 1 ? "" : "s"} paid`, delta: _jsx(Delta, { cur: c.revenue_paise, prev: p.revenue_paise, kind: "paise" }) }), _jsx(DurationKpi, { label: "Avg wait before wash", cur: c.wait_minutes, prev: p.wait_minutes }), _jsx(DurationKpi, { label: "Avg wash time", cur: c.wash_minutes, prev: p.wash_minutes })] }));
                    })())] }), _jsxs("div", { className: "grid gap-4 lg:grid-cols-3", children: [_jsx(Card, { title: "Open alerts", className: "lg:col-span-2", actions: _jsx(Link, { to: "/health?tab=alerts", className: "text-sm text-blue-700 underline dark:text-blue-300", children: "All alerts" }), children: _jsx(AlertList, { limit: 8, compact: true }) }), _jsxs(Card, { title: "Quick links", children: [_jsx("nav", { className: "grid grid-cols-2 gap-2", "aria-label": "Quick links", children: LINKS.map((l) => (_jsxs(Link, { to: l.to, className: "flex min-h-12 items-center gap-2 rounded-lg border border-[var(--border)] px-3 text-sm font-medium hover:bg-[var(--panel-2)]", children: [_jsx(l.icon, { className: "h-4 w-4 shrink-0" }), " ", l.label] }, l.to))) }), live.dataUpdatedAt > 0 && _jsxs("p", { className: "muted mt-3 text-xs", children: ["Live counts updated ", dateTime(new Date(live.dataUpdatedAt).toISOString())] })] })] })] }));
}
