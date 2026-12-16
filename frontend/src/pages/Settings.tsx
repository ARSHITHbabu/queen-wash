/** Owner settings: tunable settings, business profile, staff accounts, prices and message templates. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Pencil, Plus, RotateCcw, Save } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { useSearchParams } from "react-router";
import { api } from "../api/client";
import { VEHICLE_TYPES, type Role, type User } from "../api/types";
import { Badge, Button, Card, Checkbox, Empty, ErrorBox, Field, Input, Modal, Notice, PageHeader, Select, Spinner, Table, Tabs, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { dateTime, label, rupees } from "../lib/format";

type TabId = "general" | "business" | "staff" | "prices" | "templates";
const TABS: { id: TabId; label: string }[] = [
  { id: "general", label: "General settings" },
  { id: "business", label: "Business profile" },
  { id: "staff", label: "Staff accounts" },
  { id: "prices", label: "Prices" },
  { id: "templates", label: "Message templates" },
];

export default function Settings() {
  const [params, setParams] = useSearchParams();
  const raw = params.get("tab") as TabId | null;
  const tab: TabId = raw && TABS.some((t) => t.id === raw) ? raw : "general";
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Settings" sub="Changes are saved per branch and recorded in the audit log." />
      <Tabs tabs={TABS} value={tab} onChange={(t) => setParams(t === "general" ? {} : { tab: t }, { replace: true })} />
      <div className="mt-4">
        {tab === "general" && <SettingsForm exclude={["business."]} />}
        {tab === "business" && <BusinessTab />}
        {tab === "staff" && <StaffTab />}
        {tab === "prices" && <PricesTab />}
        {tab === "templates" && <TemplatesTab />}
      </div>
    </div>
  );
}

// ============================================================================= typed settings form
interface SettingsResponse {
  values: Record<string, unknown>;
  defaults: Record<string, unknown>;
}

/** Mirrors backend settings_service bounds (server re-validates). */
const BOUNDS: Record<string, [number, number]> = {
  "recognition.confidence_threshold": [0, 1],
  "recognition.min_plate_detection_confidence": [0.05, 0.99],
  "recognition.min_vehicle_confidence": [0.05, 0.99],
  "recognition.min_vehicle_area_ratio": [0, 0.5],
  "recognition.video_sample_fps": [0.5, 30],
  "recognition.unidentified_min_frames": [1, 100],
  "recognition.min_agreement": [0, 1],
  "recognition.min_support": [1, 20],
  "recognition.uncorroborated_threshold": [0, 1],
  "recognition.unidentified_min_area_ratio": [0, 1],
  "dedup.entry_seconds": [0, 86400],
  "dedup.bay_seconds": [0, 86400],
  "visits.stale_open_visit_hours": [1, 168],
  "workflow.ready_delay_minutes": [0, 240],
  "notifications.max_attempts": [1, 10],
  "billing.gst_rate_percent": [0, 28],
  "health.source_offline_seconds": [30, 3600],
  "retention.media_days": [1, 3650],
  "retention.unregistered_read_days": [1, 3650],
  "retention.upload_days": [1, 3650],
  "retention.inactive_customer_years": [1, 10],
};

/** Settings whose default is a float (JSON loses the int/float distinction). Everything else numeric is an integer. */
const FLOAT_KEYS = new Set([
  "recognition.confidence_threshold",
  "recognition.min_plate_detection_confidence",
  "recognition.min_vehicle_confidence",
  "recognition.min_vehicle_area_ratio",
  "recognition.video_sample_fps",
  "recognition.min_agreement",
  "recognition.uncorroborated_threshold",
  "recognition.unidentified_min_area_ratio",
  "billing.gst_rate_percent",
]);

