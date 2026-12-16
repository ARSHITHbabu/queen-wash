/** Cameras & input sources: status for all staff, configuration for the owner, manual detections for everyone. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, Copy, KeyRound, Keyboard, Pencil, Play, Plus, Square } from "lucide-react";
import { useEffect, useState, type MouseEvent } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import type { RecognitionEvent, Source } from "../api/types";
import { Confidence, EventStatusBadge, Media, PlateInput, VehicleTypeSelect } from "../components/domain";
import { Badge, Button, Card, Checkbox, Empty, ErrorBox, Field, Input, Modal, Notice, PageHeader, Select, Spinner, Textarea, type Tone } from "../components/ui";
import { useAuth } from "../lib/auth";
import { dateTime, label } from "../lib/format";

const ROLES: { id: string; label: string; effect: string }[] = [
  { id: "ENTRY", label: "Entry gate", effect: "Vehicle arrives (visit created)" },
  { id: "BAY1_ENTRY", label: "Bay 1 entry", effect: "Wash starts in Bay 1" },
  { id: "BAY1_TO_BAY2", label: "Bay 1 → Bay 2", effect: "Vehicle moves to Bay 2" },
  { id: "BAY2_EXIT", label: "Bay 2 exit", effect: "Wash complete" },
  { id: "PICKUP_EXIT", label: "Site exit", effect: "Vehicle leaves the site (does not mark delivered)" },
  { id: "DIAGNOSTIC", label: "Diagnostic", effect: "Recognition only — never changes visits" },
];
const KINDS: { id: string; label: string; hint: string }[] = [
  { id: "VIRTUAL", label: "Virtual (uploads)", hint: "Images or videos uploaded on the AI recognition page are treated as coming from this point." },
  { id: "RTSP", label: "IP camera (RTSP)", hint: "Live stream from an IP camera or NVR channel; the server reads frames." },
  { id: "WEBCAM", label: "USB / local webcam", hint: "Capture device attached to the server." },
  { id: "FILE", label: "Recorded file", hint: "Footage on the server's disk, replayed as a stream (testing)." },
  { id: "EXTERNAL", label: "External device (API)", hint: "Edge box or ANPR camera posting events with an API key." },
];
const LIVE_KINDS = ["RTSP", "WEBCAM", "FILE"];
const roleLabel = (r: string) => ROLES.find((x) => x.id === r)?.label ?? label(r);
const kindLabel = (k: string) => KINDS.find((x) => x.id === k)?.label ?? k;
const STATUS_TONE: Record<string, Tone> = { ONLINE: "green", IDLE: "blue", OFFLINE: "red", ERROR: "red", DISABLED: "gray" };

function ago(iso: string | null) {
  if (!iso) return "never";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return `${Math.round(s)} s ago`;
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  return dateTime(iso);
}

export default function Sources() {
  const { can } = useAuth();
  const owner = can("OWNER");
  const q = useQuery({ queryKey: ["sources"], queryFn: () => api.get<Source[]>("/sources"), refetchInterval: 30000 });
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api.get<{ values: Record<string, unknown> }>("/settings") });
  const aiOff = settings.data?.values["recognition.enabled"] === false;
  const [editing, setEditing] = useState<Source | "new" | null>(null);
  const [manualFor, setManualFor] = useState<Source | null>(null);
  const [newKey, setNewKey] = useState<{ source: string; key: string } | null>(null);

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader
        title="Cameras & sources"
        sub="Each source is a detection point on the wash line. If a camera is down, record what it should have seen with “Record detection manually”."
        actions={
          owner && (
            <Button variant="primary" onClick={() => setEditing("new")}>
              <Plus className="h-4 w-4" /> Add source
            </Button>
          )
        }
      />
      {aiOff && (
        <div className="mb-4">
          <Notice>
            AI recognition is <strong>switched off</strong>. Cameras will not read plates — use “Record detection manually” or the manual buttons on the tablet.
          </Notice>
        </div>
      )}
      {q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <ErrorBox error={q.error} />
      ) : !q.data.length ? (
        <Empty>No sources configured yet.{owner && " Add one for each detection point (entry, bay 1, bay 2, exit)."}</Empty>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {q.data.map((s) => (
            <SourceCard key={s.id} s={s} owner={owner} onEdit={() => setEditing(s)} onManual={() => setManualFor(s)} onKey={(key) => setNewKey({ source: s.name, key })} />
          ))}
        </div>
      )}
      {owner && <SourceModal value={editing} onClose={() => setEditing(null)} onKey={(source, key) => setNewKey({ source, key })} />}
      <ManualModal source={manualFor} onClose={() => setManualFor(null)} />
      <ApiKeyModal value={newKey} onClose={() => setNewKey(null)} />
    </div>
  );
}

function SourceCard({ s, owner, onEdit, onManual, onKey }: { s: Source; owner: boolean; onEdit: () => void; onManual: () => void; onKey: (key: string) => void }) {
  const qc = useQueryClient();
  const isLive = LIVE_KINDS.includes(s.kind);
  const running = !!s.stream?.running;
  const stream = useMutation({
    mutationFn: (action: "start" | "stop") => api.post(`/sources/${s.id}/${action}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources"] });
      qc.invalidateQueries({ queryKey: ["health"] });
    },
  });
  const rotate = useMutation({
    mutationFn: () => api.post<{ api_key: string }>(`/sources/${s.id}/api-key`),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["sources"] });
      onKey(r.api_key);
    },
  });
  const ev = s.latest_event;
  const status = s.enabled ? s.status : "DISABLED";

  return (
    <Card
      title={
        <span className="flex flex-wrap items-center gap-2">
          {s.name}
          <span className="muted font-mono text-xs font-normal">{s.code}</span>
        </span>
      }
      actions={<Badge tone={STATUS_TONE[status] ?? "gray"}>{status}</Badge>}
      className={clsx(!s.enabled && "opacity-75")}
    >
      <div className="flex flex-col gap-3 text-sm">
        <div className="flex flex-wrap gap-1">
          <Badge tone={s.role === "DIAGNOSTIC" ? "gray" : "violet"} title={ROLES.find((r) => r.id === s.role)?.effect}>
            {roleLabel(s.role)}
          </Badge>
          <Badge>{kindLabel(s.kind)}</Badge>
          {s.kind === "EXTERNAL" && <Badge tone={s.has_api_key ? "green" : "amber"}>{s.has_api_key ? "API key set" : "no API key"}</Badge>}
        </div>
        <p className="muted text-xs">{ROLES.find((r) => r.id === s.role)?.effect}</p>
        {s.status_message && <p className={clsx("text-xs", ["OFFLINE", "ERROR"].includes(s.status) ? "text-red-600" : "muted")}>{s.status_message}</p>}

        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
          <dt className="muted">Last seen</dt>
          <dd>{s.kind === "VIRTUAL" ? "takes uploads" : ago(s.last_seen_at)}</dd>
          <dt className="muted">Last event</dt>
          <dd>{ago(s.last_event_at)}</dd>
          <dt className="muted">Events (24 h)</dt>
          <dd>{s.event_count}</dd>
          {s.stream_url_masked && (
            <>
              <dt className="muted">Stream</dt>
              <dd className="font-mono break-all">{s.stream_url_masked}</dd>
            </>
          )}
          {s.kind === "WEBCAM" && (
            <>
              <dt className="muted">Device</dt>
              <dd>#{s.device_index ?? 0}</dd>
            </>
          )}
          {isLive && (
            <>
              <dt className="muted">Reader</dt>
              <dd>
                {s.stream ? (
                  <>
                    {running ? <span className="text-emerald-600">running</span> : "stopped"} · {s.stream.frames} frames · {s.stream.events} events
                    {s.stream.last_error && <div className="text-red-600">{s.stream.last_error}</div>}
                  </>
                ) : (
                  "not started"
                )}
              </dd>
            </>
          )}
          <dt className="muted">Geometry</dt>
          <dd>
            {s.roi?.length ? `region (${s.roi.length} points)` : "whole frame"}
            {s.trigger_line ? ` · trigger line (${s.trigger_line.direction ?? "any"})` : ""}
          </dd>
          {(s.min_confidence != null || s.dedup_window_seconds != null || s.sample_fps != null) && (
            <>
              <dt className="muted">Overrides</dt>
              <dd>
                {[
                  s.min_confidence != null && `confidence ≥ ${s.min_confidence}`,
                  s.dedup_window_seconds != null && `dedup ${s.dedup_window_seconds} s`,
                  s.sample_fps != null && `${s.sample_fps} fps`,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </dd>
            </>
          )}
        </dl>

        {ev && <LatestEvent ev={ev} />}
        {s.notes && <p className="muted text-xs whitespace-pre-wrap">{s.notes}</p>}

        <ErrorBox error={stream.error || rotate.error} />
        <div className="flex flex-wrap gap-2 border-t border-[var(--border)] pt-3">
          {s.role !== "DIAGNOSTIC" && (
            <Button size="sm" onClick={onManual} disabled={!s.enabled} title={s.enabled ? undefined : "Source is disabled"}>
              <Keyboard className="h-4 w-4" /> Record detection manually
            </Button>
          )}
          {owner && isLive && (
            <Button size="sm" variant={running ? "danger" : "success"} loading={stream.isPending} disabled={!s.enabled && !running} onClick={() => stream.mutate(running ? "stop" : "start")}>
              {running ? <Square className="h-4 w-4" /> : <Play className="h-4 w-4" />} {running ? "Stop" : "Start"}
            </Button>
          )}
          {owner && s.kind === "EXTERNAL" && (
            <Button
              size="sm"
              variant="ghost"
              loading={rotate.isPending}
              onClick={() => {
                if (!s.has_api_key || window.confirm(`Create a new API key for ${s.name}? The current key stops working immediately.`)) rotate.mutate();
              }}
            >
              <KeyRound className="h-4 w-4" /> {s.has_api_key ? "Rotate API key" : "Create API key"}
            </Button>
          )}
          {owner && (
            <Button size="sm" variant="ghost" onClick={onEdit}>
              <Pencil className="h-4 w-4" /> Edit
            </Button>
          )}
        </div>
      </div>
    </Card>
  );
}

function LatestEvent({ ev }: { ev: RecognitionEvent }) {
  return (
    <div className="flex gap-3 rounded-lg bg-[var(--panel-2)] p-2">
      <Media url={ev.plate_crop_url || ev.snapshot_url} alt="Latest detection" className="h-14 w-24 shrink-0" />
      <div className="min-w-0 flex-1 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          {ev.plate_display || ev.plate_raw ? <span className="plate text-sm">{ev.plate_display || ev.plate_raw}</span> : <span className="muted italic">no plate</span>}
          <EventStatusBadge status={ev.processing_status} />
          {ev.method === "MANUAL" && <Badge tone="gray">manual</Badge>}
        </div>
        <div className="muted mt-0.5">
          {dateTime(ev.captured_at)} · confidence <Confidence value={ev.ocr_confidence} />
        </div>
        {ev.visit_id && (
          <Link className="text-blue-700 underline dark:text-blue-300" to={`/visits/${ev.visit_id}`}>
            Open visit
          </Link>
        )}
      </div>
    </div>
  );
}

// ----------------------------------------------------------------------------- manual detection
function ManualModal({ source, onClose }: { source: Source | null; onClose: () => void }) {
  const qc = useQueryClient();
  const [plate, setPlate] = useState("");
  const [type, setType] = useState("");
  const m = useMutation({
    mutationFn: () => api.post<RecognitionEvent>("/recognition/manual-event", { source_id: source!.id, plate: plate.trim(), vehicle_type: type || null }),
    onSuccess: () => {
      for (const k of ["sources", "live", "board", "visits", "events", "review"]) qc.invalidateQueries({ queryKey: [k] });
    },
  });
  const close = () => {
    setPlate("");
    setType("");
    m.reset();
    onClose();
  };
  const role = ROLES.find((r) => r.id === source?.role);
  return (
    <Modal open={!!source} onClose={close} title={`Record detection — ${source?.name ?? ""}`}>
      {m.data ? (
        <div className="flex flex-col gap-3">
          <Notice tone={m.data.processing_status === "APPLIED" ? "green" : "amber"}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="plate">{m.data.plate_display || m.data.plate_raw}</span>
              <EventStatusBadge status={m.data.processing_status} />
            </div>
            {m.data.outcome && <div className="mt-1">{label(m.data.outcome)}</div>}
            {m.data.processing_status === "NEEDS_REVIEW" && <div className="mt-1">This detection was sent to the review queue.</div>}
          </Notice>
          <div className="flex flex-wrap justify-end gap-2">
            {m.data.visit_id && (
              <Link to={`/visits/${m.data.visit_id}`} className="inline-flex h-10 items-center rounded-lg border border-[var(--border)] px-4 text-sm font-medium hover:bg-[var(--panel-2)]">
                Open visit
              </Link>
            )}
            <Button
              onClick={() => {
                setPlate("");
                setType("");
                m.reset();
              }}
            >
              Record another
            </Button>
            <Button variant="primary" onClick={close}>
              Done
            </Button>
          </div>
        </div>
      ) : (
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (plate.trim().length >= 2) m.mutate();
          }}
        >
          <p className="muted text-sm">
            Use this when the camera is down or AI recognition is off. It is processed exactly like a camera read at <strong>{role?.label ?? source?.role}</strong> (
            {role?.effect.toLowerCase()}) and recorded as a manual entry.
          </p>
          <Field label="Number plate">
            <PlateInput value={plate} onChange={setPlate} autoFocus required />
          </Field>
          <Field label="Vehicle type (optional)">
            <VehicleTypeSelect value={type} onChange={setType} allowEmpty />
          </Field>
          <ErrorBox error={m.error} />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="lg" loading={m.isPending} disabled={plate.trim().length < 2}>
              Record detection
            </Button>
          </div>
        </form>
      )}
    </Modal>
  );
}

// ----------------------------------------------------------------------------- API key (shown once)
function ApiKeyModal({ value, onClose }: { value: { source: string; key: string } | null; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  const [manual, setManual] = useState(false);
  useEffect(() => {
    setCopied(false);
    setManual(false);
  }, [value]);
  const copy = async () => {
    if (!value) return;
    try {
      await navigator.clipboard.writeText(value.key);
      setCopied(true);
    } catch {
      setManual(true); // clipboard blocked (e.g. plain HTTP on the LAN): user copies by hand
    }
  };
  return (
    <Modal open={!!value} onClose={onClose} title={`API key for ${value?.source ?? ""}`}>
      <div className="flex flex-col gap-3">
        <Notice>
          <strong>Copy this key now — it will not be shown again.</strong> Only a hash is stored. If it is lost, rotate the key and update the device.
        </Notice>
        <div className="flex gap-2">
          <Input readOnly value={value?.key ?? ""} className="flex-1 font-mono text-xs" onFocus={(e) => e.currentTarget.select()} aria-label="API key" />
          <Button onClick={copy} variant={copied ? "success" : "primary"}>
            {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />} {copied ? "Copied" : "Copy"}
          </Button>
        </div>
        {manual && <p className="text-xs text-amber-700 dark:text-amber-300">Copying is blocked by the browser here — select the key above and copy it manually.</p>}
        <div className="muted text-xs">
          The device sends events to <code className="font-mono">POST /api/v1/ingest/events</code> (and optionally <code className="font-mono">/api/v1/ingest/heartbeat</code>,{" "}
          <code className="font-mono">/api/v1/ingest/media</code>) with the header <code className="font-mono">X-API-Key</code>.
        </div>
        <div className="flex justify-end">
          <Button variant="primary" onClick={onClose}>
            I have saved the key
          </Button>
        </div>
      </div>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- create / edit
type Pt = [number, number];
interface Line {
  start: Pt;
  end: Pt;
  direction: "any" | "in" | "out";
}
interface Form {
  code: string;
  name: string;
  role: string;
  kind: string;
  enabled: boolean;
  stream_url: string;
  device_index: string;
  dedup_window_seconds: string;
  min_confidence: string;
  sample_fps: string;
  notes: string;
  roi: Pt[];
  line: Line | null;
}

const r3 = (v: number) => Math.round(Math.min(1, Math.max(0, v)) * 1000) / 1000;

function toForm(s: Source | null): Form {
  const tl = s?.trigger_line as { start?: Pt; end?: Pt; direction?: Line["direction"] } | null | undefined;
  return {
    code: s?.code ?? "",
    name: s?.name ?? "",
    role: s?.role ?? "ENTRY",
    kind: s?.kind ?? "VIRTUAL",
    enabled: s?.enabled ?? true,
    stream_url: "",
    device_index: s?.device_index != null ? String(s.device_index) : "",
    dedup_window_seconds: s?.dedup_window_seconds != null ? String(s.dedup_window_seconds) : "",
    min_confidence: s?.min_confidence != null ? String(s.min_confidence) : "",
    sample_fps: s?.sample_fps != null ? String(s.sample_fps) : "",
    notes: s?.notes ?? "",
    roi: (s?.roi as Pt[] | null) ?? [],
    line: tl?.start && tl?.end ? { start: tl.start, end: tl.end, direction: tl.direction ?? "any" } : null,
  };
}

/** Optional number field: "" -> null; returns an error string when out of range. */
function optNum(v: string, lo: number, hi: number, int = false): { value: number | null; error?: string } {
  if (v.trim() === "") return { value: null };
  const n = Number(v);
  if (!Number.isFinite(n) || (int && !Number.isInteger(n))) return { value: null, error: int ? "Whole number" : "Number" };
  if (n < lo || n > hi) return { value: null, error: `${lo}–${hi}` };
  return { value: n };
}

