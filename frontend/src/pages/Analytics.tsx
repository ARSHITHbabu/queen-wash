/** Owner reports: KPIs with previous-period comparison, charts and exports. Numbers come only from the API. */
import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowDownRight, ArrowUpRight, Download, Minus } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { API, api, qs } from "../api/client";
import type { Stat } from "../api/types";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, PageHeader, Spinner } from "../components/ui";
import { duration, label, rupees, todayIST } from "../lib/format";

// ----------------------------------------------------------------------------- API shapes
export interface Kpis {
  range: { start: string; end: string };
  arrivals: number;
  cancelled: number;
  vehicles_washed: number;
  washed_by_type: Record<string, number>;
  delivered: number;
  unregistered_visits: number;
  revenue_paise: number;
  revenue_by_mode_paise: Record<string, number>;
  bills_paid: number;
  avg_bill_paise: number | null;
  wash_minutes: Stat;
  wait_minutes: Stat;
  on_site_minutes: Stat;
  ready_to_pickup_minutes: Stat;
  utilisation: { opening_minutes: number; wash_line_pct: number | null; bay1_pct: number | null; bay2_pct: number | null; bay2_samples: number };
  customers: { total: number; new: number; repeat: number; repeat_rate_90d_pct: number | null };
  notifications: { total: number; by_status: Record<string, number>; simulated: number; delivery_rate_pct: number | null; ready_send_latency_seconds: Stat };
  recognition: { events: number; by_status: Record<string, number>; camera_plate_visits: number; auto_read_rate_pct: number | null; corrections: number; correction_rate_pct: number | null };
  manual: { overrides: number; staff_status_changes: number };
  complete_timeline_pct: number | null;
}
export interface KpiResponse {
  current: Kpis;
  previous: Kpis;
}
interface Charts {
  daily: { date: string; arrivals: number; washed: number; revenue_paise: number }[];
  heatmap: number[][];
  hourly: { hour: number; arrivals: number }[];
  vehicle_types: { type: string; count: number }[];
}

// ----------------------------------------------------------------------------- formatting
/** Backend percentages are already 0..100. */
export const pctv = (v: number | null | undefined) => (v == null ? "—" : `${v.toFixed(1).replace(/\.0$/, "")}%`);
const shortDate = (iso: string) => new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { day: "2-digit", month: "short" });
const hourLabel = (h: number) => `${String(h).padStart(2, "0")}:00`;

/**
 * "vs previous period" delta. Rendered only when both values exist.
 * `better` colours the change (up = higher is better, down = lower is better).
 */
export function Delta({ cur, prev, kind = "count", better = "up" }: { cur: number | null | undefined; prev: number | null | undefined; kind?: "count" | "paise" | "minutes" | "pct"; better?: "up" | "down" | "none" }) {
  if (cur == null || prev == null) return null;
  const diff = cur - prev;
  const Icon = diff > 0 ? ArrowUpRight : diff < 0 ? ArrowDownRight : Minus;
  const good = better === "none" || diff === 0 ? null : (diff > 0) === (better === "up");
  const abs = Math.abs(diff);
  const text =
    kind === "paise" ? rupees(abs) : kind === "minutes" ? duration(abs) : kind === "pct" ? `${abs.toFixed(1).replace(/\.0$/, "")} pts` : abs.toLocaleString("en-IN");
  const rel = kind !== "pct" && prev !== 0 ? ` (${diff > 0 ? "+" : diff < 0 ? "−" : ""}${Math.round((100 * abs) / Math.abs(prev))}%)` : "";
  return (
    <span className={clsx("inline-flex items-center gap-0.5", good === true && "text-emerald-700 dark:text-emerald-400", good === false && "text-red-700 dark:text-red-400", good === null && "muted")}>
      <Icon className="h-3.5 w-3.5" aria-hidden />
      <span>
        {diff === 0 ? "no change" : `${diff > 0 ? "+" : "−"}${text}${rel}`}
        <span className="muted"> vs previous</span>
      </span>
    </span>
  );
}