/** Human labels and explanations. Keys without an entry fall back to a readable key. */
const META: Record<string, { label: string; hint?: string }> = {
  "recognition.enabled": { label: "AI number-plate recognition", hint: "Switch off to run fully manually (camera fault, poor light, model problems)." },
  "recognition.confidence_threshold": { label: "Auto-link confidence", hint: "Plate reads at or above this are applied automatically; lower reads go to the review queue." },
  "recognition.min_support": { label: "Minimum independent reads", hint: "Reads confirmed by fewer frames/engines than this need the stricter threshold below." },
  "recognition.uncorroborated_threshold": { label: "Uncorroborated read threshold", hint: "Confidence required when only one OCR engine/frame supports a read. 1.00 = accept only reads confirmed by two engines or frames (strictest; see docs/ACCURACY_IMPROVEMENTS.md)." },
  "recognition.min_agreement": { label: "Minimum agreement", hint: "Share of valid reads that must agree on the chosen plate." },
  "recognition.min_plate_detection_confidence": { label: "Minimum plate detection confidence" },
  "recognition.min_vehicle_confidence": { label: "Minimum vehicle detection confidence" },
  "recognition.min_vehicle_area_ratio": { label: "Minimum vehicle size", hint: "Fraction of the frame; ignores small background vehicles." },
  "recognition.video_sample_fps": { label: "Video sampling rate (frames/second)" },
  "recognition.unidentified_min_frames": { label: "Frames before an unidentified vehicle is recorded" },
  "recognition.create_unidentified_visits": { label: "Create visits for vehicles without a readable plate" },
  "recognition.motion_gating": { label: "Skip analysis of unchanging camera frames (saves CPU; at most 2 s delay)" },
  "recognition.unidentified_min_area_ratio": { label: "Minimum size for unidentified vehicles" },
  "recognition.ocr_engines": { label: "OCR engines (JSON list)" },
  "models.vehicle_detector": { label: "Vehicle detector model", hint: "Must exist in the models folder; reload models after changing." },
  "models.plate_detector": { label: "Plate detector model", hint: "Must exist in the models folder; check licence clearance on System health." },
  "models.ocr_model": { label: "OCR model" },
  "dedup.entry_seconds": { label: "Ignore repeat entry reads for (seconds)" },
  "dedup.bay_seconds": { label: "Ignore repeat bay reads for (seconds)" },
  "visits.stale_open_visit_hours": { label: "Treat open visits as stale after (hours)" },
  "workflow.ready_delay_minutes": { label: "Drying / finishing time before “Ready” (minutes)" },
  "workflow.require_paid_bill_for_delivery": { label: "Require a paid bill before delivery" },
  "workflow.allow_bay_skip": { label: "Allow vehicles to skip Bay 2" },
  "workflow.overstay_minutes": { label: "Overstay alert limits per stage (minutes, JSON)" },
  "notifications.checkin_enabled": { label: "Send WhatsApp on check-in" },
  "notifications.ready_enabled": { label: "Send WhatsApp when ready" },
  "notifications.receipt_enabled": { label: "Send WhatsApp receipt" },
  "notifications.language": { label: "Message language code" },
  "notifications.max_attempts": { label: "Maximum send attempts" },
  "notifications.retry_backoff_seconds": { label: "Retry delays (seconds, JSON list)" },
  "notifications.mock_failure_phone_suffix": { label: "Test: simulated failure for numbers ending in", hint: "Only used by the simulated provider." },
  "billing.gst_enabled": { label: "Charge GST" },
  "billing.gst_rate_percent": { label: "GST rate (%)" },
  "billing.sac_code": { label: "SAC code" },
  "billing.counter_cancel_same_day_only": { label: "Counter staff can cancel bills only on the same day" },
  "billing.max_counter_discount_percent": { label: "Largest discount counter staff may give (%)", hint: "Bigger discounts need the owner. Every discount needs a reason." },
  "health.source_offline_seconds": { label: "Alert when a camera is silent for (seconds)" },
  "retention.media_days": { label: "Keep camera images for (days)" },
  "retention.unregistered_read_days": { label: "Keep unregistered plate reads for (days)" },
  "retention.upload_days": { label: "Keep uploaded files for (days)" },
  "retention.inactive_customer_years": { label: "Anonymise inactive customers after (years)" },
  "business.opening_hours": { label: "Opening hours (JSON)", hint: "{\"open\": \"07:00\", \"close\": \"20:00\", \"days\": [0..6]} — Monday is 0. Used for utilisation." },
  "business.consent_notice_version": { label: "Consent notice version", hint: "Change when the notice text changes so new consent is recorded." },
  "business.consent_notice_text": { label: "Consent notice shown to customers" },
};

const GROUPS: Record<string, string> = {
  recognition: "Recognition",
  models: "AI models",
  dedup: "Duplicate reads",
  visits: "Visits",
  workflow: "Workflow",
  notifications: "WhatsApp notifications",
  billing: "Billing",
  health: "Monitoring",
  retention: "Data retention",
  business: "Business",
};

type Kind = "bool" | "number" | "text" | "longtext" | "json";
const kindOf = (def: unknown): Kind =>
  typeof def === "boolean" ? "bool" : typeof def === "number" ? "number" : typeof def === "string" ? (def.length > 80 ? "longtext" : "text") : "json";

/** Value -> editable representation. */
const toDraft = (kind: Kind, v: unknown): string | boolean => (kind === "bool" ? Boolean(v) : kind === "json" ? JSON.stringify(v, null, 2) : v == null ? "" : String(v));

