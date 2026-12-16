/** WhatsApp outbox. Simulated (mock provider) messages are always labelled as such: never shown as delivered. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, RotateCw, X } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api } from "../api/client";
import type { Notification } from "../api/types";
import { Badge, Button, Card, ErrorBox, Field, Input, Modal, Notice, PageHeader, Pager, Select, Spinner, Table, Tabs, type Tone } from "../components/ui";
import { useAuth } from "../lib/auth";
import { dateTime, label } from "../lib/format";
import { linkCls } from "./Visits";

interface Provider {
  name: string;
  is_simulated: boolean;
}
interface NotificationPage {
  items: Notification[];
  total: number;
  provider: Provider;
}
interface NotificationEvent {
  id: number;
  status: string;
  detail: string | null;
  created_at: string;
}
interface Template {
  id: number;
  code: string;
  language: string;
  provider_template_name: string;
  category: string;
  body: string;
  params: string[];
  enabled: boolean;
}
interface InboundResult {
  id: number;
  from_phone: string | null;
  body: string | null;
  matched_customer_id: number | null;
  action: string | null;
}

const LIMIT = 50;
const STATUSES = ["QUEUED", "SENDING", "UNCERTAIN", "SENT", "DELIVERED", "READ", "FAILED", "CANCELLED"];
const STATUS_TONE: Record<string, Tone> = { QUEUED: "blue", SENDING: "blue", UNCERTAIN: "amber", SENT: "cyan", DELIVERED: "green", READ: "green", FAILED: "red", CANCELLED: "gray" };

/** Status as reported by the API. Simulated messages get an amber tone and an explicit SIMULATED badge. */
export function DeliveryBadge({ n }: { n: Pick<Notification, "status" | "delivery_label" | "is_simulated"> }) {
  if (n.is_simulated)
    return (
      <span className="flex flex-wrap gap-1">
        <Badge tone="violet" title="Mock provider: nothing was sent to the customer">
          SIMULATED
        </Badge>
        <Badge tone="amber" title="Simulated status, not a real delivery">
          {n.delivery_label}
        </Badge>
      </span>
    );
  return <Badge tone={STATUS_TONE[n.status] ?? "gray"}>{n.delivery_label}</Badge>;
}

const SimulatedNotice = () => (
  <Notice>
    <strong>Simulation mode.</strong> The mock WhatsApp provider is active: no messages are actually sent to customers. Statuses marked SIMULATED are not real deliveries.
  </Notice>
);

export default function Notifications() {
  const [sp, setSp] = useSearchParams();
  const { can } = useAuth();
  const [tab, setTab] = useState<"outbox" | "templates">("outbox");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [openId, setOpenId] = useState<number | null>(null);
  const [simulating, setSimulating] = useState(false);
  const visitId = sp.get("visit_id");
  const customerId = sp.get("customer_id");

  const params = { status: status || undefined, visit_id: visitId || undefined, customer_id: customerId || undefined, limit: LIMIT, offset };
  const list = useQuery({
    queryKey: ["notifications", "list", params],
    queryFn: () => api.get<NotificationPage>("/notifications", params),
    placeholderData: keepPreviousData,
  });
  const provider = list.data?.provider;
  const items = list.data?.items ?? [];
  const clearScope = () => {
    setSp({});
    setOffset(0);
  };

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Notifications"
        sub={provider ? `WhatsApp provider: ${provider.name}${provider.is_simulated ? " (simulated)" : ""}` : "WhatsApp messages"}
        actions={
          can("OWNER") &&
          provider?.is_simulated && (
            <Button onClick={() => setSimulating(true)}>
              <FlaskConical className="h-4 w-4" /> Simulate customer reply
            </Button>
          )
        }
      />
      {provider?.is_simulated && <SimulatedNotice />}

      <Tabs
        tabs={[
          { id: "outbox", label: "Outbox" },
          { id: "templates", label: "Templates" },
        ]}
        value={tab}
        onChange={setTab}
      />

      {tab === "templates" ? (
        <Templates />
      ) : (
        <>
          <div className="flex flex-wrap items-end gap-3">
            <Field label="Status" className="w-48">
              <Select
                value={status}
                onChange={(e) => {
                  setStatus(e.target.value);
                  setOffset(0);
                }}
              >
                <option value="">All</option>
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {label(s)}
                  </option>
                ))}
              </Select>
            </Field>
            {(visitId || customerId) && (
              <span className="flex h-10 items-center gap-2 rounded-lg bg-[var(--panel-2)] px-3 text-sm">
                {visitId ? (
                  <>
                    Visit{" "}
                    <Link className={linkCls} to={`/visits/${visitId}`}>
                      #{visitId}
                    </Link>
                  </>
                ) : (
                  <>
                    Customer{" "}
                    <Link className={linkCls} to={`/customers/${customerId}`}>
                      #{customerId}
                    </Link>
                  </>
                )}
                <button onClick={clearScope} aria-label="Show all messages" className="rounded p-1 hover:bg-[var(--panel)]">
                  <X className="h-4 w-4" />
                </button>
              </span>
            )}
          </div>
          <ErrorBox error={list.error} />
          <Card padded={false}>
            {list.isPending ? (
              <Spinner />
            ) : (
              <>
                <Table head={["Queued", "Message", "To", "Status", "Attempts", "Visit", "Error"]} empty={!items.length}>
                  {items.map((n) => (
                    <tr key={n.id} className="cursor-pointer hover:bg-[var(--panel-2)]" onClick={() => setOpenId(n.id)}>
                      <td className="whitespace-nowrap">{dateTime(n.queued_at)}</td>
                      <td>
                        <div className="font-medium">{label(n.template_code)}</div>
                        <div className="muted max-w-xs truncate text-xs" title={n.rendered_body}>
                          {n.rendered_body}
                        </div>
                      </td>
                      <td className="whitespace-nowrap">{n.to_phone ?? "—"}</td>
                      <td>
                        <DeliveryBadge n={n} />
                      </td>
                      <td className="tabular-nums">
                        {n.attempts}/{n.max_attempts}
                      </td>
                      <td onClick={(e) => e.stopPropagation()}>
                        {n.visit_id ? (
                          <Link className={linkCls} to={`/visits/${n.visit_id}`}>
                            #{n.visit_id}
                          </Link>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="max-w-xs text-xs text-red-600">{n.error || <span className="muted">—</span>}</td>
                    </tr>
                  ))}
                </Table>
                <Pager total={list.data?.total ?? 0} limit={LIMIT} offset={offset} onChange={setOffset} />
              </>
            )}
          </Card>
        </>
      )}

      {openId != null && <NotificationModal id={openId} onClose={() => setOpenId(null)} />}
      {simulating && <SimulateInboundModal onClose={() => setSimulating(false)} />}
    </div>
  );
}