/** KPI tile: label, value, optional sub-line and comparison. */
export function Kpi({ label: l, value, sub, delta, tone }: { label: string; value: ReactNode; sub?: ReactNode; delta?: ReactNode; tone?: "red" | "amber" }) {
  return (
    <div className="panel flex flex-col gap-1 p-4">
      <div className="muted text-xs font-medium tracking-wide uppercase">{l}</div>
      <div className={clsx("text-2xl font-semibold tabular-nums", tone === "red" && "text-red-600", tone === "amber" && "text-amber-600")}>{value}</div>
      {sub && <div className="muted text-xs">{sub}</div>}
      {delta && <div className="text-xs">{delta}</div>}
    </div>
  );
}

/** Duration KPI: average, median and sample size; "—" when n = 0. */
export function DurationKpi({ label: l, cur, prev }: { label: string; cur: Stat; prev?: Stat }) {
  return (
    <Kpi
      label={l}
      value={cur.n ? duration(cur.avg) : "—"}
      sub={cur.n ? `median ${duration(cur.median)} · n = ${cur.n}` : "n = 0 (no complete samples)"}
      delta={prev && cur.n && prev.n ? <Delta cur={cur.avg} prev={prev.avg} kind="minutes" better="down" /> : null}
    />
  );
}

// ----------------------------------------------------------------------------- chart theme
/** Chart colours as CSS variables so they follow light/dark mode. Text uses the app's text tokens. */
const VIZ_CSS = `
.qw-viz { --s1: #257de0; --s2: #f47230; --grid: var(--border); }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) .qw-viz { --s1: #338ced; --s2: #e76624; } }
:root[data-theme="dark"] .qw-viz { --s1: #338ced; --s2: #e76624; }
.qw-viz .recharts-cartesian-axis-tick-value, .qw-viz .recharts-label { fill: var(--muted); }
.qw-viz .recharts-legend-item-text { color: var(--text) !important; }
`;
const AXIS_TICK = { fill: "var(--muted)", fontSize: 12 };
const TOOLTIP_PROPS = {
  contentStyle: { background: "var(--panel)", border: "1px solid var(--border)", borderRadius: 8, color: "var(--text)", fontSize: 12 },
  labelStyle: { color: "var(--text)", fontWeight: 600 },
  itemStyle: { color: "var(--text)" },
  cursor: { fill: "var(--panel-2)" },
};

function ChartCard({ title, children, table, empty }: { title: string; children: ReactNode; table?: ReactNode; empty?: boolean }) {
  return (
    <Card title={title}>
      {empty ? (
        <Empty>No data in this period.</Empty>
      ) : (
        <>
          <div className="qw-viz h-64 w-full text-xs">{children}</div>
          {table && (
            <details className="mt-2 text-sm">
              <summary className="muted cursor-pointer text-xs">Show as table</summary>
              <div className="mt-2 max-h-64 overflow-auto">{table}</div>
            </details>
          )}
        </>
      )}
    </Card>
  );
}