/** Editable representation -> value, or an error message. */
function parseDraft(key: string, kind: Kind, d: string | boolean): { value?: unknown; error?: string } {
  if (kind === "bool") return { value: d };
  if (kind === "text" || kind === "longtext") return { value: d };
  if (kind === "number") {
    const s = String(d).trim();
    if (s === "" || !Number.isFinite(Number(s))) return { error: "Enter a number" };
    const n = Number(s);
    if (!FLOAT_KEYS.has(key) && !Number.isInteger(n)) return { error: "Enter a whole number" };
    const b = BOUNDS[key];
    if (b && (n < b[0] || n > b[1])) return { error: `Must be between ${b[0]} and ${b[1]}` };
    return { value: n };
  }
  try {
    return { value: JSON.parse(String(d)) };
  } catch {
    return { error: "Not valid JSON" };
  }
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const showDefault = (v: unknown) => (typeof v === "string" ? (v.length > 60 ? v.slice(0, 60) + "…" : v || "(empty)") : typeof v === "boolean" ? (v ? "on" : "off") : JSON.stringify(v));

function SettingsForm({ include, exclude, intro }: { include?: string[]; exclude?: string[]; intro?: ReactNode }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings"], queryFn: () => api.get<SettingsResponse>("/settings") });
  const [draft, setDraft] = useState<Record<string, string | boolean>>({});
  const [saved, setSaved] = useState<string[] | null>(null);

  const keys = useMemo(() => {
    if (!q.data) return [];
    return Object.keys(q.data.defaults).filter((k) => (!include || include.some((p) => k.startsWith(p))) && !(exclude ?? []).some((p) => k.startsWith(p)));
  }, [q.data, include, exclude]);
  const kinds = useMemo(() => Object.fromEntries(keys.map((k) => [k, kindOf(q.data!.defaults[k])])) as Record<string, Kind>, [keys, q.data]);

  // Pending edits: key -> parsed result (only keys that differ from the stored value).
  const pending = useMemo(() => {
    const out: Record<string, { value?: unknown; error?: string }> = {};
    if (!q.data) return out;
    for (const [k, d] of Object.entries(draft)) {
      if (!kinds[k]) continue;
      const r = parseDraft(k, kinds[k], d);
      if (r.error || !same(r.value, q.data.values[k])) out[k] = r;
    }
    return out;
  }, [draft, kinds, q.data]);
  const errors = Object.entries(pending).filter(([, r]) => r.error);
  const changed = Object.keys(pending);

  const save = useMutation({
    mutationFn: () => api.put<{ values: Record<string, unknown>; changed: string[] }>("/settings", { values: Object.fromEntries(changed.map((k) => [k, pending[k].value])) }),
    onSuccess: (r) => {
      qc.setQueryData<SettingsResponse>(["settings"], (old) => (old ? { ...old, values: r.values } : old));
      qc.invalidateQueries({ queryKey: ["settings"] });
      setDraft({});
      setSaved(r.changed);
    },
  });

  // Drop the "saved" note when editing again.
  useEffect(() => {
    if (changed.length) setSaved(null);
  }, [changed.length]);

  if (q.isPending) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const { values, defaults } = q.data;

  const valueOf = (k: string) => (k in draft ? draft[k] : toDraft(kinds[k], values[k]));
  const set = (k: string, v: string | boolean) => setDraft((p) => ({ ...p, [k]: v }));
  const groups = new Map<string, string[]>();
  for (const k of keys) {
    const g = k.split(".")[0];
    groups.set(g, [...(groups.get(g) ?? []), k]);
  }

  const aiWasOn = values["recognition.enabled"] !== false;
  const aiNowOff = keys.includes("recognition.enabled") && valueOf("recognition.enabled") === false;

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!changed.length || errors.length) return;
    save.mutate();
  };

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-4">
      {intro}
      {aiNowOff && (
        <Notice tone={aiWasOn ? "amber" : "blue"}>
          <strong>{aiWasOn ? "You are switching AI recognition off." : "AI recognition is off."}</strong> Cameras and uploads will no longer read number plates and no
          visits will be created or moved automatically. <strong>Manual check-in keeps working</strong>: counter staff can still check vehicles in, bay staff can use
          the manual buttons on the tablet, and anyone can use “Record detection manually” on the Cameras page. Billing and WhatsApp messages continue as normal.
        </Notice>
      )}
      {[...groups.entries()].map(([g, ks]) => (
        <Card key={g} title={GROUPS[g] ?? label(g)}>
          <div className="grid gap-x-6 gap-y-4 md:grid-cols-2">
            {ks.map((k) => {
              const kind = kinds[k];
              const meta = META[k];
              const dirty = k in pending;
              const err = pending[k]?.error;
              const isDefault = same(dirty && !err ? pending[k].value : values[k], defaults[k]);
              const b = BOUNDS[k];
              const hint = (
                <span className="flex flex-wrap items-center gap-x-2">
                  {meta?.hint && <span>{meta.hint}</span>}
                  <span>
                    Default: <span className="font-mono">{showDefault(defaults[k])}</span>
                    {b && ` · range ${b[0]}–${b[1]}`}
                  </span>
                  {!isDefault && (
                    <button type="button" className="inline-flex items-center gap-0.5 text-blue-700 underline dark:text-blue-300" onClick={() => set(k, toDraft(kind, defaults[k]))}>
                      <RotateCcw className="h-3 w-3" /> use default
                    </button>
                  )}
                </span>
              );
              const wide = kind === "json" || kind === "longtext";
              return (
                <div key={k} className={clsx("rounded-lg", wide && "md:col-span-2", dirty && "ring-2 ring-amber-400 ring-offset-4 ring-offset-[var(--panel)]")}>
                  {kind === "bool" ? (
                    <div className="flex flex-col">
                      <Checkbox label={<span className="font-medium">{meta?.label ?? label(k.split(".").slice(1).join(" "))}</span>} checked={Boolean(valueOf(k))} onChange={(v) => set(k, v)} />
                      <span className="muted text-xs">{hint}</span>
                    </div>
                  ) : (
                    <Field label={meta?.label ?? label(k.split(".").slice(1).join(" "))} hint={hint} error={err}>
                      {kind === "number" ? (
                        <Input
                          type="number"
                          inputMode="decimal"
                          step={FLOAT_KEYS.has(k) ? (b && b[1] <= 1 ? 0.01 : 0.1) : 1}
                          min={b?.[0]}
                          max={b?.[1]}
                          value={String(valueOf(k))}
                          onChange={(e) => set(k, e.target.value)}
                        />
                      ) : kind === "text" ? (
                        <Input value={String(valueOf(k))} onChange={(e) => set(k, e.target.value)} maxLength={4000} />
                      ) : (
                        <Textarea
                          className={clsx(kind === "json" && "font-mono text-xs")}
                          rows={kind === "json" ? Math.min(8, String(valueOf(k)).split("\n").length + 1) : 4}
                          value={String(valueOf(k))}
                          onChange={(e) => set(k, e.target.value)}
                          spellCheck={kind !== "json"}
                        />
                      )}
                    </Field>
                  )}
                </div>
              );
            })}
          </div>
        </Card>
      ))}

      <div className="panel sticky bottom-0 z-10 flex flex-wrap items-center gap-3 p-3 shadow-lg">
        <span className="muted flex-1 text-sm">
          {changed.length ? `${changed.length} unsaved change${changed.length > 1 ? "s" : ""}` : saved ? (saved.length ? `Saved: ${saved.length} setting${saved.length > 1 ? "s" : ""} changed.` : "Nothing changed.") : "No unsaved changes."}
          {!!errors.length && <span className="ml-2 text-red-600">Fix {errors.length} invalid value{errors.length > 1 ? "s" : ""} first.</span>}
        </span>
        <ErrorBox error={save.error} className="w-full" />
        <Button type="button" variant="ghost" disabled={!Object.keys(draft).length || save.isPending} onClick={() => setDraft({})}>
          Discard
        </Button>
        <Button type="submit" variant="primary" disabled={!changed.length || !!errors.length} loading={save.isPending}>
          <Save className="h-4 w-4" /> Save changes
        </Button>
      </div>
    </form>
  );
}