function NotificationModal({ id, onClose }: { id: number; onClose: () => void }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["notifications", "detail", id], queryFn: () => api.get<Notification & { events: NotificationEvent[] }>(`/notifications/${id}`) });
  const resend = useMutation({
    mutationFn: () => api.post<Notification>(`/notifications/${id}/resend`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });
  const n = q.data;
  return (
    <Modal open onClose={onClose} title={n ? `${label(n.template_code)} message` : "Message"} wide>
      {q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <ErrorBox error={q.error} />
      ) : (
        n && (
          <div className="flex flex-col gap-4">
            {n.is_simulated && <SimulatedNotice />}
            <div className="flex flex-wrap items-center gap-2">
              <DeliveryBadge n={n} />
              <span className="muted text-sm">
                {n.provider} · {n.language} · attempt {n.attempts}/{n.max_attempts}
              </span>
            </div>
            <div className="rounded-lg bg-[var(--panel-2)] p-3 text-sm whitespace-pre-wrap">{n.rendered_body}</div>
            <dl className="grid grid-cols-[8rem_1fr] gap-x-3 gap-y-1 text-sm">
              <dt className="muted">To</dt>
              <dd>{n.to_phone ?? "—"}</dd>
              <dt className="muted">Customer</dt>
              <dd>
                {n.customer_id ? (
                  <Link className={linkCls} to={`/customers/${n.customer_id}`} onClick={onClose}>
                    #{n.customer_id}
                  </Link>
                ) : (
                  "—"
                )}
              </dd>
              <dt className="muted">Visit</dt>
              <dd>
                {n.visit_id ? (
                  <Link className={linkCls} to={`/visits/${n.visit_id}`} onClick={onClose}>
                    #{n.visit_id}
                  </Link>
                ) : (
                  "—"
                )}
              </dd>
              <dt className="muted">Bill</dt>
              <dd>
                {n.bill_id ? (
                  <Link className={linkCls} to={`/billing/${n.bill_id}`} onClick={onClose}>
                    #{n.bill_id}
                  </Link>
                ) : (
                  "—"
                )}
              </dd>
              <dt className="muted">Queued</dt>
              <dd>{dateTime(n.queued_at)}</dd>
              <dt className="muted">Sent</dt>
              <dd>{dateTime(n.sent_at)}</dd>
              <dt className="muted">{n.is_simulated ? "Delivered (simulated)" : "Delivered"}</dt>
              <dd>{dateTime(n.delivered_at)}</dd>
              <dt className="muted">{n.is_simulated ? "Read (simulated)" : "Read"}</dt>
              <dd>{dateTime(n.read_at)}</dd>
              <dt className="muted">Failed</dt>
              <dd>{dateTime(n.failed_at)}</dd>
              <dt className="muted">Next attempt</dt>
              <dd>{dateTime(n.next_attempt_at)}</dd>
              <dt className="muted">Provider id</dt>
              <dd className="font-mono text-xs break-all">{n.provider_message_id ?? "—"}</dd>
              {n.error && (
                <>
                  <dt className="muted">Error</dt>
                  <dd className="text-red-600">{n.error}</dd>
                </>
              )}
            </dl>
            <div>
              <h3 className="muted mb-2 text-xs font-medium uppercase">Status history</h3>
              {n.events.length ? (
                <ul className="flex flex-col gap-1 text-sm">
                  {n.events.map((e) => (
                    <li key={e.id} className="flex flex-wrap items-center gap-2">
                      <span className="muted w-28 shrink-0 text-xs">{dateTime(e.created_at)}</span>
                      <Badge tone={n.is_simulated ? "amber" : (STATUS_TONE[e.status] ?? "gray")}>
                        {n.is_simulated ? "SIMULATED " : ""}
                        {e.status}
                      </Badge>
                      {e.detail && <span className="muted text-xs">{e.detail}</span>}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="muted text-sm">No status updates yet.</p>
              )}
            </div>
            {resend.isSuccess && <Notice tone="green">Queued again as a new message.</Notice>}
            <ErrorBox error={resend.error} />
            <div className="flex justify-end gap-2">
              <Button onClick={onClose}>Close</Button>
              <Button variant="primary" onClick={() => resend.mutate()} loading={resend.isPending} disabled={resend.isSuccess}>
                <RotateCw className="h-4 w-4" /> Resend
              </Button>
            </div>
          </div>
        )
      )}
    </Modal>
  );
}

function Templates() {
  const q = useQuery({ queryKey: ["templates"], queryFn: () => api.get<Template[]>("/templates") });
  if (q.isPending) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  return (
    <div className="flex flex-col gap-3">
      <p className="muted text-sm">Read-only. The owner edits templates in Settings.</p>
      <div className="grid gap-3 md:grid-cols-2">
        {q.data.map((t) => (
          <Card
            key={t.id}
            title={
              <span className="flex flex-wrap items-center gap-2">
                {label(t.code)} <Badge>{t.language}</Badge> {!t.enabled && <Badge tone="red">Disabled</Badge>}
              </span>
            }
          >
            <div className="rounded-lg bg-[var(--panel-2)] p-3 text-sm whitespace-pre-wrap">{t.body}</div>
            <div className="muted mt-2 text-xs">
              Provider template: <span className="font-mono">{t.provider_template_name}</span> · {label(t.category)}
              {t.params.length ? ` · params: ${t.params.join(", ")}` : ""}
            </div>
          </Card>
        ))}
        {!q.data.length && <p className="muted text-sm">No templates configured.</p>}
      </div>
    </div>
  );
}

/** Owner + mock provider only: test STOP/START handling as if the customer had replied. */
function SimulateInboundModal({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const [phone, setPhone] = useState("");
  const [body, setBody] = useState("STOP");
  const sim = useMutation({
    mutationFn: () => api.post<InboundResult>("/notifications/simulate-inbound", { phone: phone.trim(), body: body.trim() }),
    onSuccess: () => ["notifications", "customers", "customer"].forEach((k) => qc.invalidateQueries({ queryKey: [k] })),
  });
  const r = sim.data;
  return (
    <Modal open onClose={onClose} title="Simulate customer reply">
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          sim.mutate();
        }}
      >
        <Notice tone="blue">Test only (mock provider). Pretends a customer sent this WhatsApp message to the business. STOP withdraws consent; START re-grants it.</Notice>
        <Field label="Customer phone">
          <Input type="tel" inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value)} maxLength={20} required autoFocus />
        </Field>
        <Field label="Message">
          <Input value={body} onChange={(e) => setBody(e.target.value)} maxLength={500} required />
        </Field>
        <div className="flex gap-2">
          {["STOP", "START"].map((w) => (
            <Button key={w} type="button" size="sm" variant={body === w ? "primary" : "secondary"} onClick={() => setBody(w)}>
              {w}
            </Button>
          ))}
        </div>
        {r && (
          <Notice tone="green">
            Received. Action: <strong>{label(r.action)}</strong>
            {r.matched_customer_id ? (
              <>
                {" "}
                · customer{" "}
                <Link className={linkCls} to={`/customers/${r.matched_customer_id}`} onClick={onClose}>
                  #{r.matched_customer_id}
                </Link>
              </>
            ) : (
              " · no matching customer"
            )}
          </Notice>
        )}
        <ErrorBox error={sim.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Close
          </Button>
          <Button type="submit" variant="primary" loading={sim.isPending} disabled={!phone.trim() || !body.trim()}>
            Simulate
          </Button>
        </div>
      </form>
    </Modal>
  );
}