function MiniTable({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <table className="w-full text-left text-xs">
      <thead>
        <tr className="muted border-b border-[var(--border)]">
          {head.map((h) => (
            <th key={h} className="px-2 py-1 font-medium">
              {h}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i} className="border-b border-[var(--border)] last:border-0">
            {r.map((c, j) => (
              <td key={j} className="px-2 py-1 tabular-nums">
                {c}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** 7×24 arrivals heatmap as a CSS grid; single-hue sequential scale. */
function Heatmap({ data }: { data: number[][] }) {
  const max = Math.max(0, ...data.flat());
  if (!max) return <Empty>No arrivals in this period.</Empty>;
  return (
    <div className="qw-viz overflow-x-auto">
      <div className="grid min-w-[640px] gap-[2px] text-[10px]" style={{ gridTemplateColumns: "2.5rem repeat(24, minmax(0, 1fr))" }} role="table" aria-label="Arrivals by weekday and hour">
        <div />
        {Array.from({ length: 24 }, (_, h) => (
          <div key={h} className="muted text-center" role="columnheader">
            {h % 3 === 0 ? String(h).padStart(2, "0") : ""}
          </div>
        ))}
        {data.map((row, d) => (
          <div key={d} className="contents" role="row">
            <div className="muted flex items-center text-xs" role="rowheader">
              {DAYS[d]}
            </div>
            {row.map((n, h) => {
              const share = n ? 15 + Math.round((85 * n) / max) : 0;
              return (
                <div
                  key={h}
                  role="cell"
                  title={`${DAYS[d]} ${hourLabel(h)}–${hourLabel((h + 1) % 24)}: ${n} arrival${n === 1 ? "" : "s"}`}
                  aria-label={`${DAYS[d]} ${hourLabel(h)}: ${n}`}
                  className="flex aspect-square items-center justify-center rounded-[3px]"
                  style={{ background: n ? `color-mix(in srgb, var(--s1) ${share}%, var(--panel))` : "var(--panel-2)", color: share > 55 ? "#fff" : "var(--text)" }}
                >
                  {n || ""}
                </div>
              );
            })}
          </div>
        ))}
      </div>
      <div className="muted mt-2 flex items-center gap-2 text-xs">
        <span>0</span>
        <span className="h-2 w-32 rounded" style={{ background: "linear-gradient(to right, color-mix(in srgb, var(--s1) 15%, var(--panel)), var(--s1))" }} />
        <span>{max} arrivals / hour (whole period)</span>
      </div>
    </div>
  );
}

// ----------------------------------------------------------------------------- page
type Preset = "today" | "7d" | "30d" | "custom";
const PRESETS: { id: Preset; label: string }[] = [
  { id: "today", label: "Today" },
  { id: "7d", label: "Last 7 days" },
  { id: "30d", label: "Last 30 days" },
  { id: "custom", label: "Custom" },
];

function rangeFor(p: Preset): [string, string] {
  if (p === "7d") return [todayIST(-6), todayIST()];
  if (p === "30d") return [todayIST(-29), todayIST()];
  return [todayIST(), todayIST()];
}

export default function Analytics() {
  const [preset, setPreset] = useState<Preset>("7d");
  const [custom, setCustom] = useState<[string, string]>(() => rangeFor("7d"));
  const [start, end] = preset === "custom" ? custom : rangeFor(preset);
  const invalid = !start || !end || start > end;

  const kpis = useQuery({ queryKey: ["kpis", start, end], queryFn: () => api.get<KpiResponse>("/analytics/kpis", { start, end }), enabled: !invalid });
  const charts = useQuery({ queryKey: ["charts", start, end], queryFn: () => api.get<Charts>("/analytics/charts", { start, end }), enabled: !invalid });

  const exportHref = (dataset: "visits" | "bills", fmt: "csv" | "xlsx") => `${API}/analytics/export${qs({ dataset, fmt, start, end })}`;

  return (
    <div className="mx-auto max-w-7xl">
      <style>{VIZ_CSS}</style>
      <PageHeader title="Reports" sub="All figures are computed from recorded visits, bills and messages. “—” means there is no data to compute it from." />

      <Card className="mb-4">
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex flex-wrap gap-1" role="group" aria-label="Date range">
            {PRESETS.map((p) => (
              <Button key={p.id} size="sm" variant={preset === p.id ? "primary" : "secondary"} aria-pressed={preset === p.id} onClick={() => setPreset(p.id)}>
                {p.label}
              </Button>
            ))}
          </div>
          {preset === "custom" && (
            <div className="flex flex-wrap gap-2">
              <Field label="From">
                <Input type="date" value={custom[0]} max={todayIST()} onChange={(e) => setCustom([e.target.value, custom[1]])} />
              </Field>
              <Field label="To">
                <Input type="date" value={custom[1]} max={todayIST()} onChange={(e) => setCustom([custom[0], e.target.value])} />
              </Field>
            </div>
          )}
          <div className="flex-1" />
          <div className="flex flex-wrap gap-2">
            {(["visits", "bills"] as const).map((d) =>
              (["csv", "xlsx"] as const).map((f) => (
                <a
                  key={d + f}
                  href={invalid ? undefined : exportHref(d, f)}
                  aria-disabled={invalid}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 text-sm font-medium hover:bg-[var(--panel-2)]"
                >
                  <Download className="h-4 w-4" /> {label(d)} {f.toUpperCase()}
                </a>
              )),
            )}
          </div>
        </div>
        {invalid && <p className="mt-2 text-sm text-red-600">Choose a start date on or before the end date.</p>}
        {kpis.data && (
          <p className="muted mt-2 text-xs">
            {kpis.data.current.range.start} to {kpis.data.current.range.end}, compared with {kpis.data.previous.range.start} to {kpis.data.previous.range.end}.
          </p>
        )}
      </Card>

      {kpis.isPending && !invalid ? <Spinner /> : kpis.error ? <ErrorBox error={kpis.error} /> : kpis.data ? <KpiGrid data={kpis.data} /> : null}

      <h2 className="mt-6 mb-3 text-base font-semibold">Charts</h2>
      {charts.isPending && !invalid ? <Spinner /> : charts.error ? <ErrorBox error={charts.error} /> : charts.data ? <ChartGrid data={charts.data} /> : null}
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mb-5">
      <h2 className="mb-2 text-sm font-semibold">{title}</h2>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">{children}</div>
    </section>
  );
}

function KpiGrid({ data }: { data: KpiResponse }) {
  const { current: c, previous: p } = data;
  const n = c.notifications;
  const allSim = n.total > 0 && n.simulated === n.total;
  const someSim = n.simulated > 0 && !allSim;
  return (
    <div>
      <Section title="Volume">
        <Kpi label="Arrivals" value={c.arrivals} sub={c.cancelled ? `${c.cancelled} cancelled (excluded)` : undefined} delta={<Delta cur={c.arrivals} prev={p.arrivals} />} />
        <Kpi
          label="Vehicles washed"
          value={c.vehicles_washed}
          sub={Object.keys(c.washed_by_type).length ? Object.entries(c.washed_by_type).map(([t, k]) => `${label(t)} ${k}`).join(" · ") : undefined}
          delta={<Delta cur={c.vehicles_washed} prev={p.vehicles_washed} />}
        />
        <Kpi label="Delivered" value={c.delivered} delta={<Delta cur={c.delivered} prev={p.delivered} />} />
        <Kpi label="Complete timelines" value={pctv(c.complete_timeline_pct)} sub="of delivered visits with every stage recorded" delta={<Delta cur={c.complete_timeline_pct} prev={p.complete_timeline_pct} kind="pct" />} />
      </Section>

      <Section title="Revenue (paid bills, by payment day)">
        <Kpi label="Revenue" value={rupees(c.revenue_paise)} delta={<Delta cur={c.revenue_paise} prev={p.revenue_paise} kind="paise" />} />
        <Kpi label="Bills paid" value={c.bills_paid} delta={<Delta cur={c.bills_paid} prev={p.bills_paid} />} />
        <Kpi label="Average bill" value={rupees(c.avg_bill_paise)} sub={c.bills_paid ? `n = ${c.bills_paid}` : "n = 0"} delta={<Delta cur={c.avg_bill_paise} prev={p.avg_bill_paise} kind="paise" />} />
        <Kpi
          label="By payment mode"
          value={<span className="text-base">{Object.keys(c.revenue_by_mode_paise).length ? "" : "—"}</span>}
          sub={
            Object.keys(c.revenue_by_mode_paise).length ? (
              <ul className="text-sm text-[var(--text)]">
                {Object.entries(c.revenue_by_mode_paise).map(([m, v]) => (
                  <li key={m} className="flex justify-between gap-2">
                    <span>{label(m)}</span>
                    <span className="tabular-nums">{rupees(v)}</span>
                  </li>
                ))}
              </ul>
            ) : undefined
          }
        />
      </Section>

      <Section title="Time (minutes; lower is better)">
        <DurationKpi label="Wait before wash" cur={c.wait_minutes} prev={p.wait_minutes} />
        <DurationKpi label="Wash time" cur={c.wash_minutes} prev={p.wash_minutes} />
        <DurationKpi label="Time on site" cur={c.on_site_minutes} prev={p.on_site_minutes} />
        <DurationKpi label="Ready → collected" cur={c.ready_to_pickup_minutes} prev={p.ready_to_pickup_minutes} />
      </Section>

      <Section title="Utilisation (share of opening hours)">
        <Kpi label="Wash line" value={pctv(c.utilisation.wash_line_pct)} sub={`${duration(c.utilisation.opening_minutes)} open`} delta={<Delta cur={c.utilisation.wash_line_pct} prev={p.utilisation.wash_line_pct} kind="pct" better="none" />} />
        <Kpi label="Bay 1" value={pctv(c.utilisation.bay1_pct)} delta={<Delta cur={c.utilisation.bay1_pct} prev={p.utilisation.bay1_pct} kind="pct" better="none" />} />
        <Kpi label="Bay 2" value={pctv(c.utilisation.bay2_pct)} sub={`n = ${c.utilisation.bay2_samples} visits with Bay 2 entry recorded`} delta={<Delta cur={c.utilisation.bay2_pct} prev={p.utilisation.bay2_pct} kind="pct" better="none" />} />
        <Kpi label="Manual overrides" value={c.manual.overrides} sub={`${c.manual.staff_status_changes} staff status changes`} delta={<Delta cur={c.manual.overrides} prev={p.manual.overrides} better="down" />} />
      </Section>

      <Section title="Customers">
        <Kpi label="Customers served" value={c.customers.total} delta={<Delta cur={c.customers.total} prev={p.customers.total} />} />
        <Kpi label="New" value={c.customers.new} delta={<Delta cur={c.customers.new} prev={p.customers.new} />} />
        <Kpi label="Returning" value={c.customers.repeat} delta={<Delta cur={c.customers.repeat} prev={p.customers.repeat} />} />
        <Kpi label="Repeat rate (90 days)" value={pctv(c.customers.repeat_rate_90d_pct)} delta={<Delta cur={c.customers.repeat_rate_90d_pct} prev={p.customers.repeat_rate_90d_pct} kind="pct" />} />
      </Section>

      <Section title="WhatsApp messages">
        <Kpi
          label="Messages"
          value={
            <span className="flex items-center gap-2">
              {n.total}
              {allSim && <Badge tone="amber">SIMULATED</Badge>}
            </span>
          }
          sub={someSim ? `${n.simulated} of ${n.total} SIMULATED (not sent to customers)` : allSim ? "Simulated provider — nothing was sent to customers" : undefined}
          delta={<Delta cur={n.total} prev={p.notifications.total} better="none" />}
        />
        <Kpi
          label={allSim || someSim ? "Delivery rate (SIMULATED)" : "Delivery rate"}
          value={pctv(n.delivery_rate_pct)}
          sub={allSim ? "Simulated statuses — not real WhatsApp delivery" : "delivered or read / attempted"}
          delta={allSim ? null : <Delta cur={n.delivery_rate_pct} prev={p.notifications.delivery_rate_pct} kind="pct" />}
        />
        <Kpi
          label="By status"
          value={<span className="text-base">{n.total ? "" : "—"}</span>}
          sub={
            n.total ? (
              <span className="flex flex-wrap gap-1">
                {Object.entries(n.by_status).map(([s, k]) => (
                  <Badge key={s} tone={s === "FAILED" ? "red" : "gray"}>
                    {allSim ? "SIMULATED " : ""}
                    {label(s)}: {k}
                  </Badge>
                ))}
              </span>
            ) : undefined
          }
        />
        <Kpi
          label="“Ready” send delay"
          value={n.ready_send_latency_seconds.n ? `${Math.round(n.ready_send_latency_seconds.avg ?? 0)} s` : "—"}
          sub={n.ready_send_latency_seconds.n ? `median ${Math.round(n.ready_send_latency_seconds.median ?? 0)} s · n = ${n.ready_send_latency_seconds.n}` : "n = 0"}
        />
      </Section>

      <Section title="Number-plate recognition">
        <Kpi label="Camera events" value={c.recognition.events} delta={<Delta cur={c.recognition.events} prev={p.recognition.events} better="none" />} />
        <Kpi
          label="Auto-read rate"
          value={pctv(c.recognition.auto_read_rate_pct)}
          sub={`n = ${c.recognition.camera_plate_visits} camera plate visits`}
          delta={<Delta cur={c.recognition.auto_read_rate_pct} prev={p.recognition.auto_read_rate_pct} kind="pct" />}
        />
        <Kpi label="Corrections" value={c.recognition.corrections} sub={`correction rate ${pctv(c.recognition.correction_rate_pct)}`} delta={<Delta cur={c.recognition.corrections} prev={p.recognition.corrections} better="down" />} />
        <Kpi
          label="Event outcomes"
          value={<span className="text-base">{c.recognition.events ? "" : "—"}</span>}
          sub={
            c.recognition.events ? (
              <span className="flex flex-wrap gap-1">
                {Object.entries(c.recognition.by_status).map(([s, k]) => (
                  <Badge key={s} tone={s === "FAILED" ? "red" : s === "NEEDS_REVIEW" ? "amber" : "gray"}>
                    {label(s)}: {k}
                  </Badge>
                ))}
              </span>
            ) : undefined
          }
        />
      </Section>
    </div>
  );
}

function ChartGrid({ data }: { data: Charts }) {
  const daily = useMemo(() => data.daily.map((d) => ({ ...d, label: shortDate(d.date), revenue: d.revenue_paise / 100 })), [data.daily]);
  const anyArrivals = daily.some((d) => d.arrivals || d.washed);
  const anyRevenue = daily.some((d) => d.revenue_paise);
  const anyHourly = data.hourly.some((h) => h.arrivals);
  const typeData = data.vehicle_types.map((t) => ({ ...t, label: label(t.type) }));
  const many = daily.length > 14;

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <ChartCard
        title="Arrivals and vehicles washed per day"
        empty={!anyArrivals}
        table={<MiniTable head={["Date", "Arrivals", "Washed"]} rows={daily.map((d) => [d.date, d.arrivals, d.washed])} />}
      >
        <ResponsiveContainer width="100%" height="100%">
          {many ? (
            <LineChart data={daily} margin={{ top: 8, right: 12, bottom: 4, left: 0 }}>
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis dataKey="label" tick={AXIS_TICK} stroke="var(--border)" minTickGap={16} />
              <YAxis allowDecimals={false} tick={AXIS_TICK} stroke="var(--border)" width={40} label={{ value: "Vehicles", angle: -90, position: "insideLeft", offset: 10, fill: "var(--muted)" }} />
              <Tooltip {...TOOLTIP_PROPS} cursor={{ stroke: "var(--border)" }} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line type="monotone" dataKey="arrivals" name="Arrivals" stroke="var(--s1)" strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
              <Line type="monotone" dataKey="washed" name="Washed" stroke="var(--s2)" strokeWidth={2} dot={false} activeDot={{ r: 4 }} />
            </LineChart>
          ) : (
            <BarChart data={daily} margin={{ top: 8, right: 12, bottom: 4, left: 0 }} barGap={2}>
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis dataKey="label" tick={AXIS_TICK} stroke="var(--border)" />
              <YAxis allowDecimals={false} tick={AXIS_TICK} stroke="var(--border)" width={40} label={{ value: "Vehicles", angle: -90, position: "insideLeft", offset: 10, fill: "var(--muted)" }} />
              <Tooltip {...TOOLTIP_PROPS} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar dataKey="arrivals" name="Arrivals" fill="var(--s1)" radius={[4, 4, 0, 0]} maxBarSize={28} />
              <Bar dataKey="washed" name="Washed" fill="var(--s2)" radius={[4, 4, 0, 0]} maxBarSize={28} />
            </BarChart>
          )}
        </ResponsiveContainer>
      </ChartCard>

      <ChartCard title="Revenue per day (paid bills)" empty={!anyRevenue} table={<MiniTable head={["Date", "Revenue"]} rows={daily.map((d) => [d.date, rupees(d.revenue_paise)])} />}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={daily} margin={{ top: 8, right: 12, bottom: 4, left: 8 }}>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis dataKey="label" tick={AXIS_TICK} stroke="var(--border)" minTickGap={many ? 16 : 0} />
            <YAxis tick={AXIS_TICK} stroke="var(--border)" width={56} tickFormatter={(v: number) => `₹${v.toLocaleString("en-IN")}`} label={{ value: "Rupees", angle: -90, position: "insideLeft", offset: 0, fill: "var(--muted)" }} />
            <Tooltip {...TOOLTIP_PROPS} formatter={(v) => [rupees(Math.round(Number(v) * 100)), "Revenue"]} />
            <Bar dataKey="revenue" name="Revenue" fill="var(--s1)" radius={[4, 4, 0, 0]} maxBarSize={28} />
          </BarChart>
        </ResponsiveContainer>
      </ChartCard>

      <ChartCard title="Arrivals by hour of day" empty={!anyHourly} table={<MiniTable head={["Hour", "Arrivals"]} rows={data.hourly.map((h) => [hourLabel(h.hour), h.arrivals])} />}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data.hourly} margin={{ top: 8, right: 12, bottom: 16, left: 0 }}>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis dataKey="hour" tick={AXIS_TICK} stroke="var(--border)" tickFormatter={(h: number) => String(h).padStart(2, "0")} interval={1} label={{ value: "Hour (IST)", position: "insideBottom", offset: -10, fill: "var(--muted)" }} />
            <YAxis allowDecimals={false} tick={AXIS_TICK} stroke="var(--border)" width={40} label={{ value: "Arrivals", angle: -90, position: "insideLeft", offset: 10, fill: "var(--muted)" }} />
            <Tooltip {...TOOLTIP_PROPS} labelFormatter={(h) => `${hourLabel(Number(h))}–${hourLabel((Number(h) + 1) % 24)}`} />
            <Bar dataKey="arrivals" name="Arrivals" fill="var(--s1)" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </ChartCard>

      <ChartCard title="Vehicle types (arrivals)" empty={!typeData.length} table={<MiniTable head={["Type", "Vehicles"]} rows={typeData.map((t) => [t.label, t.count])} />}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={typeData} layout="vertical" margin={{ top: 8, right: 24, bottom: 16, left: 8 }}>
            <CartesianGrid stroke="var(--grid)" horizontal={false} />
            <XAxis type="number" allowDecimals={false} tick={AXIS_TICK} stroke="var(--border)" label={{ value: "Vehicles", position: "insideBottom", offset: -10, fill: "var(--muted)" }} />
            <YAxis type="category" dataKey="label" tick={AXIS_TICK} stroke="var(--border)" width={64} />
            <Tooltip {...TOOLTIP_PROPS} />
            <Bar dataKey="count" name="Vehicles" fill="var(--s1)" radius={[0, 4, 4, 0]} maxBarSize={24} />
          </BarChart>
        </ResponsiveContainer>
      </ChartCard>

      <div className="lg:col-span-2">
        <Card title="Busy times: arrivals by weekday and hour (IST)">
          <Heatmap data={data.heatmap} />
        </Card>
      </div>
    </div>
  );
}