function SourceModal({ value, onClose, onKey }: { value: Source | "new" | null; onClose: () => void; onKey: (source: string, key: string) => void }) {
  const qc = useQueryClient();
  const isNew = value === "new";
  const src = value && value !== "new" ? value : null;
  const [f, setF] = useState<Form>(() => toForm(null));
  useEffect(() => {
    if (value) setF(toForm(src));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((p) => ({ ...p, [k]: v }));

  const dedup = optNum(f.dedup_window_seconds, 0, 86400, true);
  const minConf = optNum(f.min_confidence, 0, 1);
  const fps = optNum(f.sample_fps, 0.5, 30);
  const dev = optNum(f.device_index, 0, 16, true);
  const codeErr = isNew && f.code && !/^[A-Za-z0-9_-]{1,30}$/.test(f.code) ? "Letters, digits, - and _ only (max 30)" : null;
  const roiErr = f.roi.length > 0 && f.roi.length < 3 ? "A region needs at least 3 points" : null;
  const needsUrl = (f.kind === "RTSP" || f.kind === "FILE") && isNew && !f.stream_url.trim();
  const invalid = !f.name.trim() || (isNew && !f.code) || !!codeErr || !!roiErr || !!dedup.error || !!minConf.error || !!fps.error || !!dev.error || needsUrl;

  const m = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = {
        name: f.name.trim(),
        role: f.role,
        kind: f.kind,
        enabled: f.enabled,
        device_index: f.kind === "WEBCAM" ? (dev.value ?? 0) : null,
        dedup_window_seconds: dedup.value,
        min_confidence: minConf.value,
        sample_fps: fps.value,
        notes: f.notes.trim() || null,
        roi: f.roi.length ? f.roi : null,
        trigger_line: f.line,
      };
      if (f.stream_url.trim()) body.stream_url = f.stream_url.trim();
      return isNew ? api.post<Source>("/sources", { ...body, code: f.code.trim() }) : api.patch<Source>(`/sources/${src!.id}`, body);
    },
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["sources"] });
      qc.invalidateQueries({ queryKey: ["health"] });
      onClose();
      if (r.api_key) onKey(r.name, r.api_key);
    },
  });
  const close = () => {
    m.reset();
    onClose();
  };
  const kind = KINDS.find((k) => k.id === f.kind);

  return (
    <Modal open={!!value} onClose={close} title={isNew ? "Add source" : `Edit ${src?.name ?? ""}`} wide>
      <form
        className="grid gap-4 md:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!invalid) m.mutate();
        }}
      >
        <Field label="Code" hint="Short unique id, e.g. CAM-ENTRY. Cannot be changed later." error={codeErr}>
          <Input value={f.code} onChange={(e) => set("code", e.target.value)} disabled={!isNew} maxLength={30} className="font-mono" required={isNew} />
        </Field>
        <Field label="Name">
          <Input value={f.name} onChange={(e) => set("name", e.target.value)} maxLength={120} required />
        </Field>
        <Field label="Detection point (role)" hint={ROLES.find((r) => r.id === f.role)?.effect}>
          <Select value={f.role} onChange={(e) => set("role", e.target.value)}>
            {ROLES.map((r) => (
              <option key={r.id} value={r.id}>
                {r.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Kind" hint={kind?.hint}>
          <Select value={f.kind} onChange={(e) => set("kind", e.target.value)}>
            {KINDS.map((k) => (
              <option key={k.id} value={k.id}>
                {k.label}
              </option>
            ))}
          </Select>
        </Field>
        {(f.kind === "RTSP" || f.kind === "FILE") && (
          <Field
            label={f.kind === "RTSP" ? "Stream URL" : "File path on server"}
            className="md:col-span-2"
            hint={src?.stream_url_masked ? `Current: ${src.stream_url_masked} — leave empty to keep it. Stored encrypted.` : "Stored encrypted; passwords are never shown again."}
            error={needsUrl && f.name ? "Required" : null}
          >
            <Input value={f.stream_url} onChange={(e) => set("stream_url", e.target.value)} maxLength={500} className="font-mono text-xs" autoComplete="off" placeholder={f.kind === "RTSP" ? "rtsp://user:pass@192.168.1.10:554/stream1" : "D:\\footage\\entry.mp4"} />
          </Field>
        )}
        {f.kind === "WEBCAM" && (
          <Field label="Device index" hint="0 is the first camera attached to the server." error={dev.error}>
            <Input type="number" min={0} max={16} step={1} value={f.device_index} onChange={(e) => set("device_index", e.target.value)} placeholder="0" />
          </Field>
        )}
        {f.kind === "EXTERNAL" && isNew && <Notice tone="blue">An API key is generated when you save and shown once.</Notice>}

        <div className="grid gap-3 sm:grid-cols-3 md:col-span-2">
          <Field label="Min. confidence" hint="Blank = global setting" error={minConf.error}>
            <Input type="number" min={0} max={1} step={0.01} value={f.min_confidence} onChange={(e) => set("min_confidence", e.target.value)} />
          </Field>
          <Field label="Ignore repeats for (s)" hint="Blank = global setting" error={dedup.error}>
            <Input type="number" min={0} max={86400} step={1} value={f.dedup_window_seconds} onChange={(e) => set("dedup_window_seconds", e.target.value)} />
          </Field>
          <Field label="Sampling (frames/s)" hint="Blank = global setting" error={fps.error}>
            <Input type="number" min={0.5} max={30} step={0.5} value={f.sample_fps} onChange={(e) => set("sample_fps", e.target.value)} />
          </Field>
        </div>

        <div className="md:col-span-2">
          <GeometryEditor roi={f.roi} line={f.line} onRoi={(v) => set("roi", v)} onLine={(v) => set("line", v)} background={src?.latest_event?.snapshot_url ?? null} />
          {roiErr && <p className="mt-1 text-xs text-red-600">{roiErr}</p>}
        </div>

        <Field label="Notes" className="md:col-span-2">
          <Textarea value={f.notes} onChange={(e) => set("notes", e.target.value)} maxLength={2000} rows={2} />
        </Field>
        <Checkbox label="Enabled" checked={f.enabled} onChange={(v) => set("enabled", v)} />
        {!f.enabled && src?.enabled && <p className="muted self-center text-xs">Disabling stops any running stream and ignores its events.</p>}

        <ErrorBox error={m.error} className="md:col-span-2" />
        <div className="flex justify-end gap-2 md:col-span-2">
          <Button type="button" variant="ghost" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={m.isPending} disabled={invalid}>
            {isNew ? "Add source" : "Save changes"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

/**
 * Click-to-draw editor for the detection region (polygon) and trigger line, in normalised
 * 0..1 coordinates as the backend expects. Uses the latest snapshot as a backdrop when available.
 */
function GeometryEditor({ roi, line, onRoi, onLine, background }: { roi: Pt[]; line: Line | null; onRoi: (v: Pt[]) => void; onLine: (v: Line | null) => void; background: string | null }) {
  const [mode, setMode] = useState<"none" | "roi" | "line">("none");
  const [pending, setPending] = useState<Pt | null>(null);
  const [roiText, setRoiText] = useState(JSON.stringify(roi));
  const [roiTextErr, setRoiTextErr] = useState<string | null>(null);
  useEffect(() => setRoiText(JSON.stringify(roi)), [roi]);

  const click = (e: MouseEvent<SVGSVGElement>) => {
    if (mode === "none") return;
    const r = e.currentTarget.getBoundingClientRect();
    const p: Pt = [r3((e.clientX - r.left) / r.width), r3((e.clientY - r.top) / r.height)];
    if (mode === "roi") onRoi([...roi, p]);
    else if (!pending) setPending(p);
    else {
      onLine({ start: pending, end: p, direction: line?.direction ?? "any" });
      setPending(null);
      setMode("none");
    }
  };

  const applyRoiText = (t: string) => {
    setRoiText(t);
    try {
      const v = JSON.parse(t || "[]");
      if (!Array.isArray(v) || !v.every((p) => Array.isArray(p) && p.length === 2 && p.every((n: unknown) => typeof n === "number" && n >= 0 && n <= 1)))
        throw new Error("Use [[x, y], …] with values between 0 and 1");
      setRoiTextErr(null);
      onRoi(v as Pt[]);
    } catch (err) {
      setRoiTextErr(err instanceof SyntaxError ? "Not valid JSON" : (err as Error).message);
    }
  };

  const setLinePt = (which: "start" | "end", i: 0 | 1, v: string) => {
    if (!line) return;
    const n = Number(v);
    if (!Number.isFinite(n)) return;
    const p: Pt = [...line[which]] as Pt;
    p[i] = r3(n);
    onLine({ ...line, [which]: p });
  };

  return (
    <fieldset className="rounded-lg border border-[var(--border)] p-3">
      <legend className="px-1 text-sm font-medium">Detection region & trigger line (optional)</legend>
      <p className="muted mb-2 text-xs">
        Only vehicles inside the region are read; with a trigger line, an event fires when a vehicle crosses it. Coordinates are fractions of the frame (0 = left/top, 1 =
        right/bottom).
      </p>
      <div className="mb-2 flex flex-wrap gap-2">
        <Button type="button" size="sm" variant={mode === "roi" ? "primary" : "secondary"} onClick={() => setMode(mode === "roi" ? "none" : "roi")}>
          {mode === "roi" ? "Finish region" : "Draw region"}
        </Button>
        <Button type="button" size="sm" variant="ghost" disabled={!roi.length} onClick={() => onRoi(roi.slice(0, -1))}>
          Undo point
        </Button>
        <Button type="button" size="sm" variant="ghost" disabled={!roi.length} onClick={() => onRoi([])}>
          Clear region
        </Button>
        <Button
          type="button"
          size="sm"
          variant={mode === "line" ? "primary" : "secondary"}
          onClick={() => {
            setPending(null);
            setMode(mode === "line" ? "none" : "line");
          }}
        >
          {mode === "line" ? (pending ? "Click the end point" : "Click the start point") : "Draw trigger line"}
        </Button>
        <Button type="button" size="sm" variant="ghost" disabled={!line} onClick={() => onLine(null)}>
          Clear line
        </Button>
      </div>
      <div className="relative aspect-video w-full max-w-xl overflow-hidden rounded-md border border-[var(--border)] bg-[var(--panel-2)]">
        {background && <img src={background} alt="" className="absolute inset-0 h-full w-full object-cover opacity-70" onError={(e) => (e.currentTarget.style.display = "none")} />}
        <svg viewBox="0 0 1 1" preserveAspectRatio="none" className={clsx("absolute inset-0 h-full w-full", mode !== "none" && "cursor-crosshair")} onClick={click} role="img" aria-label="Frame geometry preview">
          {roi.length >= 2 && <polygon points={roi.map((p) => p.join(",")).join(" ")} fill="rgba(37,125,224,0.2)" stroke="#257de0" strokeWidth={0.004} vectorEffect="non-scaling-stroke" />}
          {line && <line x1={line.start[0]} y1={line.start[1]} x2={line.end[0]} y2={line.end[1]} stroke="#f47230" strokeWidth={3} vectorEffect="non-scaling-stroke" />}
          {pending && <circle cx={pending[0]} cy={pending[1]} r={0.01} fill="#f47230" />}
          {roi.map((p, i) => (
            <circle key={i} cx={p[0]} cy={p[1]} r={0.008} fill="#257de0" />
          ))}
        </svg>
        {!background && !roi.length && !line && <span className="muted pointer-events-none absolute inset-0 flex items-center justify-center text-xs">Whole frame</span>}
      </div>
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        <Field label="Region points (JSON)" error={roiTextErr}>
          <Textarea className="font-mono text-xs" rows={2} value={roiText} onChange={(e) => applyRoiText(e.target.value)} spellCheck={false} />
        </Field>
        {line ? (
          <div className="flex flex-col gap-2 text-sm">
            <span className="font-medium">Trigger line</span>
            {(["start", "end"] as const).map((w) => (
              <div key={w} className="flex items-center gap-2">
                <span className="muted w-10 text-xs">{w}</span>
                {([0, 1] as const).map((i) => (
                  <Input key={i} type="number" min={0} max={1} step={0.01} aria-label={`${w} ${i ? "y" : "x"}`} value={line[w][i]} onChange={(e) => setLinePt(w, i, e.target.value)} className="h-8 w-24" />
                ))}
              </div>
            ))}
            <Select value={line.direction} onChange={(e) => onLine({ ...line, direction: e.target.value as Line["direction"] })} className="h-8" aria-label="Crossing direction">
              <option value="any">Either direction</option>
              <option value="in">Inward only</option>
              <option value="out">Outward only</option>
            </Select>
          </div>
        ) : (
          <p className="muted self-center text-xs">No trigger line: events are emitted when a vehicle has been read in the region.</p>
        )}
      </div>
    </fieldset>
  );
}