// ============================================================================= business profile
interface Branch {
  id: number;
  name: string;
  address: string | null;
  phone: string | null;
  gstin: string | null;
  timezone: string;
  bill_prefix: string;
}
const GSTIN_RE = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;

function BusinessTab() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings", "branch"], queryFn: () => api.get<Branch>("/branch") });
  const [form, setForm] = useState({ name: "", address: "", phone: "", gstin: "" });
  const [ok, setOk] = useState(false);
  useEffect(() => {
    if (q.data) setForm({ name: q.data.name ?? "", address: q.data.address ?? "", phone: q.data.phone ?? "", gstin: q.data.gstin ?? "" });
  }, [q.data]);
  const save = useMutation({
    mutationFn: (body: Partial<typeof form>) => api.patch<Branch>("/branch", body),
    onSuccess: (b) => {
      qc.setQueryData(["settings", "branch"], b);
      setOk(true);
    },
  });
  if (q.isPending) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const b = q.data;
  const gstinErr = form.gstin && !GSTIN_RE.test(form.gstin) ? "GSTIN format: 15 characters, e.g. 32ABCDE1234F1Z5" : null;
  const diff = Object.fromEntries(Object.entries(form).filter(([k, v]) => v !== ((b as unknown as Record<string, string | null>)[k] ?? ""))) as Partial<typeof form>;
  const set = (k: keyof typeof form, v: string) => {
    setOk(false);
    setForm((p) => ({ ...p, [k]: v }));
  };

  return (
    <div className="flex flex-col gap-4">
      <Card title="Business profile">
        <form
          className="grid gap-4 md:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (!gstinErr && form.name.trim() && Object.keys(diff).length) save.mutate(diff);
          }}
        >
          <Field label="Business name" error={!form.name.trim() ? "Required" : null}>
            <Input value={form.name} onChange={(e) => set("name", e.target.value)} maxLength={120} required />
          </Field>
          <Field label="Phone" hint="Printed on bills and receipts.">
            <Input value={form.phone} onChange={(e) => set("phone", e.target.value)} maxLength={20} inputMode="tel" />
          </Field>
          <Field label="Address" className="md:col-span-2">
            <Textarea value={form.address} onChange={(e) => set("address", e.target.value)} maxLength={500} rows={3} />
          </Field>
          <Field label="GSTIN" hint="Leave empty if not GST registered." error={gstinErr}>
            <Input value={form.gstin} onChange={(e) => set("gstin", e.target.value.toUpperCase().trim())} maxLength={15} className="font-mono" />
          </Field>
          <div className="muted grid grid-cols-2 gap-2 self-end text-sm">
            <span>Time zone</span>
            <span>{b.timezone}</span>
            <span>Bill number prefix</span>
            <span className="font-mono">{b.bill_prefix}</span>
          </div>
          <div className="flex flex-wrap items-center gap-3 md:col-span-2">
            <Button type="submit" variant="primary" loading={save.isPending} disabled={!Object.keys(diff).length || !!gstinErr || !form.name.trim()}>
              <Save className="h-4 w-4" /> Save profile
            </Button>
            {ok && !Object.keys(diff).length && <span className="text-sm text-emerald-600">Saved.</span>}
            <ErrorBox error={save.error} className="w-full" />
          </div>
        </form>
      </Card>
      <SettingsForm include={["business."]} />
    </div>
  );
}

