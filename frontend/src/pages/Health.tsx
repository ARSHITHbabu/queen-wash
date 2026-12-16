/** System health, alerts, application logs and the audit log (owner only). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { AlertTriangle, CheckCircle2, RefreshCw, ShieldAlert, XCircle } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { api } from "../api/client";
import type { Alert, Page } from "../api/types";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Notice, PageHeader, Pager, Select, Spinner, Table, Tabs, type Tone } from "../components/ui";
import { dateTime, duration, label } from "../lib/format";

// ----------------------------------------------------------------------------- types
interface ModelComponent {
  role: string;
  name: string | null;
  loaded: boolean;
  version: string | null;
  error: string | null;
  licence: string;
  source: string;
  commercial: string;
}

interface HealthSource {
  id: number;
  code: string;
  name: string;
  role: string;
  kind: string;
  enabled: boolean;
  status: string;
  status_message: string | null;
  last_seen_seconds: number | null;
  last_event_at: string | null;
  stream: { running: boolean; frames: number; events: number; last_error: string | null; uptime_seconds: number } | null;
}

interface SystemHealth {
  server: { environment: string; uptime_seconds: number; python: string; platform: string; websocket_clients: number; time_utc: string };
  database: { ok: boolean; latency_ms: number; engine: string; users: number };
  storage: { backend: string; used_bytes: number; disk_free_bytes: number; disk_total_bytes: number };
  models: {
    runtime: { onnxruntime: string | null; providers: string[]; error: string | null };
    models_dir: string;
    loaded: boolean;
    ready: boolean;
    loaded_at: number | null;
    load_seconds: number | null;
    components: ModelComponent[];
  };
  jobs: { by_status: Record<string, number>; active: number };
  notifications: { provider: string; is_simulated: boolean; by_status: Record<string, number> };
  scheduler: { enabled: boolean; interval_seconds: number };
  sources: HealthSource[];
  alerts: Alert[];
  config_problems: string[];
}

interface LogEntry {
  ts: string;
  level: string;
  logger: string;
  message: string;
  exception?: string;
}

interface AuditEntry {
  id: number;
  user_id: number | null;
  actor_label: string;
  action: string;
  entity: string;
  entity_id: string | null;
  old_value: unknown;
  new_value: unknown;
  reason: string | null;
  ip: string | null;
  created_at: string;
}

// ----------------------------------------------------------------------------- helpers
export function bytes(n: number | null | undefined) {
  if (n == null) return "—";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let v = n;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(i ? 1 : 0)} ${units[i]}`;
}

export function seconds(s: number | null | undefined) {
  if (s == null) return "—";
  if (s < 60) return `${Math.round(s)} s`;
  return duration(s / 60);
}

const isCleared = (c: ModelComponent) => !/not\s*cleared/i.test(c.commercial) && /cleared/i.test(c.commercial);

const SEVERITY_TONE: Record<string, Tone> = { critical: "red", error: "red", warning: "amber", info: "blue" };
const SOURCE_STATUS_TONE: Record<string, Tone> = { ONLINE: "green", IDLE: "blue", OFFLINE: "red", ERROR: "red", DISABLED: "gray" };
export const sourceStatusTone = (s: string): Tone => SOURCE_STATUS_TONE[s] ?? "gray";

// ----------------------------------------------------------------------------- alerts (shared with Dashboard)
/** Open alerts with acknowledge / resolve. Uses the ["alerts"] key so it refreshes live. */
export function AlertList({ limit, compact }: { limit?: number; compact?: boolean }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["alerts"], queryFn: () => api.get<Alert[]>("/alerts", { limit: 200 }) });
  const ack = useMutation({
    mutationFn: ({ id, resolve }: { id: number; resolve: boolean }) => api.post<Alert>(`/alerts/${id}/ack`, { resolve }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["alerts"] });
      qc.invalidateQueries({ queryKey: ["live"] });
      qc.invalidateQueries({ queryKey: ["health"] });
    },
  });
  if (q.isPending) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const items = limit ? q.data.slice(0, limit) : q.data;
  if (!items.length)
    return (
      <Empty>
        <CheckCircle2 className="mx-auto mb-1 h-5 w-5 text-emerald-600" /> No open alerts.
      </Empty>
    );
  return (
    <div className="flex flex-col gap-2">
      <ErrorBox error={ack.error} />
      <ul className="divide-y divide-[var(--border)]">
        {items.map((a) => (
          <li key={a.id} className="flex flex-wrap items-start gap-3 py-3">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={SEVERITY_TONE[a.severity] ?? "gray"}>
                  {a.severity === "critical" ? <XCircle className="h-3 w-3" /> : <AlertTriangle className="h-3 w-3" />}
                  {a.severity}
                </Badge>
                <span className="text-xs font-medium">{label(a.kind)}</span>
                {a.status === "ACKNOWLEDGED" && <Badge tone="gray">Acknowledged</Badge>}
                <span className="muted text-xs">{dateTime(a.created_at)}</span>
              </div>
              <p className={clsx("mt-1 text-sm", compact && "line-clamp-2")}>{a.message}</p>
              {a.entity === "visit" && a.entity_id && (
                <Link className="text-xs text-blue-700 underline dark:text-blue-300" to={`/visits/${a.entity_id}`}>
                  Open visit
                </Link>
              )}
            </div>
            <div className="flex gap-2">
              {a.status === "OPEN" && (
                <Button size="sm" loading={ack.isPending && ack.variables?.id === a.id && !ack.variables.resolve} onClick={() => ack.mutate({ id: a.id, resolve: false })}>
                  Acknowledge
                </Button>
              )}
              <Button size="sm" variant="ghost" loading={ack.isPending && ack.variables?.id === a.id && ack.variables.resolve} onClick={() => ack.mutate({ id: a.id, resolve: true })}>
                Resolve
              </Button>
            </div>
          </li>
        ))}
      </ul>
      {limit && q.data.length > limit && (
        <Link to="/health?tab=alerts" className="text-sm text-blue-700 underline dark:text-blue-300">
          View all {q.data.length} alerts
        </Link>
      )}
    </div>
  );
}

