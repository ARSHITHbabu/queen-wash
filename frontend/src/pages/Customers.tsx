/** Customers: search, walk-in registration, detail with consent ledger and DPDP actions. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Car, Download, Pencil, Plus, Search, ShieldOff, UserPlus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api } from "../api/client";
import type { Customer, Page, Vehicle, Visit } from "../api/types";
import { ConsentNotice, PlateInput, VehicleTypeSelect } from "../components/domain";
import { Badge, Button, Card, Checkbox, Empty, ErrorBox, Field, Input, Modal, Notice, PageHeader, Pager, Select, Spinner, Table, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { date, dateTime, label, rupees } from "../lib/format";
import { VehicleFormModal } from "./Vehicles";
import { ReasonModal, VisitTable, linkCls, useDebounced } from "./Visits";

interface CustomerRow extends Customer {
  total_spend_paise?: number;
}

interface ConsentRecord {
  id: number;
  purpose: string;
  action: string;
  method: string;
  notice_version: string | null;
  user_id: number | null;
  created_at: string;
}

interface CustomerDetail extends Customer {
  vehicles: Vehicle[];
  visit_count: number;
  consent_history: ConsentRecord[];
}

const LIMIT = 50;
const INACTIVE_OPTIONS = [30, 60, 90, 180, 365];
const COUNTER_METHODS = ["COUNTER_VERBAL", "COUNTER_WRITTEN"];
const CONSENT_TEXT = "Customer agrees to receive WhatsApp updates (wash status and receipts)";

function invalidateCustomerData(qc: ReturnType<typeof useQueryClient>) {
  ["customers", "customer", "vehicles", "vehicle", "visits"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
}

export function ConsentBadge({ c }: { c: Pick<Customer, "whatsapp_consent" | "opted_out_at" | "anonymised"> }) {
  if (c.anonymised) return <Badge tone="gray">Anonymised</Badge>;
  if (c.whatsapp_consent) return <Badge tone="green">WhatsApp: yes</Badge>;
  return c.opted_out_at ? <Badge tone="red">Opted out</Badge> : <Badge tone="gray">WhatsApp: no</Badge>;
}

const phoneProps = { type: "tel", inputMode: "tel", autoComplete: "off", maxLength: 20, placeholder: "98470 12345" } as const;

// ----------------------------------------------------------------------------- list

export default function Customers() {
  const [text, setText] = useState("");
  const q = useDebounced(text.trim());
  const [inactive, setInactive] = useState("");
  const [offset, setOffset] = useState(0);
  const [modal, setModal] = useState<"new" | "walkin" | null>(null);

  const params = { q: q || undefined, inactive_days: inactive || undefined, limit: LIMIT, offset };
  const list = useQuery({
    queryKey: ["customers", "list", params],
    queryFn: () => api.get<Page<CustomerRow>>("/customers", params),
    placeholderData: keepPreviousData,
  });
  const items = list.data?.items ?? [];

  return (
    <div>
      <PageHeader
        title="Customers"
        sub={list.data ? `${list.data.total} customer${list.data.total === 1 ? "" : "s"}${inactive ? ` inactive for ${inactive}+ days` : ""}` : undefined}
        actions={
          <>
            <Button onClick={() => setModal("new")}>
              <Plus className="h-4 w-4" /> New customer
            </Button>
            <Button variant="primary" onClick={() => setModal("walkin")}>
              <UserPlus className="h-4 w-4" /> Register walk-in
            </Button>
          </>
        }
      />
      <Card className="mb-4">
        <div className="grid gap-3 sm:grid-cols-[1fr_14rem]">
          <Field label="Search">
            <div className="relative">
              <Search className="muted pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2" />
              <Input
                className="w-full pl-9"
                type="search"
                value={text}
                onChange={(e) => {
                  setText(e.target.value);
                  setOffset(0);
                }}
                placeholder="Name, phone or plate"
                autoFocus
              />
            </div>
          </Field>
          <Field label="Inactive for">
            <Select
              value={inactive}
              onChange={(e) => {
                setInactive(e.target.value);
                setOffset(0);
              }}
            >
              <option value="">Any activity</option>
              {INACTIVE_OPTIONS.map((d) => (
                <option key={d} value={d}>
                  {d}+ days
                </option>
              ))}
            </Select>
          </Field>
        </div>
      </Card>
      <ErrorBox error={list.error} className="mb-4" />
      <Card padded={false}>
        {list.isPending ? (
          <Spinner />
        ) : (
          <>
            <Table head={["Customer", "Phone", "Vehicles", "Visits", "Last visit", "Total spend", "WhatsApp"]} empty={!items.length}>
              {items.map((c) => (
                <tr key={c.id}>
                  <td>
                    <Link className={linkCls} to={`/customers/${c.id}`}>
                      {c.name || "Unnamed"}
                    </Link>
                  </td>
                  <td className="whitespace-nowrap">{c.phone ?? "—"}</td>
                  <td>{c.plates?.length ? <span className="plate text-xs">{c.plates.join(", ")}</span> : <span className="muted">—</span>}</td>
                  <td>{c.visit_count ?? "—"}</td>
                  <td className="whitespace-nowrap">{date(c.last_visit_at)}</td>
                  <td className="whitespace-nowrap">{rupees(c.total_spend_paise)}</td>
                  <td>
                    <ConsentBadge c={c} />
                  </td>
                </tr>
              ))}
            </Table>
            <Pager total={list.data?.total ?? 0} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </Card>
      {modal === "new" && <NewCustomerModal onClose={() => setModal(null)} />}
      {modal === "walkin" && <WalkInModal onClose={() => setModal(null)} />}
    </div>
  );
}

function NewCustomerModal({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [f, setF] = useState({ phone: "", name: "", consent: false, notes: "" });
  const create = useMutation({
    mutationFn: () => api.post<Customer>("/customers", { phone: f.phone.trim(), name: f.name.trim() || null, whatsapp_consent: f.consent, notes: f.notes.trim() || null }),
    onSuccess: (c) => {
      invalidateCustomerData(qc);
      onClose();
      nav(`/customers/${c.id}`);
    },
  });
  return (
    <Modal open onClose={onClose} title="New customer">
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate();
        }}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Phone">
            <Input {...phoneProps} value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} required autoFocus />
          </Field>
          <Field label="Name">
            <Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} maxLength={120} />
          </Field>
        </div>
        <ConsentNotice />
        <Checkbox label={CONSENT_TEXT} checked={f.consent} onChange={(consent) => setF({ ...f, consent })} />
        <Field label="Notes">
          <Textarea value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} maxLength={2000} />
        </Field>
        <ErrorBox error={create.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" size="lg" loading={create.isPending} disabled={!f.phone.trim()}>
            Create customer
          </Button>
        </div>
      </form>
    </Modal>
  );
}

/** Customer + vehicle in one screen; field order follows the counter conversation (plate first). */
export function WalkInModal({ onClose, initialPlate = "" }: { onClose: () => void; initialPlate?: string }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [f, setF] = useState({ plate: initialPlate, vehicle_type: "CAR", phone: "", name: "", consent: false, make: "", model: "", colour: "" });
  const set = (p: Partial<typeof f>) => setF((x) => ({ ...x, ...p }));
  const reg = useMutation({
    mutationFn: () =>
      api.post<{ customer: Customer; vehicle: Vehicle; customer_created: boolean }>("/registrations", {
        plate: f.plate.trim(),
        vehicle_type: f.vehicle_type,
        phone: f.phone.trim(),
        name: f.name.trim() || null,
        whatsapp_consent: f.consent,
        make: f.make.trim() || null,
        model: f.model.trim() || null,
        colour: f.colour.trim() || null,
      }),
    onSuccess: (r) => {
      invalidateCustomerData(qc);
      onClose();
      nav(`/customers/${r.customer.id}`);
    },
  });
  return (
    <Modal open onClose={onClose} title="Register walk-in" wide>
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          reg.mutate();
        }}
      >
        <div className="grid gap-3 md:grid-cols-2">
          <Field label="Plate">
            <PlateInput value={f.plate} onChange={(plate) => set({ plate })} autoFocus required />
          </Field>
          <Field label="Vehicle type">
            <VehicleTypeSelect value={f.vehicle_type} onChange={(vehicle_type) => set({ vehicle_type })} />
          </Field>
          <Field label="Phone" hint="An existing customer with this phone is reused.">
            <Input {...phoneProps} value={f.phone} onChange={(e) => set({ phone: e.target.value })} required />
          </Field>
          <Field label="Name">
            <Input value={f.name} onChange={(e) => set({ name: e.target.value })} maxLength={120} />
          </Field>
        </div>
        <ConsentNotice />
        <Checkbox label={CONSENT_TEXT} checked={f.consent} onChange={(consent) => set({ consent })} />
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Make (optional)">
            <Input value={f.make} onChange={(e) => set({ make: e.target.value })} maxLength={60} />
          </Field>
          <Field label="Model (optional)">
            <Input value={f.model} onChange={(e) => set({ model: e.target.value })} maxLength={60} />
          </Field>
          <Field label="Colour (optional)">
            <Input value={f.colour} onChange={(e) => set({ colour: e.target.value })} maxLength={30} />
          </Field>
        </div>
        <ErrorBox error={reg.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" size="lg" loading={reg.isPending} disabled={f.plate.trim().length < 2 || !f.phone.trim()}>
            Register
          </Button>
        </div>
      </form>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- detail

export function CustomerPage() {
  const id = Number(useParams().id);
  const { can } = useAuth();
  const owner = can("OWNER");
  const qc = useQueryClient();
  const nav = useNavigate();
  const [modal, setModal] = useState<"edit" | "consent" | "vehicle" | "anonymise" | null>(null);
  const [visitOffset, setVisitOffset] = useState(0);
  const [exportErr, setExportErr] = useState<unknown>(null);
  const [exporting, setExporting] = useState(false);

  const detail = useQuery({ queryKey: ["customer", id], queryFn: () => api.get<CustomerDetail>(`/customers/${id}`), enabled: Number.isFinite(id) });
  // Separate query so visit changes refresh live (visit.* invalidates ["visits"]).
  const visits = useQuery({
    queryKey: ["visits", "customer", id, visitOffset],
    queryFn: () => api.get<Page<Visit>>("/visits", { customer_id: id, limit: 20, offset: visitOffset }),
    enabled: Number.isFinite(id),
    placeholderData: keepPreviousData,
  });

  const anonymise = useMutation({
    mutationFn: (reason: string) => api.post<Customer>(`/customers/${id}/anonymise`, { reason }),
    onSuccess: () => {
      invalidateCustomerData(qc);
      setModal(null);
    },
  });

  async function exportData() {
    setExporting(true);
    setExportErr(null);
    try {
      const data = await api.get<unknown>(`/customers/${id}/export`);
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `customer-${id}-export.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setExportErr(e);
    } finally {
      setExporting(false);
    }
  }

  if (detail.isPending) return <Spinner />;
  if (detail.error) return <ErrorBox error={detail.error} />;
  const c = detail.data;
  const locked = c.anonymised;

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-2">
            {c.name || "Unnamed customer"} <ConsentBadge c={c} />
          </span>
        }
        sub={
          <>
            <Link to="/customers" className={linkCls}>
              Customers
            </Link>{" "}
            · {c.phone ?? "—"} · since {date(c.created_at)}
          </>
        }
        actions={
          <>
            {!locked && (
              <Button onClick={() => setModal("edit")}>
                <Pencil className="h-4 w-4" /> Edit
              </Button>
            )}
            <Button onClick={() => nav(`/notifications?customer_id=${c.id}`)}>
              <Bell className="h-4 w-4" /> Messages
            </Button>
            {owner && (
              <Button onClick={exportData} loading={exporting} title="Download all data held about this customer (audited)">
                <Download className="h-4 w-4" /> Export data
              </Button>
            )}
            {owner && !locked && (
              <Button variant="danger" onClick={() => setModal("anonymise")}>
                <ShieldOff className="h-4 w-4" /> Anonymise
              </Button>
            )}
          </>
        }
      />
      <ErrorBox error={exportErr} />
      {locked && <Notice tone="blue">This customer has been anonymised. Name and phone were removed; visit and bill totals are kept for accounting.</Notice>}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Details">
          <dl className="grid grid-cols-[7rem_1fr] gap-x-3 gap-y-2 text-sm">
            <dt className="muted">Name</dt>
            <dd>{c.name || "—"}</dd>
            <dt className="muted">Phone</dt>
            <dd>{c.phone ?? "—"}</dd>
            <dt className="muted">Visits</dt>
            <dd>{c.visit_count}</dd>
            <dt className="muted">Customer since</dt>
            <dd>{date(c.created_at)}</dd>
            <dt className="muted">Notes</dt>
            <dd className="whitespace-pre-wrap">{c.notes || "—"}</dd>
          </dl>
        </Card>

        <Card
          title="WhatsApp consent"
          actions={
            !locked && (
              <Button size="sm" variant={c.whatsapp_consent ? "secondary" : "primary"} onClick={() => setModal("consent")}>
                {c.whatsapp_consent ? "Withdraw consent" : "Record consent"}
              </Button>
            )
          }
        >
          <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
            <ConsentBadge c={c} />
            {c.whatsapp_consent && <span className="muted">since {dateTime(c.consent_at)}</span>}
            {!c.whatsapp_consent && c.opted_out_at && <span className="muted">opted out {dateTime(c.opted_out_at)}</span>}
          </div>
          {c.consent_history.length ? (
            <ul className="flex flex-col gap-1 text-sm">
              {c.consent_history.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center gap-2 rounded-lg bg-[var(--panel-2)] px-2 py-1.5">
                  <Badge tone={r.action === "GRANT" ? "green" : "red"}>{label(r.action)}</Badge>
                  <span>{label(r.method)}</span>
                  <span className="muted text-xs">{label(r.purpose)}</span>
                  {r.notice_version && <span className="muted text-xs">notice v{r.notice_version}</span>}
                  <span className="muted ml-auto text-xs">{dateTime(r.created_at)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted text-sm">No consent records.</p>
          )}
        </Card>
      </div>

      <Card
        title={`Vehicles (${c.vehicles.length})`}
        actions={
          !locked && (
            <Button size="sm" onClick={() => setModal("vehicle")}>
              <Car className="h-4 w-4" /> Add vehicle
            </Button>
          )
        }
        padded={false}
      >
        {c.vehicles.length ? (
          <Table head={["Plate", "Type", "Vehicle", "Registered"]}>
            {c.vehicles.map((v) => (
              <tr key={v.id}>
                <td>
                  <Link to={`/vehicles/${v.id}`} className="plate hover:underline">
                    {v.plate_display}
                  </Link>
                </td>
                <td>{label(v.vehicle_type)}</td>
                <td>{[v.colour, v.make, v.model].filter(Boolean).join(" ") || "—"}</td>
                <td className="whitespace-nowrap">{date(v.created_at)}</td>
              </tr>
            ))}
          </Table>
        ) : (
          <Empty>No vehicles linked.</Empty>
        )}
      </Card>

      <Card title={`Visits${visits.data ? ` (${visits.data.total})` : ""}`} padded={false}>
        <ErrorBox error={visits.error} className="m-3" />
        {visits.isPending ? (
          <Spinner />
        ) : (
          <>
            <VisitTable visits={visits.data?.items ?? []} showCustomer={false} />
            <Pager total={visits.data?.total ?? 0} limit={20} offset={visitOffset} onChange={setVisitOffset} />
          </>
        )}
      </Card>

      {modal === "edit" && <EditCustomerModal customer={c} onClose={() => setModal(null)} />}
      {modal === "consent" && <ConsentModal customer={c} onClose={() => setModal(null)} />}
      <VehicleFormModal open={modal === "vehicle"} onClose={() => setModal(null)} customerId={c.id} />
      <AnonymiseModal
        open={modal === "anonymise"}
        onClose={() => {
          anonymise.reset();
          setModal(null);
        }}
        onConfirm={(r) => anonymise.mutate(r)}
        pending={anonymise.isPending}
        error={anonymise.error}
        name={c.name}
      />
    </div>
  );
}

function AnonymiseModal(props: { open: boolean; onClose: () => void; onConfirm: (r: string) => void; pending: boolean; error: unknown; name: string | null }) {
  const [sure, setSure] = useState(false);
  return (
    <ReasonModal
      open={props.open}
      onClose={() => {
        setSure(false);
        props.onClose();
      }}
      title="Anonymise customer"
      confirmLabel="Anonymise permanently"
      onConfirm={props.onConfirm}
      pending={props.pending}
      error={props.error}
      confirmDisabled={!sure}
    >
      <Notice>
        This permanently removes the name, phone and notes of <strong>{props.name || "this customer"}</strong>, unlinks their vehicles, withdraws WhatsApp consent (queued messages are cancelled) and erases message contents. Visit and bill totals are kept. This cannot be undone.
      </Notice>
      <Checkbox label="I understand this cannot be undone" checked={sure} onChange={setSure} />
    </ReasonModal>
  );
}

function EditCustomerModal({ customer, onClose }: { customer: CustomerDetail; onClose: () => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState({ name: customer.name ?? "", phone: customer.phone ?? "", notes: customer.notes ?? "" });
  const save = useMutation({
    mutationFn: () => {
      const body: Record<string, string | null> = { name: f.name.trim() || null, notes: f.notes.trim() || null };
      if (f.phone.trim() !== (customer.phone ?? "")) body.phone = f.phone.trim();
      return api.patch<Customer>(`/customers/${customer.id}`, body);
    },
    onSuccess: () => {
      invalidateCustomerData(qc);
      onClose();
    },
  });
  return (
    <Modal open onClose={onClose} title="Edit customer">
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Name">
            <Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} maxLength={120} autoFocus />
          </Field>
          <Field label="Phone">
            <Input {...phoneProps} value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} required />
          </Field>
        </div>
        <Field label="Notes">
          <Textarea value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} maxLength={2000} />
        </Field>
        <ErrorBox error={save.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={save.isPending} disabled={!f.phone.trim()}>
            Save
          </Button>
        </div>
      </form>
    </Modal>
  );
}

/** Grant (reason optional) or withdraw (reason required, confirmed) WhatsApp consent. */
function ConsentModal({ customer, onClose }: { customer: CustomerDetail; onClose: () => void }) {
  const qc = useQueryClient();
  const granting = !customer.whatsapp_consent;
  const [method, setMethod] = useState(COUNTER_METHODS[0]);
  const save = useMutation({
    mutationFn: (reason: string) => api.post<Customer>(`/customers/${customer.id}/consent`, { granted: granting, method, reason: reason || null }),
    onSuccess: () => {
      invalidateCustomerData(qc);
      qc.invalidateQueries({ queryKey: ["notifications"] });
      onClose();
    },
  });
  return (
    <ReasonModal
      open
      onClose={onClose}
      title={granting ? "Record WhatsApp consent" : "Withdraw WhatsApp consent"}
      confirmLabel={granting ? "Record consent" : "Withdraw consent"}
      variant={granting ? "primary" : "danger"}
      reasonRequired={!granting}
      onConfirm={(r) => save.mutate(r)}
      pending={save.isPending}
      error={save.error}
    >
      {granting && <ConsentNotice />}
      <Notice tone={granting ? "blue" : "amber"}>
        {granting
          ? "Confirm the customer has agreed to receive WhatsApp updates about their vehicle and receipts."
          : "The customer will stop receiving WhatsApp messages. Any queued messages are cancelled."}
      </Notice>
      <Field label="How was this recorded?">
        <Select value={method} onChange={(e) => setMethod(e.target.value)}>
          {COUNTER_METHODS.map((m) => (
            <option key={m} value={m}>
              {label(m)}
            </option>
          ))}
        </Select>
      </Field>
    </ReasonModal>
  );
}
