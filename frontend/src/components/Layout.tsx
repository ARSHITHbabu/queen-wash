import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  Activity,
  BarChart3,
  Bell,
  Camera,
  Car,
  ClipboardCheck,
  History,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  Receipt,
  ScanLine,
  Settings,
  Users,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import { useEffect, useState, type ComponentType } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { api, errorMessage } from "../api/client";
import { Button, Field, Input, Modal } from "./ui";
import type { Role } from "../api/types";
import { useAuth } from "../lib/auth";
import { connectLive, type LiveState } from "../lib/realtime";

interface NavItem {
  to: string;
  label: string;
  icon: ComponentType<{ className?: string }>;
  roles: Role[];
  badge?: "review";
}

export const NAV: NavItem[] = [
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

export function homeFor(role: Role) {
  return role === "OWNER" ? "/dashboard" : "/board";
}

export default function Layout() {
  const { user, logout } = useAuth();
  const qc = useQueryClient();
  const [live, setLive] = useState<LiveState>("connecting");
  const [menuOpen, setMenuOpen] = useState(false);
  const loc = useLocation();
  useEffect(() => connectLive(qc, setLive), [qc]);
  useEffect(() => setMenuOpen(false), [loc.pathname]);
  const review = useQuery({ queryKey: ["review", "count"], queryFn: () => api.get<{ open: number }>("/review/count"), refetchInterval: 60000 });
  if (!user) return null;
  const items = NAV.filter((n) => n.roles.includes(user.role));

  const nav = (
    <nav className="flex flex-col gap-0.5 p-2" aria-label="Main">
      {items.map((n) => (
        <NavLink
          key={n.to}
          to={n.to}
          className={({ isActive }) =>
            clsx("flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm font-medium", isActive ? "bg-brand text-white" : "hover:bg-[var(--panel-2)]")
          }
        >
          <n.icon className="h-5 w-5 shrink-0" />
          <span className="flex-1">{n.label}</span>
          {n.badge === "review" && !!review.data?.open && <span className="rounded-full bg-red-600 px-2 text-xs text-white">{review.data.open}</span>}
        </NavLink>
      ))}
    </nav>
  );

  return (
    <div className="flex h-full">
      <aside className="hidden w-60 shrink-0 flex-col border-r border-[var(--border)] bg-[var(--panel)] lg:flex">
        <Brand />
        <div className="flex-1 overflow-y-auto">{nav}</div>
        <UserBox name={user.name} role={user.role} onLogout={logout} />
      </aside>

      {menuOpen && (
        <div className="fixed inset-0 z-40 bg-black/40 lg:hidden" onClick={() => setMenuOpen(false)}>
          <aside className="flex h-full w-64 flex-col bg-[var(--panel)]" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between pr-2">
              <Brand />
              <button onClick={() => setMenuOpen(false)} aria-label="Close menu" className="p-2">
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto">{nav}</div>
            <UserBox name={user.name} role={user.role} onLogout={logout} />
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center gap-3 border-b border-[var(--border)] bg-[var(--panel)] px-4">
          <button className="lg:hidden" onClick={() => setMenuOpen(true)} aria-label="Open menu">
            <Menu className="h-6 w-6" />
          </button>
          <div className="flex-1" />
          <LiveIndicator state={live} />
        </header>
        <main className="min-w-0 flex-1 overflow-y-auto p-4 lg:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function Brand() {
  return (
    <div className="flex h-14 items-center gap-2 px-4">
      <img src="/favicon.svg" alt="" className="h-7 w-7" />
      <span className="font-semibold">Queen Wash</span>
    </div>
  );
}

function UserBox({ name, role, onLogout }: { name: string; role: string; onLogout: () => void }) {
  const [pwOpen, setPwOpen] = useState(false);
  return (
    <div className="flex items-center gap-2 border-t border-[var(--border)] p-3">
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-medium">{name}</div>
        <div className="muted text-xs">{role.toLowerCase()}</div>
      </div>
      <button onClick={() => setPwOpen(true)} className="rounded-lg p-2 hover:bg-[var(--panel-2)]" title="Change password" aria-label="Change password">
        <KeyRound className="h-5 w-5" />
      </button>
      <button onClick={onLogout} className="rounded-lg p-2 hover:bg-[var(--panel-2)]" title="Sign out" aria-label="Sign out">
        <LogOut className="h-5 w-5" />
      </button>
      {pwOpen && <PasswordModal onClose={() => setPwOpen(false)} />}
    </div>
  );
}

function PasswordModal({ onClose }: { onClose: () => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const mismatch = confirm.length > 0 && next !== confirm;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (next.length < 8 || next !== confirm) return;
    setBusy(true);
    setError(null);
    try {
      await api.post("/auth/password", { current_password: current, new_password: next });
      setDone(true);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open onClose={onClose} title="Change password">
      {done ? (
        <div className="space-y-4">
          <p className="text-sm">Your password has been changed.</p>
          <div className="flex justify-end"><Button variant="primary" onClick={onClose}>Close</Button></div>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-3">
          <Field label="Current password">
            <Input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required className="w-full" />
          </Field>
          <Field label="New password" hint="At least 8 characters">
            <Input type="password" autoComplete="new-password" minLength={8} value={next} onChange={(e) => setNext(e.target.value)} required className="w-full" />
          </Field>
          <Field label="Repeat new password" error={mismatch ? "Passwords do not match" : null}>
            <Input type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required className="w-full" />
          </Field>
          {error && <p className="text-sm text-red-600" role="alert">{error}</p>}
          <div className="flex justify-end gap-2">
            <Button type="button" onClick={onClose}>Cancel</Button>
            <Button type="submit" variant="primary" loading={busy} disabled={!current || next.length < 8 || next !== confirm}>Change password</Button>
          </div>
        </form>
      )}
    </Modal>
  );
}

function LiveIndicator({ state }: { state: LiveState }) {
  const map = {
    live: { icon: Wifi, text: "Live", cls: "text-emerald-600" },
    connecting: { icon: Wifi, text: "Connecting…", cls: "text-amber-600" },
    offline: { icon: WifiOff, text: "Offline – retrying", cls: "text-red-600" },
  }[state];
  return (
    <span className={clsx("flex items-center gap-1.5 text-xs font-medium", map.cls)} title="Real-time updates">
      <map.icon className="h-4 w-4" /> {map.text}
    </span>
  );
}