// ----------------------------------------------------------------------------- page
type TabId = "health" | "alerts" | "logs" | "audit";

export default function Health() {
  const [params, setParams] = useSearchParams();
  const raw = params.get("tab") as TabId | null;
  const tab: TabId = raw && ["health", "alerts", "logs", "audit"].includes(raw) ? raw : "health";
  const setTab = (t: TabId) => setParams(t === "health" ? {} : { tab: t }, { replace: true });
  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader title="System health" sub="Server, AI models, cameras, alerts and the record of every manual change." />
      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          { id: "health", label: "System health" },
          { id: "alerts", label: "Alerts" },
          { id: "logs", label: "Logs" },
          { id: "audit", label: "Audit log" },
        ]}
      />
      <div className="mt-4">
        {tab === "health" && <HealthTab />}
        {tab === "alerts" && (
          <Card title="Open alerts">
            <AlertList />
          </Card>
        )}
        {tab === "logs" && <LogsTab />}
        {tab === "audit" && <AuditTab />}
      </div>
    </div>
  );
}

function KV({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="muted">{k}</dt>
          <dd className="min-w-0 break-words">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function Counts({ data }: { data: Record<string, number> }) {
  const entries = Object.entries(data);
  if (!entries.length) return <span className="muted">none</span>;
  return (
    <span className="flex flex-wrap gap-1">
      {entries.map(([k, n]) => (
        <Badge key={k} tone={/FAIL/.test(k) ? "red" : "gray"}>
          {label(k)}: {n}
        </Badge>
      ))}
    </span>
  );
}

function HealthTab() {
  const q = useQuery({ queryKey: ["health", "system"], queryFn: () => api.get<SystemHealth>("/system/health"), refetchInterval: 30000 });
  if (q.isPending) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const h = q.data;
  const notCleared = h.models.components.filter((c) => !isCleared(c));
  const diskUsedPct = h.storage.disk_total_bytes ? Math.round((100 * (h.storage.disk_total_bytes - h.storage.disk_free_bytes)) / h.storage.disk_total_bytes) : null;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex justify-end">
        <Button size="sm" variant="ghost" onClick={() => q.refetch()} loading={q.isFetching}>
          <RefreshCw className="h-4 w-4" /> Refresh
        </Button>
      </div>

      {!!h.config_problems.length && (
        <div role="alert" className="rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950 dark:text-red-200">
          <div className="mb-1 font-semibold">Configuration problems (must be fixed before production)</div>
          <ul className="list-disc pl-5">
            {h.config_problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </div>
      )}

      {!!notCleared.length && (
        <div role="alert" className="flex gap-2 rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950 dark:text-red-200">
          <ShieldAlert className="h-5 w-5 shrink-0" />
          <div>
            <div className="font-semibold">
              {notCleared.length} AI model component{notCleared.length > 1 ? "s are" : " is"} NOT CLEARED for commercial production use
            </div>
            <div>{notCleared.map((c) => `${label(c.role.replace(":", " "))} (${c.name ?? "unknown"})`).join(", ")} — replace the weights or obtain licence clearance before going live.</div>
          </div>
        </div>
      )}

      {h.notifications.is_simulated && (
        <Notice>
          WhatsApp provider is <strong>{h.notifications.provider}</strong> — messages are <strong>SIMULATED</strong> and are not delivered to customers.
        </Notice>
      )}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Card title="Server">
          <KV
            rows={[
              ["Environment", <Badge tone={h.server.environment === "production" ? "green" : "amber"}>{h.server.environment}</Badge>],
              ["Uptime", seconds(h.server.uptime_seconds)],
              ["Live clients", h.server.websocket_clients],
              ["Python", h.server.python],
              ["Platform", <span className="text-xs">{h.server.platform}</span>],
              ["Server time", dateTime(h.server.time_utc)],
            ]}
          />
        </Card>
        <Card title="Database & storage">
          <KV
            rows={[
              ["Database", <Badge tone={h.database.ok ? "green" : "red"}>{h.database.ok ? "OK" : "Error"}</Badge>],
              ["Engine", h.database.engine],
              ["Latency", `${h.database.latency_ms} ms`],
              ["Staff accounts", h.database.users],
              ["Storage", h.storage.backend],
              ["Media stored", bytes(h.storage.used_bytes)],
              [
                "Disk free",
                <span className={clsx(diskUsedPct != null && diskUsedPct >= 90 && "font-semibold text-red-600")}>
                  {bytes(h.storage.disk_free_bytes)} of {bytes(h.storage.disk_total_bytes)}
                  {diskUsedPct != null && ` (${diskUsedPct}% used)`}
                </span>,
              ],
            ]}
          />
        </Card>
        <Card title="Background work">
          <KV
            rows={[
              ["Scheduler", h.scheduler.enabled ? `On, every ${h.scheduler.interval_seconds} s` : <Badge tone="amber">Off</Badge>],
              ["Active jobs", h.jobs.active],
              ["Jobs", <Counts data={h.jobs.by_status} />],
              [
                "WhatsApp",
                <span className="flex flex-wrap items-center gap-1">
                  {h.notifications.provider}
                  {h.notifications.is_simulated ? <Badge tone="amber">SIMULATED</Badge> : <Badge tone="green">Live</Badge>}
                </span>,
              ],
              ["Messages", <Counts data={h.notifications.by_status} />],
            ]}
          />
        </Card>
      </div>

      <Card
        title="AI models"
        padded={false}
        actions={
          <>
            <Badge tone={h.models.ready ? "green" : "red"}>{h.models.ready ? "Ready" : "Not ready"}</Badge>
            {h.models.load_seconds != null && <span className="muted text-xs">loaded in {h.models.load_seconds.toFixed(1)} s</span>}
          </>
        }
      >
        <div className="muted px-4 pt-3 text-xs">
          ONNX runtime {h.models.runtime.onnxruntime ?? "unavailable"}
          {!!h.models.runtime.providers.length && ` · ${h.models.runtime.providers.join(", ")}`}
          {h.models.runtime.error && <span className="text-red-600"> · {h.models.runtime.error}</span>}
        </div>
        <Table head={["Component", "Model", "Loaded", "Licence", "Commercial use"]}>
          {h.models.components.map((c) => {
            const ok = isCleared(c);
            return (
              <tr key={c.role} className={clsx(!ok && "bg-red-50 dark:bg-red-950/40")}>
                <td className="font-medium whitespace-nowrap">{label(c.role.replace(":", " "))}</td>
                <td>
                  <div className="font-mono text-xs">{c.name ?? "—"}</div>
                  {c.error && <div className="text-xs text-red-600">{c.error}</div>}
                </td>
                <td>{c.loaded ? <Badge tone="green">Loaded</Badge> : <Badge tone="red">Not loaded</Badge>}</td>
                <td className="max-w-xs text-xs">
                  {c.licence}
                  {c.source && (
                    <a className="ml-1 text-blue-700 underline dark:text-blue-300" href={c.source} target="_blank" rel="noreferrer noopener">
                      source
                    </a>
                  )}
                </td>
                <td className="max-w-xs">
                  {ok ? (
                    <Badge tone="green">{c.commercial}</Badge>
                  ) : (
                    <span className="inline-flex items-start gap-1 text-sm font-semibold text-red-700 dark:text-red-300">
                      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" /> {c.commercial}
                    </span>
                  )}
                </td>
              </tr>
            );
          })}
        </Table>
      </Card>

      <Card title="Cameras & sources" padded={false} actions={<Link className="text-sm text-blue-700 underline dark:text-blue-300" to="/sources">Manage</Link>}>
        <Table head={["Source", "Role", "Kind", "Status", "Last seen", "Last event", "Stream"]} empty={!h.sources.length}>
          {h.sources.map((s) => (
            <tr key={s.id}>
              <td>
                <div className="font-medium">{s.name}</div>
                <div className="muted font-mono text-xs">{s.code}</div>
              </td>
              <td className="text-xs">{label(s.role)}</td>
              <td className="text-xs">{s.kind}</td>
              <td>
                <Badge tone={s.enabled ? sourceStatusTone(s.status) : "gray"}>{s.enabled ? s.status : "DISABLED"}</Badge>
                {s.status_message && <div className="muted mt-0.5 text-xs">{s.status_message}</div>}
              </td>
              <td className="whitespace-nowrap">{s.last_seen_seconds == null ? "never" : `${seconds(s.last_seen_seconds)} ago`}</td>
              <td className="whitespace-nowrap">{dateTime(s.last_event_at)}</td>
              <td className="text-xs">
                {s.stream ? (
                  <>
                    {s.stream.running ? <Badge tone="green">Running</Badge> : <Badge tone="gray">Stopped</Badge>} {s.stream.frames} frames, {s.stream.events} events
                    {s.stream.last_error && <div className="text-red-600">{s.stream.last_error}</div>}
                  </>
                ) : (
                  <span className="muted">—</span>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}

const LEVEL_TONE: Record<string, Tone> = { DEBUG: "gray", INFO: "blue", WARNING: "amber", ERROR: "red", CRITICAL: "red" };

function LogsTab() {
  const [level, setLevel] = useState("INFO");
  const q = useQuery({ queryKey: ["health", "logs", level], queryFn: () => api.get<LogEntry[]>("/system/logs", { level, limit: 500 }), refetchInterval: 15000 });
  return (
    <Card
      title="Recent application logs"
      padded={false}
      actions={
        <>
          <Select value={level} onChange={(e) => setLevel(e.target.value)} aria-label="Minimum level" className="h-8">
            {["DEBUG", "INFO", "WARNING", "ERROR"].map((l) => (
              <option key={l} value={l}>
                {l} and above
              </option>
            ))}
          </Select>
          <Button size="sm" variant="ghost" onClick={() => q.refetch()} loading={q.isFetching}>
            <RefreshCw className="h-4 w-4" /> Refresh
          </Button>
        </>
      }
    >
      {q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <div className="p-4">
          <ErrorBox error={q.error} />
        </div>
      ) : !q.data.length ? (
        <Empty>No log entries at this level since the server started.</Empty>
      ) : (
        <ul className="divide-y divide-[var(--border)] font-mono text-xs">
          {q.data.map((e, i) => (
            <li key={`${e.ts}-${i}`} className="flex flex-col gap-1 px-4 py-2 sm:flex-row sm:gap-3">
              <span className="muted shrink-0 whitespace-nowrap">{dateTime(e.ts)}</span>
              <span className="shrink-0">
                <Badge tone={LEVEL_TONE[e.level] ?? "gray"}>{e.level}</Badge>
              </span>
              <span className="muted shrink-0">{e.logger}</span>
              <span className="min-w-0 break-words">
                {e.message}
                {e.exception && <span className="block text-red-600">{e.exception}</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Json({ value }: { value: unknown }) {
  if (value == null) return <span className="muted">—</span>;
  const text = typeof value === "string" ? value : JSON.stringify(value);
  return <code className="block max-w-xs text-xs break-all whitespace-pre-wrap">{text.length > 400 ? text.slice(0, 400) + "…" : text}</code>;
}

function AuditTab() {
  const LIMIT = 50;
  const [f, setF] = useState({ action: "", entity: "", date_from: "", date_to: "" });
  const [offset, setOffset] = useState(0);
  const q = useQuery({
    queryKey: ["audit", f, offset],
    queryFn: () => api.get<Page<AuditEntry>>("/audit", { ...f, limit: LIMIT, offset }),
    placeholderData: (prev) => prev,
  });
  const set = (k: keyof typeof f, v: string) => {
    setF((p) => ({ ...p, [k]: v }));
    setOffset(0);
  };
  return (
    <Card title="Audit log" padded={false}>
      <div className="grid gap-3 border-b border-[var(--border)] p-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Action starts with">
          <Input value={f.action} onChange={(e) => set("action", e.target.value.trim())} placeholder="e.g. visit. or settings" />
        </Field>
        <Field label="Entity">
          <Input value={f.entity} onChange={(e) => set("entity", e.target.value.trim())} placeholder="e.g. visit, bill, user" />
        </Field>
        <Field label="From">
          <Input type="date" value={f.date_from} onChange={(e) => set("date_from", e.target.value)} />
        </Field>
        <Field label="To">
          <Input type="date" value={f.date_to} onChange={(e) => set("date_to", e.target.value)} />
        </Field>
      </div>
      {q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <div className="p-4">
          <ErrorBox error={q.error} />
        </div>
      ) : (
        <>
          <Table head={["When", "Who", "Action", "Entity", "Before", "After", "Reason"]} empty={!q.data.items.length}>
            {q.data.items.map((a) => (
              <tr key={a.id} className="align-top">
                <td className="whitespace-nowrap">{dateTime(a.created_at)}</td>
                <td>
                  {a.actor_label}
                  {a.ip && <div className="muted text-xs">{a.ip}</div>}
                </td>
                <td className="font-mono text-xs whitespace-nowrap">{a.action}</td>
                <td className="text-xs whitespace-nowrap">
                  {a.entity === "visit" && a.entity_id ? (
                    <Link className="text-blue-700 underline dark:text-blue-300" to={`/visits/${a.entity_id}`}>
                      visit #{a.entity_id}
                    </Link>
                  ) : (
                    <>
                      {a.entity}
                      {a.entity_id && ` #${a.entity_id}`}
                    </>
                  )}
                </td>
                <td>
                  <Json value={a.old_value} />
                </td>
                <td>
                  <Json value={a.new_value} />
                </td>
                <td className="max-w-xs text-xs">{a.reason ?? <span className="muted">—</span>}</td>
              </tr>
            ))}
          </Table>
          <Pager total={q.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />
        </>
      )}
    </Card>
  );
}
