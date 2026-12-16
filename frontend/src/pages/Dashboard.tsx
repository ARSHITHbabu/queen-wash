/** Owner home: what is on site right now, today's numbers, open alerts and shortcuts. */
import { useQuery } from "@tanstack/react-query";
import { Activity, BarChart3, Bell, Camera, ClipboardCheck, Receipt, Settings as SettingsIcon, Users, type LucideIcon } from "lucide-react";
import { Link } from "react-router";
import { api } from "../api/client";
import { Card, ErrorBox, Notice, PageHeader, Spinner, Stat } from "../components/ui";
import { dateTime, duration, rupees, todayIST } from "../lib/format";
import { Delta, DurationKpi, Kpi, type KpiResponse } from "./Analytics";
import { AlertList } from "./Health";

interface Live {
  on_site: number;
  waiting: number;
  in_wash: number;
  bay1: number;
  bay2: number;
  wash_completed: number;
  ready_not_collected: number;
  by_location: Record<string, number>;
  needs_review: number;
  unregistered_open: number;
  open_alerts: number;
  longest_ready_minutes: number | null;
}

const LINKS: { to: string; label: string; icon: LucideIcon }[] = [
  { to: "/board", label: "Live tracking", icon: Activity },
  { to: "/review", label: "Review queue", icon: ClipboardCheck },
  { to: "/billing", label: "Billing", icon: Receipt },
  { to: "/customers", label: "Customers", icon: Users },
  { to: "/analytics", label: "Reports", icon: BarChart3 },
  { to: "/sources", label: "Cameras", icon: Camera },
  { to: "/health", label: "System health", icon: Bell },
  { to: "/settings", label: "Settings", icon: SettingsIcon },
];

function LiveTile({ to, label, value, sub, tone }: { to: string; label: string; value: number | string; sub?: string; tone?: "red" | "amber" | "green" }) {
  return (
    <Link to={to} className="rounded-xl focus-visible:outline-2 [&>div]:h-full [&>div]:transition-colors [&>div:hover]:bg-[var(--panel-2)]">
      <Stat label={label} value={value} sub={sub} tone={tone} />
    </Link>
  );
}

export default function Dashboard() {
  const today = todayIST();
  const live = useQuery({ queryKey: ["live"], queryFn: () => api.get<Live>("/analytics/live"), refetchInterval: 60000 });
  const kpis = useQuery({ queryKey: ["kpis", today, today], queryFn: () => api.get<KpiResponse>("/analytics/kpis", { start: today, end: today }), refetchInterval: 120000 });
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api.get<{ values: Record<string, unknown> }>("/settings") });
  const aiOff = settings.data?.values["recognition.enabled"] === false;

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6">
      <PageHeader title="Dashboard" sub={`Today, ${new Date().toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata", weekday: "long", day: "numeric", month: "long" })}`} />

      {aiOff && (
        <Notice>
          AI number-plate recognition is <strong>switched off</strong>. Staff are recording vehicles manually; turn it back on in{" "}
          <Link to="/settings" className="underline">
            Settings
          </Link>
          .
        </Notice>
      )}

      <section aria-labelledby="live-h">
        <h2 id="live-h" className="mb-2 text-sm font-semibold">
          Right now
        </h2>
        {live.isPending ? (
          <Spinner />
        ) : live.error ? (
          <ErrorBox error={live.error} />
        ) : (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-8">
            <LiveTile to="/board" label="On site" value={live.data.on_site} />
            <LiveTile to="/board" label="Waiting" value={live.data.waiting} />
            <LiveTile to="/board" label="Bay 1" value={live.data.bay1} sub="washing" />
            <LiveTile to="/board" label="Bay 2" value={live.data.bay2} sub="washing" />
            <LiveTile to="/board" label="Wash complete" value={live.data.wash_completed} sub="not yet ready" />
            <LiveTile
              to="/board"
              label="Ready, not collected"
              value={live.data.ready_not_collected}
              sub={live.data.longest_ready_minutes != null ? `longest ${duration(live.data.longest_ready_minutes)}` : undefined}
              tone={live.data.ready_not_collected ? "green" : undefined}
            />
            <LiveTile to="/review" label="Needs review" value={live.data.needs_review} tone={live.data.needs_review ? "amber" : undefined} />
            <LiveTile to="/health?tab=alerts" label="Open alerts" value={live.data.open_alerts} tone={live.data.open_alerts ? "red" : undefined} />
          </div>
        )}
      </section>

      <section aria-labelledby="today-h">
        <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="today-h" className="text-sm font-semibold">
            Today so far <span className="muted font-normal">(compared with yesterday)</span>
          </h2>
          <Link to="/analytics" className="text-sm text-blue-700 underline dark:text-blue-300">
            Full reports
          </Link>
        </div>
        {kpis.isPending ? (
          <Spinner />
        ) : kpis.error ? (
          <ErrorBox error={kpis.error} />
        ) : (
          (() => {
            const { current: c, previous: p } = kpis.data;
            return (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
                <Kpi label="Arrivals" value={c.arrivals} delta={<Delta cur={c.arrivals} prev={p.arrivals} />} />
                <Kpi label="Vehicles washed" value={c.vehicles_washed} delta={<Delta cur={c.vehicles_washed} prev={p.vehicles_washed} />} />
                <Kpi
                  label="Revenue"
                  value={rupees(c.revenue_paise)}
                  sub={`${c.bills_paid} bill${c.bills_paid === 1 ? "" : "s"} paid`}
                  delta={<Delta cur={c.revenue_paise} prev={p.revenue_paise} kind="paise" />}
                />
                <DurationKpi label="Avg wait before wash" cur={c.wait_minutes} prev={p.wait_minutes} />
                <DurationKpi label="Avg wash time" cur={c.wash_minutes} prev={p.wash_minutes} />
              </div>
            );
          })()
        )}
      </section>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Open alerts" className="lg:col-span-2" actions={<Link to="/health?tab=alerts" className="text-sm text-blue-700 underline dark:text-blue-300">All alerts</Link>}>
          <AlertList limit={8} compact />
        </Card>
        <Card title="Quick links">
          <nav className="grid grid-cols-2 gap-2" aria-label="Quick links">
            {LINKS.map((l) => (
              <Link key={l.to} to={l.to} className="flex min-h-12 items-center gap-2 rounded-lg border border-[var(--border)] px-3 text-sm font-medium hover:bg-[var(--panel-2)]">
                <l.icon className="h-4 w-4 shrink-0" /> {l.label}
              </Link>
            ))}
          </nav>
          {live.dataUpdatedAt > 0 && <p className="muted mt-3 text-xs">Live counts updated {dateTime(new Date(live.dataUpdatedAt).toISOString())}</p>}
        </Card>
      </div>
    </div>
  );
}