// ============================================================================= staff accounts
const ROLES: { id: Role; label: string; hint: string }[] = [
  { id: "OWNER", label: "Owner", hint: "Everything, including settings and reports" },
  { id: "COUNTER", label: "Counter", hint: "Check-in, billing, customers, notifications" },
  { id: "BAY", label: "Bay", hint: "Tablet: wash progress and manual detections" },
];

function StaffTab() {
  const qc = useQueryClient();
  const { user: me } = useAuth();
  const q = useQuery({ queryKey: ["users"], queryFn: () => api.get<User[]>("/users") });
  const [creating, setCreating] = useState(false);
  const [resetFor, setResetFor] = useState<User | null>(null);
  const update = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Partial<{ role: Role; active: boolean; name: string; password: string }> }) => api.patch<User>(`/users/${id}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }),
  });

  return (
    <Card
      title="Staff accounts"
      padded={false}
      actions={
        <Button size="sm" variant="primary" onClick={() => setCreating(true)}>
          <Plus className="h-4 w-4" /> Add staff
        </Button>
      }
    >
      {update.error && (
        <div className="p-3">
          <ErrorBox error={update.error} />
        </div>
      )}
      {q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <div className="p-4">
          <ErrorBox error={q.error} />
        </div>
      ) : (
        <Table head={["Name", "Login", "Role", "Status", "Last sign-in", ""]} empty={!q.data.length}>
          {q.data.map((u) => {
            const self = u.id === me?.id;
            const busy = update.isPending && update.variables?.id === u.id;
            return (
              <tr key={u.id} className={clsx(!u.active && "opacity-60")}>
                <td className="font-medium">
                  {u.name} {self && <Badge tone="blue">you</Badge>}
                  {u.must_change_password && <div className="muted text-xs">must change password</div>}
                </td>
                <td className="text-xs">
                  {u.email && <div>{u.email}</div>}
                  {u.phone && <div>{u.phone}</div>}
                </td>
                <td>
                  <Select
                    aria-label={`Role for ${u.name}`}
                    value={u.role}
                    disabled={busy}
                    className="h-8"
                    onChange={(e) => update.mutate({ id: u.id, body: { role: e.target.value as Role } })}
                  >
                    {ROLES.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.label}
                      </option>
                    ))}
                  </Select>
                </td>
                <td>
                  {u.active ? <Badge tone="green">Active</Badge> : <Badge tone="gray">Disabled</Badge>}
                  {u.locked_until && new Date(u.locked_until) > new Date() && <Badge tone="red">Locked until {dateTime(u.locked_until)}</Badge>}
                </td>
                <td className="text-xs whitespace-nowrap">{dateTime(u.last_login_at)}</td>
                <td>
                  <div className="flex flex-wrap justify-end gap-2">
                    <Button size="sm" variant={u.active ? "ghost" : "secondary"} loading={busy} onClick={() => update.mutate({ id: u.id, body: { active: !u.active } })}>
                      {u.active ? "Disable" : "Enable"}
                    </Button>
                    {!self && (
                      <Button size="sm" variant="ghost" onClick={() => setResetFor(u)}>
                        Reset password
                      </Button>
                    )}
                  </div>
                </td>
              </tr>
            );
          })}
        </Table>
      )}
      <p className="muted p-3 text-xs">Disabling an account or resetting its password signs that person out everywhere. Your own role, status and password cannot be changed here.</p>
      <CreateUserModal open={creating} onClose={() => setCreating(false)} />
      <ResetPasswordModal user={resetFor} onClose={() => setResetFor(null)} />
    </Card>
  );
}

function CreateUserModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const empty = { name: "", email: "", phone: "", role: "COUNTER" as Role, password: "" };
  const [f, setF] = useState(empty);
  const m = useMutation({
    mutationFn: () => api.post<User>("/users", { name: f.name.trim(), email: f.email.trim() || null, phone: f.phone.trim() || null, role: f.role, password: f.password }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["users"] });
      setF(empty);
      onClose();
    },
  });
  const noLogin = !f.email.trim() && !f.phone.trim();
  const shortPw = f.password.length > 0 && f.password.length < 8;
  return (
    <Modal open={open} onClose={onClose} title="Add staff account">
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (!noLogin && f.password.length >= 8 && f.name.trim()) m.mutate();
        }}
      >
        <Field label="Name">
          <Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required maxLength={120} autoFocus />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Email" error={noLogin && f.name ? "Enter an email or a phone number to sign in with" : null}>
            <Input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} autoComplete="off" />
          </Field>
          <Field label="Mobile number">
            <Input type="tel" inputMode="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} maxLength={20} autoComplete="off" />
          </Field>
        </div>
        <Field label="Role" hint={ROLES.find((r) => r.id === f.role)?.hint}>
          <Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value as Role })}>
            {ROLES.map((r) => (
              <option key={r.id} value={r.id}>
                {r.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Temporary password" hint="At least 8 characters. Share it privately." error={shortPw ? "At least 8 characters" : null}>
          <Input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} minLength={8} required autoComplete="new-password" />
        </Field>
        <ErrorBox error={m.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={m.isPending} disabled={noLogin || f.password.length < 8 || !f.name.trim()}>
            Create account
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function ResetPasswordModal({ user, onClose }: { user: User | null; onClose: () => void }) {
  const [pw, setPw] = useState("");
  const [done, setDone] = useState(false);
  const m = useMutation({ mutationFn: () => api.patch<User>(`/users/${user!.id}`, { password: pw }), onSuccess: () => setDone(true) });
  const close = () => {
    setPw("");
    setDone(false);
    m.reset();
    onClose();
  };
  return (
    <Modal open={!!user} onClose={close} title={`Reset password — ${user?.name ?? ""}`}>
      {done ? (
        <div className="flex flex-col gap-3">
          <Notice tone="green">Password changed. {user?.name} has been signed out and must use the new password.</Notice>
          <div className="flex justify-end">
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
            if (pw.length >= 8) m.mutate();
          }}
        >
          <Field label="New password" hint="At least 8 characters." error={pw && pw.length < 8 ? "At least 8 characters" : null}>
            <Input type="password" value={pw} onChange={(e) => setPw(e.target.value)} minLength={8} required autoFocus autoComplete="new-password" />
          </Field>
          <ErrorBox error={m.error} />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={m.isPending} disabled={pw.length < 8}>
              Set password
            </Button>
          </div>
        </form>
      )}
    </Modal>
  );
}

// ============================================================================= prices
interface PriceEntry {
  id: number;
  vehicle_type: string;
  amount_paise: number;
  effective_from: string;
  note: string | null;
  created_by: number | null;
  created_at: string;
}

function PricesTab() {
  const q = useQuery({ queryKey: ["prices"], queryFn: () => api.get<{ current: Record<string, PriceEntry>; history: PriceEntry[] }>("/prices") });
  const [editing, setEditing] = useState<string | null>(null);
  if (q.isPending) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const { current, history } = q.data;
  return (
    <div className="flex flex-col gap-4">
      <Card title="Wash prices" padded={false}>
        <Table head={["Vehicle type", "Price", "Since", "Note", ""]}>
          {VEHICLE_TYPES.map((t) => {
            const p = current[t];
            return (
              <tr key={t}>
                <td className="font-medium">{label(t)}</td>
                <td className="tabular-nums">{p ? rupees(p.amount_paise) : <span className="muted">not set</span>}</td>
                <td className="text-xs whitespace-nowrap">{p ? dateTime(p.effective_from) : "—"}</td>
                <td className="max-w-xs text-xs">{p?.note ?? ""}</td>
                <td className="text-right">
                  <Button size="sm" variant="ghost" onClick={() => setEditing(t)}>
                    <Pencil className="h-4 w-4" /> Change
                  </Button>
                </td>
              </tr>
            );
          })}
        </Table>
        <p className="muted p-3 text-xs">New prices apply to bills created from now on. Existing bills keep their price.</p>
      </Card>
      <Card title="Price history" padded={false}>
        <Table head={["When", "Vehicle type", "Price", "Note"]} empty={!history.length}>
          {history.slice(0, 50).map((h) => (
            <tr key={h.id}>
              <td className="text-xs whitespace-nowrap">{dateTime(h.effective_from)}</td>
              <td>{label(h.vehicle_type)}</td>
              <td className="tabular-nums">{rupees(h.amount_paise)}</td>
              <td className="text-xs">{h.note ?? ""}</td>
            </tr>
          ))}
        </Table>
      </Card>
      <PriceModal type={editing} current={editing ? current[editing] : undefined} onClose={() => setEditing(null)} />
    </div>
  );
}

function PriceModal({ type, current, onClose }: { type: string | null; current?: PriceEntry; onClose: () => void }) {
  const qc = useQueryClient();
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  useEffect(() => {
    setAmount(current ? String(current.amount_paise / 100) : "");
    setNote("");
  }, [type, current]);
  const valid = /^\d+(\.\d{1,2})?$/.test(amount.trim()) && Number(amount) <= 100000;
  const m = useMutation({
    mutationFn: () => api.post<PriceEntry>("/prices", { vehicle_type: type, amount_paise: Math.round(Number(amount) * 100), note: note.trim() || null }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["prices"] });
      onClose();
    },
  });
  const close = () => {
    m.reset();
    onClose();
  };
  return (
    <Modal open={!!type} onClose={close} title={`Price for ${label(type)}`}>
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (valid) m.mutate();
        }}
      >
        <Field label="Price (₹)" hint={current ? `Currently ${rupees(current.amount_paise)}` : "No price set yet"} error={amount && !valid ? "Enter an amount up to ₹1,00,000 with at most 2 decimals" : null}>
          <Input inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} required autoFocus />
        </Field>
        <Field label="Note (optional)" hint="Why the price changed — kept in the audit log.">
          <Input value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} />
        </Field>
        <ErrorBox error={m.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={m.isPending} disabled={!valid}>
            Save price
          </Button>
        </div>
      </form>
    </Modal>
  );
}

// ============================================================================= message templates
interface Template {
  id: number;
  code: string;
  language: string;
  provider_template_name: string;
  category: string;
  body: string;
  params: string[];
  enabled: boolean;
  updated_at?: string;
}

/** Highlights {{variables}} in a template body. */
function TemplateBody({ body }: { body: string }) {
  const parts = body.split(/(\{\{[^}]+\}\})/g);
  return (
    <p className="text-sm whitespace-pre-wrap">
      {parts.map((p, i) =>
        /^\{\{[^}]+\}\}$/.test(p) ? (
          <span key={i} className="rounded bg-blue-100 px-1 font-mono text-xs text-blue-800 dark:bg-blue-950 dark:text-blue-200">
            {p}
          </span>
        ) : (
          <span key={i}>{p}</span>
        ),
      )}
    </p>
  );
}

function TemplatesTab() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["templates"], queryFn: () => api.get<Template[]>("/templates") });
  const [editing, setEditing] = useState<Template | "new" | null>(null);
  const toggle = useMutation({
    mutationFn: (t: Template) => api.patch<Template>(`/templates/${t.id}`, { enabled: !t.enabled }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["templates"] }),
  });
  return (
    <div className="flex flex-col gap-4">
      <Notice tone="blue">
        WhatsApp business messages must use templates approved by Meta. The “provider template name” must match the approved template exactly, and the variables listed
        here are sent in order as {"{{1}}"}, {"{{2}}"}, … The body below is the preview text used in the app and by the simulated provider.
      </Notice>
      <div className="flex justify-end">
        <Button variant="primary" onClick={() => setEditing("new")}>
          <Plus className="h-4 w-4" /> New template
        </Button>
      </div>
      <ErrorBox error={toggle.error} />
      {q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <ErrorBox error={q.error} />
      ) : !q.data.length ? (
        <Empty>No templates yet.</Empty>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {q.data.map((t) => (
            <Card
              key={t.id}
              title={
                <span className="flex flex-wrap items-center gap-2">
                  <span className="font-mono">{t.code}</span>
                  <Badge tone="violet">{t.language}</Badge>
                  {t.enabled ? <Badge tone="green">Enabled</Badge> : <Badge tone="gray">Disabled</Badge>}
                </span>
              }
              actions={
                <>
                  <Button size="sm" variant="ghost" loading={toggle.isPending && toggle.variables?.id === t.id} onClick={() => toggle.mutate(t)}>
                    {t.enabled ? "Disable" : "Enable"}
                  </Button>
                  <Button size="sm" onClick={() => setEditing(t)}>
                    <Pencil className="h-4 w-4" /> Edit
                  </Button>
                </>
              }
            >
              <div className="muted mb-2 text-xs">
                Provider template <span className="font-mono">{t.provider_template_name}</span> · {label(t.category)}
              </div>
              <TemplateBody body={t.body} />
              {!!t.params.length && (
                <div className="muted mt-2 text-xs">
                  Variables: {t.params.map((p, i) => `{{${i + 1}}} = ${p}`).join(", ")}
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
      <TemplateModal value={editing} onClose={() => setEditing(null)} />
    </div>
  );
}

function TemplateModal({ value, onClose }: { value: Template | "new" | null; onClose: () => void }) {
  const qc = useQueryClient();
  const isNew = value === "new";
  const [f, setF] = useState({ code: "", language: "en", provider_template_name: "", category: "UTILITY", body: "", params: "", enabled: true });
  useEffect(() => {
    if (value && value !== "new")
      setF({ code: value.code, language: value.language, provider_template_name: value.provider_template_name, category: value.category, body: value.body, params: value.params.join(", "), enabled: value.enabled });
    else if (value === "new") setF({ code: "", language: "en", provider_template_name: "", category: "UTILITY", body: "", params: "", enabled: true });
  }, [value]);
  const params = f.params
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  const m = useMutation({
    mutationFn: () =>
      isNew
        ? api.post<Template>("/templates", { code: f.code.trim().toUpperCase(), language: f.language.trim(), provider_template_name: f.provider_template_name.trim(), category: f.category, body: f.body, params, enabled: f.enabled })
        : api.patch<Template>(`/templates/${(value as Template).id}`, { provider_template_name: f.provider_template_name.trim(), body: f.body, params, enabled: f.enabled }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["templates"] });
      onClose();
    },
  });
  const close = () => {
    m.reset();
    onClose();
  };
  const valid = f.provider_template_name.trim().length >= 2 && f.body.trim().length > 0 && f.body.length <= 1024 && (!isNew || (f.code.trim().length >= 2 && f.language.trim()));
  return (
    <Modal open={!!value} onClose={close} title={isNew ? "New message template" : `Edit template ${(value as Template | null)?.code ?? ""}`} wide>
      <form
        className="grid gap-3 md:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (valid) m.mutate();
        }}
      >
        <Field label="Code" hint="e.g. READY, CHECKIN, RECEIPT">
          <Input value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase() })} disabled={!isNew} maxLength={40} className="font-mono" />
        </Field>
        <Field label="Language" hint="e.g. en, ml">
          <Input value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })} disabled={!isNew} maxLength={10} />
        </Field>
        <Field label="Provider template name" hint="Exactly as approved in WhatsApp Manager.">
          <Input value={f.provider_template_name} onChange={(e) => setF({ ...f, provider_template_name: e.target.value })} maxLength={100} className="font-mono" required />
        </Field>
        <Field label="Category">
          <Select value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} disabled={!isNew}>
            {["UTILITY", "MARKETING", "AUTHENTICATION"].map((c) => (
              <option key={c} value={c}>
                {label(c)}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Message body" className="md:col-span-2" hint={`${f.body.length}/1024 characters. Use {{name}}-style variables.`} error={f.body.length > 1024 ? "Too long" : null}>
          <Textarea value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} rows={5} required />
        </Field>
        <Field label="Variables in order (comma separated)" className="md:col-span-2" hint={params.length ? params.map((p, i) => `{{${i + 1}}} = ${p}`).join(", ") : "e.g. customer_name, plate, amount"}>
          <Input value={f.params} onChange={(e) => setF({ ...f, params: e.target.value })} className="font-mono" />
        </Field>
        <Checkbox label="Enabled" checked={f.enabled} onChange={(v) => setF({ ...f, enabled: v })} />
        {f.body && (
          <div className="rounded-lg bg-[var(--panel-2)] p-3 md:col-span-2">
            <div className="muted mb-1 text-xs font-medium uppercase">Preview</div>
            <TemplateBody body={f.body} />
          </div>
        )}
        <ErrorBox error={m.error} className="md:col-span-2" />
        <div className="flex justify-end gap-2 md:col-span-2">
          <Button type="button" variant="ghost" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={m.isPending} disabled={!valid}>
            {isNew ? "Create template" : "Save template"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
