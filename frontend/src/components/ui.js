import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
/** Small UI kit. Touch-friendly (48 px targets on "lg" buttons used by bay tablets). */
import clsx from "clsx";
import { Loader2, X } from "lucide-react";
import { useEffect } from "react";
import { errorMessage } from "../api/client";
export function Button({ variant = "secondary", size = "md", loading, className, children, ...rest }) {
    return (_jsxs("button", { ...rest, disabled: rest.disabled || loading, className: clsx("inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50", size === "sm" && "h-8 px-3 text-sm", size === "md" && "h-10 px-4 text-sm", size === "lg" && "h-12 px-5 text-base", variant === "primary" && "bg-brand text-white hover:bg-brand-600", variant === "success" && "bg-emerald-600 text-white hover:bg-emerald-700", variant === "danger" && "bg-red-600 text-white hover:bg-red-700", variant === "secondary" && "border border-[var(--border)] bg-[var(--panel)] hover:bg-[var(--panel-2)]", variant === "ghost" && "hover:bg-[var(--panel-2)]", className), children: [loading && _jsx(Loader2, { className: "h-4 w-4 animate-spin", "aria-hidden": true }), children] }));
}
export function Card({ title, actions, children, className, padded = true }) {
    return (_jsxs("section", { className: clsx("panel", className), children: [(title || actions) && (_jsxs("header", { className: "flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] px-4 py-3", children: [_jsx("h2", { className: "text-sm font-semibold", children: title }), _jsx("div", { className: "flex flex-wrap items-center gap-2", children: actions })] })), _jsx("div", { className: clsx(padded && "p-4"), children: children })] }));
}
const TONES = {
    gray: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200",
    blue: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-200",
    green: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
    amber: "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200",
    red: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-200",
    violet: "bg-violet-100 text-violet-800 dark:bg-violet-950 dark:text-violet-200",
    cyan: "bg-cyan-100 text-cyan-800 dark:bg-cyan-950 dark:text-cyan-200",
};
export function Badge({ tone = "gray", children, title }) {
    return (_jsx("span", { title: title, className: clsx("inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium whitespace-nowrap", TONES[tone]), children: children }));
}
export function Field({ label, hint, error, children, className }) {
    return (_jsxs("label", { className: clsx("flex flex-col gap-1 text-sm", className), children: [_jsx("span", { className: "font-medium", children: label }), children, hint && !error && _jsx("span", { className: "muted text-xs", children: hint }), error && _jsx("span", { className: "text-xs text-red-600", children: error })] }));
}
export const Input = ({ className, ...p }) => _jsx("input", { ...p, className: clsx("h-10 px-3 text-sm", className) });
export const Select = ({ className, children, ...p }) => (_jsx("select", { ...p, className: clsx("h-10 px-2 text-sm", className), children: children }));
export const Textarea = ({ className, ...p }) => _jsx("textarea", { ...p, className: clsx("min-h-20 p-3 text-sm", className) });
export function Checkbox({ label, checked, onChange, disabled }) {
    return (_jsxs("label", { className: "flex min-h-10 cursor-pointer items-center gap-2 text-sm", children: [_jsx("input", { type: "checkbox", className: "h-5 w-5", checked: checked, disabled: disabled, onChange: (e) => onChange(e.target.checked) }), _jsx("span", { children: label })] }));
}
export function Spinner({ label = "Loading…" }) {
    return (_jsxs("div", { className: "muted flex items-center gap-2 p-6 text-sm", role: "status", children: [_jsx(Loader2, { className: "h-4 w-4 animate-spin" }), " ", label] }));
}
export function Empty({ children }) {
    return _jsx("div", { className: "muted p-6 text-center text-sm", children: children });
}
export function ErrorBox({ error, className }) {
    if (!error)
        return null;
    return (_jsx("div", { role: "alert", className: clsx("rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950 dark:text-red-200", className), children: errorMessage(error) }));
}
export function Notice({ tone = "amber", children }) {
    const c = {
        amber: "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-100",
        blue: "border-blue-300 bg-blue-50 text-blue-900 dark:border-blue-900 dark:bg-blue-950 dark:text-blue-100",
        green: "border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-900 dark:bg-emerald-950 dark:text-emerald-100",
    }[tone];
    return _jsx("div", { className: clsx("rounded-lg border p-3 text-sm", c), children: children });
}
export function Modal({ open, onClose, title, children, wide }) {
    useEffect(() => {
        if (!open)
            return;
        const h = (e) => e.key === "Escape" && onClose();
        window.addEventListener("keydown", h);
        return () => window.removeEventListener("keydown", h);
    }, [open, onClose]);
    if (!open)
        return null;
    return (_jsx("div", { className: "fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-4 sm:items-center", onMouseDown: onClose, children: _jsxs("div", { role: "dialog", "aria-modal": "true", className: clsx("panel w-full shadow-xl", wide ? "max-w-4xl" : "max-w-lg"), onMouseDown: (e) => e.stopPropagation(), children: [_jsxs("div", { className: "flex items-center justify-between border-b border-[var(--border)] px-4 py-3", children: [_jsx("h2", { className: "font-semibold", children: title }), _jsx("button", { className: "rounded p-1 hover:bg-[var(--panel-2)]", onClick: onClose, "aria-label": "Close", children: _jsx(X, { className: "h-5 w-5" }) })] }), _jsx("div", { className: "max-h-[80vh] overflow-y-auto p-4", children: children })] }) }));
}
export function Stat({ label, value, sub, tone }) {
    return (_jsxs("div", { className: "panel p-4", children: [_jsx("div", { className: "muted text-xs font-medium tracking-wide uppercase", children: label }), _jsx("div", { className: clsx("mt-1 text-2xl font-semibold", tone === "red" && "text-red-600", tone === "amber" && "text-amber-600", tone === "green" && "text-emerald-600"), children: value }), sub && _jsx("div", { className: "muted mt-1 text-xs", children: sub })] }));
}
export function Tabs({ tabs, value, onChange }) {
    return (_jsx("div", { className: "flex flex-wrap gap-1 border-b border-[var(--border)]", role: "tablist", children: tabs.map((t) => (_jsx("button", { role: "tab", "aria-selected": value === t.id, onClick: () => onChange(t.id), className: clsx("-mb-px border-b-2 px-3 py-2 text-sm font-medium", value === t.id ? "border-brand text-brand dark:text-blue-300" : "muted border-transparent hover:text-[var(--text)]"), children: t.label }, t.id))) }));
}
export function PageHeader({ title, sub, actions }) {
    return (_jsxs("div", { className: "mb-4 flex flex-wrap items-end justify-between gap-3", children: [_jsxs("div", { children: [_jsx("h1", { className: "text-xl font-semibold", children: title }), sub && _jsx("p", { className: "muted mt-0.5 text-sm", children: sub })] }), actions && _jsx("div", { className: "flex flex-wrap gap-2", children: actions })] }));
}
/** Simple responsive table. */
export function Table({ head, children, empty }) {
    return (_jsxs("div", { className: "overflow-x-auto", children: [_jsxs("table", { className: "w-full text-left text-sm", children: [_jsx("thead", { children: _jsx("tr", { className: "muted border-b border-[var(--border)] text-xs uppercase", children: head.map((h, i) => (_jsx("th", { className: "px-3 py-2 font-medium whitespace-nowrap", children: h }, i))) }) }), _jsx("tbody", { className: "[&>tr]:border-b [&>tr]:border-[var(--border)] [&>tr:last-child]:border-0 [&_td]:px-3 [&_td]:py-2", children: children })] }), empty && _jsx(Empty, { children: "Nothing to show." })] }));
}
export function Pager({ total, limit, offset, onChange }) {
    if (total <= limit)
        return null;
    return (_jsxs("div", { className: "flex items-center justify-between gap-2 p-3 text-sm", children: [_jsxs("span", { className: "muted", children: [offset + 1, "\u2013", Math.min(total, offset + limit), " of ", total] }), _jsxs("div", { className: "flex gap-2", children: [_jsx(Button, { size: "sm", disabled: offset === 0, onClick: () => onChange(Math.max(0, offset - limit)), children: "Previous" }), _jsx(Button, { size: "sm", disabled: offset + limit >= total, onClick: () => onChange(offset + limit), children: "Next" })] })] }));
}
