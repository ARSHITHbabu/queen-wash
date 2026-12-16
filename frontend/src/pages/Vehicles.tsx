/** Vehicle register: search, detail, edit, ownership transfer. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeftRight, Pencil, Plus, Search } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api } from "../api/client";
import { VEHICLE_TYPES, type Customer, type Page, type Vehicle, type Visit } from "../api/types";
import { PlateInput, VehicleTypeSelect } from "../components/domain";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, Notice, PageHeader, Pager, Select, Spinner, Table, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { date, dateTime, label } from "../lib/format";
import { ReasonModal, VisitTable, linkCls, useDebounced } from "./Visits";

interface Ownership {
  id: number;
  vehicle_id: number;
  customer_id: number | null;
  valid_from: string;
  valid_to: string | null;
  reason: string | null;
}

interface VehicleDetail extends Vehicle {
  visit_count: number;
  ownership_history: Ownership[];
}

const PLATE_COLOURS = ["WHITE", "YELLOW", "GREEN", "BLACK"];
const LIMIT = 50;

const desc = (v: { make: string | null; model: string | null; colour: string | null }) => [v.colour, v.make, v.model].filter(Boolean).join(" ") || "—";

// ----------------------------------------------------------------------------- shared widgets

/** Search-and-pick a customer (name, phone or plate). */
export function CustomerPicker({ value, onChange, excludeId }: { value: Customer | null; onChange: (c: Customer | null) => void; excludeId?: number | null }) {
  const [text, setText] = useState("");
  const q = useDebounced(text.trim());
  const res = useQuery({
    queryKey: ["customers", "picker", q],
    queryFn: () => api.get<Page<Customer>>("/customers", { q, limit: 8 }),
    enabled: q.length >= 2 && !value,
  });
  if (value)
    return (
      <div className="flex items-center justify-between gap-2 rounded-lg border border-[var(--border)] p-2 text-sm">
        <span>
          <span className="font-medium">{value.name || "Unnamed"}</span> <span className="muted">{value.phone ?? "—"}</span>
        </span>
        <Button size="sm" variant="ghost" type="button" onClick={() => onChange(null)}>
          Change
        </Button>
      </div>
    );
  const items = (res.data?.items ?? []).filter((c) => c.id !== excludeId);
  return (
    <div className="flex flex-col gap-1">
      <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Search name, phone or plate" type="search" autoComplete="off" />
      {res.isFetching && <span className="muted text-xs">Searching…</span>}
      <ErrorBox error={res.error} />
      {q.length >= 2 && res.data && (
        <ul className="max-h-56 overflow-y-auto rounded-lg border border-[var(--border)]">
          {items.length === 0 && <li className="muted p-2 text-sm">No matching customers.</li>}
          {items.map((c) => (
            <li key={c.id}>
              <button type="button" className="flex min-h-10 w-full flex-col items-start px-3 py-2 text-left text-sm hover:bg-[var(--panel-2)]" onClick={() => onChange(c)}>
                <span className="font-medium">{c.name || "Unnamed"}</span>
                <span className="muted text-xs">
                  {c.phone ?? "—"}
                  {c.plates?.length ? ` · ${c.plates.join(", ")}` : ""}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

interface VehicleForm {
  plate: string;
  vehicle_type: string;
  make: string;
  model: string;
  colour: string;
  plate_colour: string;
  notes: string;
}

const formFrom = (v?: Vehicle): VehicleForm => ({
  plate: v?.plate_display ?? "",
  vehicle_type: v?.vehicle_type ?? "CAR",
  make: v?.make ?? "",
  model: v?.model ?? "",
  colour: v?.colour ?? "",
  plate_colour: v?.plate_colour ?? "",
  notes: v?.notes ?? "",
});

/** Register a new vehicle (optionally for a fixed customer) or edit an existing one. */
export function VehicleFormModal({ open, onClose, vehicle, customerId }: { open: boolean; onClose: () => void; vehicle?: Vehicle; customerId?: number }) {
  return open ? <VehicleFormBody onClose={onClose} vehicle={vehicle} customerId={customerId} /> : null;
}

function VehicleFormBody({ onClose, vehicle, customerId }: { onClose: () => void; vehicle?: Vehicle; customerId?: number }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [f, setF] = useState<VehicleForm>(() => formFrom(vehicle));
  const [owner, setOwner] = useState<Customer | null>(null);
  const set = (p: Partial<VehicleForm>) => setF((x) => ({ ...x, ...p }));
  const opt = (s: string) => s.trim() || null;

  const save = useMutation({
    mutationFn: () => {
      const body = { plate: f.plate.trim(), vehicle_type: f.vehicle_type, make: opt(f.make), model: opt(f.model), colour: opt(f.colour), plate_colour: opt(f.plate_colour) };
      return vehicle
        ? api.patch<Vehicle>(`/vehicles/${vehicle.id}`, { ...body, notes: opt(f.notes) })
        : api.post<Vehicle>("/vehicles", { ...body, customer_id: customerId ?? owner?.id ?? null });
    },
    onSuccess: (v) => {
      qc.invalidateQueries({ queryKey: ["vehicles"] });
      qc.invalidateQueries({ queryKey: ["vehicle"] });
      qc.invalidateQueries({ queryKey: ["customers"] });
      qc.invalidateQueries({ queryKey: ["customer"] });
      onClose();
      if (!vehicle && !customerId) nav(`/vehicles/${v.id}`);
    },
  });

  return (
    <Modal open onClose={onClose} title={vehicle ? "Edit vehicle" : "Register vehicle"}>
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Plate">
            <PlateInput value={f.plate} onChange={(plate) => set({ plate })} autoFocus required />
          </Field>
          <Field label="Vehicle type">
            <VehicleTypeSelect value={f.vehicle_type} onChange={(vehicle_type) => set({ vehicle_type })} />
          </Field>
          <Field label="Make">
            <Input value={f.make} onChange={(e) => set({ make: e.target.value })} maxLength={60} placeholder="Maruti" />
          </Field>
          <Field label="Model">
            <Input value={f.model} onChange={(e) => set({ model: e.target.value })} maxLength={60} placeholder="Swift" />
          </Field>
          <Field label="Colour">
            <Input value={f.colour} onChange={(e) => set({ colour: e.target.value })} maxLength={30} />
          </Field>
          <Field label="Plate colour">
            <Select value={f.plate_colour} onChange={(e) => set({ plate_colour: e.target.value })}>
              <option value="">—</option>
              {PLATE_COLOURS.map((c) => (
                <option key={c} value={c}>
                  {label(c)}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        {vehicle && (
          <Field label="Notes">
            <Textarea value={f.notes} onChange={(e) => set({ notes: e.target.value })} maxLength={2000} />
          </Field>
        )}
        {!vehicle && !customerId && (
          <Field label="Owner (optional)" hint="Leave empty to register the plate without a customer.">
            <CustomerPicker value={owner} onChange={setOwner} />
          </Field>
        )}
        <ErrorBox error={save.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" size="lg" loading={save.isPending} disabled={f.plate.trim().length < 2}>
            {vehicle ? "Save" : "Register"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- list

export default function Vehicles() {
  const { can } = useAuth();
  const staff = can("OWNER", "COUNTER");
  const [text, setText] = useState("");
  const q = useDebounced(text.trim());
  const [type, setType] = useState("");
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);

  const params = { q: q || undefined, vehicle_type: type || undefined, limit: LIMIT, offset };
  const list = useQuery({
    queryKey: ["vehicles", "list", params],
    queryFn: () => api.get<Page<Vehicle>>("/vehicles", params),
    placeholderData: keepPreviousData,
  });
  const items = list.data?.items ?? [];

  return (
    <div>
      <PageHeader
        title="Vehicles"
        sub={list.data ? `${list.data.total} registered vehicle${list.data.total === 1 ? "" : "s"}` : undefined}
        actions={
          staff && (
            <Button variant="primary" onClick={() => setAdding(true)}>
              <Plus className="h-4 w-4" /> Register vehicle
            </Button>
          )
        }
      />
      <Card className="mb-4">
        <div className="grid gap-3 sm:grid-cols-[1fr_12rem]">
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
                placeholder="Plate, owner name or phone"
              />
            </div>
          </Field>
          <Field label="Vehicle type">
            <Select
              value={type}
              onChange={(e) => {
                setType(e.target.value);
                setOffset(0);
              }}
            >
              <option value="">All types</option>
              {VEHICLE_TYPES.map((t) => (
                <option key={t} value={t}>
                  {label(t)}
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
            <Table head={["Plate", "Type", "Vehicle", "Owner", "Registered"]} empty={!items.length}>
              {items.map((v) => (
                <tr key={v.id}>
                  <td className="whitespace-nowrap">
                    <Link to={`/vehicles/${v.id}`} className="plate hover:underline">
                      {v.plate_display}
                    </Link>
                  </td>
                  <td>{label(v.vehicle_type)}</td>
                  <td>{desc(v)}</td>
                  <td>
                    <OwnerCell owner={v.customer} staff={staff} />
                  </td>
                  <td className="whitespace-nowrap">{date(v.created_at)}</td>
                </tr>
              ))}
            </Table>
            <Pager total={list.data?.total ?? 0} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </Card>
      <VehicleFormModal open={adding} onClose={() => setAdding(false)} />
    </div>
  );
}

function OwnerCell({ owner, staff }: { owner?: { id: number; name: string | null; phone: string | null } | null; staff: boolean }) {
  if (!owner) return <span className="muted">—</span>;
  return (
    <div className="flex flex-col">
      {staff ? (
        <Link className={linkCls} to={`/customers/${owner.id}`}>
          {owner.name || "Unnamed"}
        </Link>
      ) : (
        <span>{owner.name || "Unnamed"}</span>
      )}
      <span className="muted text-xs">{owner.phone ?? "—"}</span>
    </div>
  );
}

// ----------------------------------------------------------------------------- detail

export function VehiclePage() {
  const id = Number(useParams().id);
  const { can } = useAuth();
  const staff = can("OWNER", "COUNTER");
  const [editing, setEditing] = useState(false);
  const [transferring, setTransferring] = useState(false);
  const [visitOffset, setVisitOffset] = useState(0);

  const detail = useQuery({ queryKey: ["vehicle", id], queryFn: () => api.get<VehicleDetail>(`/vehicles/${id}`), enabled: Number.isFinite(id) });
  // Separate query so visit changes refresh live (visit.* invalidates ["visits"]).
  const visits = useQuery({
    queryKey: ["visits", "vehicle", id, visitOffset],
    queryFn: () => api.get<Page<Visit>>("/visits", { vehicle_id: id, limit: 20, offset: visitOffset }),
    enabled: Number.isFinite(id),
    placeholderData: keepPreviousData,
  });

  if (detail.isPending) return <Spinner />;
  if (detail.error) return <ErrorBox error={detail.error} />;
  const v = detail.data;

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title={<span className="plate text-2xl">{v.plate_display}</span>}
        sub={
          <>
            <Link to="/vehicles" className={linkCls}>
              Vehicles
            </Link>{" "}
            · {label(v.vehicle_type)} · registered {date(v.created_at)}
          </>
        }
        actions={
          staff && (
            <>
              <Button onClick={() => setEditing(true)}>
                <Pencil className="h-4 w-4" /> Edit
              </Button>
              <Button onClick={() => setTransferring(true)}>
                <ArrowLeftRight className="h-4 w-4" /> Transfer owner
              </Button>
            </>
          )
        }
      />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Vehicle">
          <dl className="grid grid-cols-[8rem_1fr] gap-x-3 gap-y-2 text-sm">
            <dt className="muted">Plate</dt>
            <dd className="plate">{v.plate_display}</dd>
            <dt className="muted">Plate format</dt>
            <dd>{label(v.plate_format)}</dd>
            <dt className="muted">Plate colour</dt>
            <dd>{label(v.plate_colour)}</dd>
            <dt className="muted">Type</dt>
            <dd>{label(v.vehicle_type)}</dd>
            <dt className="muted">Make / model</dt>
            <dd>{[v.make, v.model].filter(Boolean).join(" ") || "—"}</dd>
            <dt className="muted">Colour</dt>
            <dd>{v.colour || "—"}</dd>
            <dt className="muted">Visits</dt>
            <dd>{v.visit_count}</dd>
            <dt className="muted">Notes</dt>
            <dd className="whitespace-pre-wrap">{v.notes || "—"}</dd>
          </dl>
        </Card>
        <Card title="Owner">
          {v.customer ? <OwnerCell owner={v.customer} staff={staff} /> : <Empty>No owner linked to this vehicle.</Empty>}
          {staff && (
            <div className="mt-4">
              <h3 className="muted mb-2 text-xs font-medium uppercase">Ownership history</h3>
              {v.ownership_history.length ? (
                <ul className="flex flex-col gap-2 text-sm">
                  {v.ownership_history.map((o) => (
                    <li key={o.id} className="rounded-lg bg-[var(--panel-2)] p-2">
                      <div className="flex flex-wrap items-center gap-2">
                        {o.customer_id ? (
                          <Link className={linkCls} to={`/customers/${o.customer_id}`}>
                            Customer #{o.customer_id}
                          </Link>
                        ) : (
                          <span className="muted">No customer</span>
                        )}
                        {!o.valid_to && <Badge tone="green">Current</Badge>}
                      </div>
                      <div className="muted text-xs">
                        {dateTime(o.valid_from)} → {o.valid_to ? dateTime(o.valid_to) : "now"}
                      </div>
                      {o.reason && <div className="text-xs">Reason: {o.reason}</div>}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="muted text-sm">No ownership changes recorded.</p>
              )}
            </div>
          )}
        </Card>
      </div>

      <Card title={`Visits${visits.data ? ` (${visits.data.total})` : ""}`} padded={false}>
        <ErrorBox error={visits.error} className="m-3" />
        {visits.isPending ? (
          <Spinner />
        ) : (
          <>
            <VisitTable visits={visits.data?.items ?? []} />
            <Pager total={visits.data?.total ?? 0} limit={20} offset={visitOffset} onChange={setVisitOffset} />
          </>
        )}
      </Card>

      <VehicleFormModal open={editing} onClose={() => setEditing(false)} vehicle={v} />
      <TransferModal open={transferring} onClose={() => setTransferring(false)} vehicle={v} />
    </div>
  );
}

function TransferModal({ open, onClose, vehicle }: { open: boolean; onClose: () => void; vehicle: VehicleDetail }) {
  const qc = useQueryClient();
  const [target, setTarget] = useState<Customer | null>(null);
  const transfer = useMutation({
    mutationFn: (reason: string) => api.post<Vehicle>(`/vehicles/${vehicle.id}/transfer`, { customer_id: target!.id, reason }),
    onSuccess: () => {
      ["vehicle", "vehicles", "customer", "customers"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      setTarget(null);
      onClose();
    },
  });
  const close = () => {
    setTarget(null);
    transfer.reset();
    onClose();
  };
  return (
    <ReasonModal
      open={open}
      onClose={close}
      title={
        <>
          Transfer <span className="plate">{vehicle.plate_display}</span>
        </>
      }
      confirmLabel="Transfer vehicle"
      variant="primary"
      onConfirm={(reason) => transfer.mutate(reason)}
      pending={transfer.isPending}
      error={transfer.error}
      confirmDisabled={!target}
    >
      <Notice tone="blue">
        Current owner: <strong>{vehicle.customer?.name || (vehicle.customer ? "Unnamed" : "none")}</strong>. The change is recorded in the ownership history and audit log.
      </Notice>
      <Field label="New owner">
        <CustomerPicker value={target} onChange={setTarget} excludeId={vehicle.customer_id} />
      </Field>
    </ReasonModal>
  );
}
