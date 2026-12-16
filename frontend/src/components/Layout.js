import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Activity, BarChart3, Bell, Camera, Car, ClipboardCheck, History, KeyRound, LayoutDashboard, LogOut, Menu, MessageSquare, Receipt, ScanLine, Settings, Users, Wifi, WifiOff, X, } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { api, errorMessage } from "../api/client";
import { Button, Field, Input, Modal } from "./ui";
import { useAuth } from "../lib/auth";
import { connectLive } from "../lib/realtime";
export const NAV = [
    { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard, roles: ["OWNER"] },
    { to: "/board", label: "Live tracking", icon: Activity, roles: ["OWNER", "COUNTER", "BAY"] },
    { to: "/review", label: "Review queue", icon: ClipboardCheck, roles: ["OWNER", "COUNTER", "BAY"], badge: "review" },
    { to: "/recognition", label: "AI recognition", icon: ScanLine, roles: ["OWNER", "COUNTER"] },
    { to: "/sources", label: "Cameras & sources", icon: Camera, roles: ["OWNER", "COUNTER", "BAY"] },
    { to: "/customers", label: "Customers", icon: Users, roles: ["OWNER", "COUNTER"] },
    { to: "/vehicles", label: "Vehicles", icon: Car, roles: ["OWNER", "COUNTER", "BAY"] },
    { to: "/visits", label: "Visit history", icon: History, roles: ["OWNER", "COUNTER", "BAY"] },
    { to: "/billing", label: "Billing", icon: Receipt, roles: ["OWNER", "COUNTER"] },
    { to: "/notifications", label: "Notifications", icon: MessageSquare, roles: ["OWNER", "COUNTER"] },
    { to: "/analytics", label: "Reports", icon: BarChart3, roles: ["OWNER"] },
    { to: "/settings", label: "Settings", icon: Settings, roles: ["OWNER"] },
    { to: "/health", label: "System health", icon: Bell, roles: ["OWNER"] },
];
export function homeFor(role) {
    return role === "OWNER" ? "/dashboard" : "/board";
}
export default function Layout() {
    const { user, logout } = useAuth();
    const qc = useQueryClient();
    const [live, setLive] = useState("connecting");
    const [menuOpen, setMenuOpen] = useState(false);
    const loc = useLocation();
    useEffect(() => connectLive(qc, setLive), [qc]);
    useEffect(() => setMenuOpen(false), [loc.pathname]);
    const review = useQuery({ queryKey: ["review", "count"], queryFn: () => api.get("/review/count"), refetchInterval: 60000 });
    if (!user)
        return null;
    const items = NAV.filter((n) => n.roles.includes(user.role));
    const nav = (_jsx("nav", { className: "flex flex-col gap-0.5 p-2", "aria-label": "Main", children: items.map((n) => (_jsxs(NavLink, { to: n.to, className: ({ isActive }) => clsx("flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm font-medium", isActive ? "bg-brand text-white" : "hover:bg-[var(--panel-2)]"), children: [_jsx(n.icon, { className: "h-5 w-5 shrink-0" }), _jsx("span", { className: "flex-1", children: n.label }), n.badge === "review" && !!review.data?.open && _jsx("span", { className: "rounded-full bg-red-600 px-2 text-xs text-white", children: review.data.open })] }, n.to))) }));
    return (_jsxs("div", { className: "flex h-full", children: [_jsxs("aside", { className: "hidden w-60 shrink-0 flex-col border-r border-[var(--border)] bg-[var(--panel)] lg:flex", children: [_jsx(Brand, {}), _jsx("div", { className: "flex-1 overflow-y-auto", children: nav }), _jsx(UserBox, { name: user.name, role: user.role, onLogout: logout })] }), menuOpen && (_jsx("div", { className: "fixed inset-0 z-40 bg-black/40 lg:hidden", onClick: () => setMenuOpen(false), children: _jsxs("aside", { className: "flex h-full w-64 flex-col bg-[var(--panel)]", onClick: (e) => e.stopPropagation(), children: [_jsxs("div", { className: "flex items-center justify-between pr-2", children: [_jsx(Brand, {}), _jsx("button", { onClick: () => setMenuOpen(false), "aria-label": "Close menu", className: "p-2", children: _jsx(X, { className: "h-5 w-5" }) })] }), _jsx("div", { className: "flex-1 overflow-y-auto", children: nav }), _jsx(UserBox, { name: user.name, role: user.role, onLogout: logout })] }) })), _jsxs("div", { className: "flex min-w-0 flex-1 flex-col", children: [_jsxs("header", { className: "flex h-14 shrink-0 items-center gap-3 border-b border-[var(--border)] bg-[var(--panel)] px-4", children: [_jsx("button", { className: "lg:hidden", onClick: () => setMenuOpen(true), "aria-label": "Open menu", children: _jsx(Menu, { className: "h-6 w-6" }) }), _jsx("div", { className: "flex-1" }), _jsx(LiveIndicator, { state: live })] }), _jsx("main", { className: "min-w-0 flex-1 overflow-y-auto p-4 lg:p-6", children: _jsx(Outlet, {}) })] })] }));
}
function Brand() {
    return (_jsxs("div", { className: "flex h-14 items-center gap-2 px-4", children: [_jsx("img", { src: "/favicon.svg", alt: "", className: "h-7 w-7" }), _jsx("span", { className: "font-semibold", children: "Queen Wash" })] }));
}
function UserBox({ name, role, onLogout }) {
    const [pwOpen, setPwOpen] = useState(false);
    return (_jsxs("div", { className: "flex items-center gap-2 border-t border-[var(--border)] p-3", children: [_jsxs("div", { className: "min-w-0 flex-1", children: [_jsx("div", { className: "truncate text-sm font-medium", children: name }), _jsx("div", { className: "muted text-xs", children: role.toLowerCase() })] }), _jsx("button", { onClick: () => setPwOpen(true), className: "rounded-lg p-2 hover:bg-[var(--panel-2)]", title: "Change password", "aria-label": "Change password", children: _jsx(KeyRound, { className: "h-5 w-5" }) }), _jsx("button", { onClick: onLogout, className: "rounded-lg p-2 hover:bg-[var(--panel-2)]", title: "Sign out", "aria-label": "Sign out", children: _jsx(LogOut, { className: "h-5 w-5" }) }), pwOpen && _jsx(PasswordModal, { onClose: () => setPwOpen(false) })] }));
}
function PasswordModal({ onClose }) {
    const [current, setCurrent] = useState("");
    const [next, setNext] = useState("");
    const [confirm, setConfirm] = useState("");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState(null);
    const [done, setDone] = useState(false);
    const mismatch = confirm.length > 0 && next !== confirm;
    const submit = async (e) => {
        e.preventDefault();
        if (next.length < 8 || next !== confirm)
            return;
        setBusy(true);
        setError(null);
        try {
            await api.post("/auth/password", { current_password: current, new_password: next });
            setDone(true);
        }
        catch (err) {
            setError(errorMessage(err));
        }
        finally {
            setBusy(false);
        }
    };
    return (_jsx(Modal, { open: true, onClose: onClose, title: "Change password", children: done ? (_jsxs("div", { className: "space-y-4", children: [_jsx("p", { className: "text-sm", children: "Your password has been changed." }), _jsx("div", { className: "flex justify-end", children: _jsx(Button, { variant: "primary", onClick: onClose, children: "Close" }) })] })) : (_jsxs("form", { onSubmit: submit, className: "space-y-3", children: [_jsx(Field, { label: "Current password", children: _jsx(Input, { type: "password", autoComplete: "current-password", value: current, onChange: (e) => setCurrent(e.target.value), required: true, className: "w-full" }) }), _jsx(Field, { label: "New password", hint: "At least 8 characters", children: _jsx(Input, { type: "password", autoComplete: "new-password", minLength: 8, value: next, onChange: (e) => setNext(e.target.value), required: true, className: "w-full" }) }), _jsx(Field, { label: "Repeat new password", error: mismatch ? "Passwords do not match" : null, children: _jsx(Input, { type: "password", autoComplete: "new-password", value: confirm, onChange: (e) => setConfirm(e.target.value), required: true, className: "w-full" }) }), error && _jsx("p", { className: "text-sm text-red-600", role: "alert", children: error }), _jsxs("div", { className: "flex justify-end gap-2", children: [_jsx(Button, { type: "button", onClick: onClose, children: "Cancel" }), _jsx(Button, { type: "submit", variant: "primary", loading: busy, disabled: !current || next.length < 8 || next !== confirm, children: "Change password" })] })] })) }));
}
function LiveIndicator({ state }) {
    const map = {
        live: { icon: Wifi, text: "Live", cls: "text-emerald-600" },
        connecting: { icon: Wifi, text: "Connecting…", cls: "text-amber-600" },
        offline: { icon: WifiOff, text: "Offline – retrying", cls: "text-red-600" },
    }[state];
    return (_jsxs("span", { className: clsx("flex items-center gap-1.5 text-xs font-medium", map.cls), title: "Real-time updates", children: [_jsx(map.icon, { className: "h-4 w-4" }), " ", map.text] }));
}
