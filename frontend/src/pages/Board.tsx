/** Live tracking board: every vehicle on site, by stage, updating in real time. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Plus, Search } from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../api/client";
import type { Visit, VisitStatus } from "../api/types";
import { CategoryBadge, Flags, LocationBadge, Media, Plate, PlateInput, VehicleTypeSelect } from "../components/domain";
import { Badge, Button, ErrorBox, Field, Input, Modal, Notice, PageHeader, Spinner, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { duration, minutesSince, rupees, time } from "../lib/format";
import { useNow } from "../lib/realtime";

interface BoardData {
  items: Visit[];
}

interface Occupancy {
  bays: { bay: "BAY_1" | "BAY_2"; capacity: number; occupants: number[]; free: number; over_capacity: boolean }[];
  waiting: number[];
  waiting_to_transfer: number[];
  wash_completed: number[];
  ready_for_pickup: number[];
  conflicts: number[];
  unknown_location: number[];
  category_unconfirmed: number[];
  needs_review: number[];
  visits: Record<string, Visit>;
  logical: boolean;
}

const COLUMNS: { status: VisitStatus; title: string; tone: string }[] = [
  { status: "ARRIVED", title: "Waiting", tone: "border-t-amber-500" },
  { status: "WASH_STARTED", title: "Washing", tone: "border-t-blue-500" },
  { status: "WASH_COMPLETED", title: "Wash complete", tone: "border-t-cyan-500" },
  { status: "READY_FOR_PICKUP", title: "Ready for pickup", tone: "border-t-emerald-500" },
];

/** The single most likely next step for a card (big touch button). */
function nextAction(v: Visit): { label: string; status?: VisitStatus; location?: string } | null {
  switch (v.status) {
    case "ARRIVED":
      return { label: "Start wash", status: "WASH_STARTED" };
    case "WASH_STARTED":
      return v.location === "BAY_1" ? { label: "Move to Bay 2", location: "BAY_2" } : { label: "Wash done", status: "WASH_COMPLETED" };
    case "WASH_COMPLETED":
      return { label: "Mark ready", status: "READY_FOR_PICKUP" };
    case "READY_FOR_PICKUP":
      return { label: "Delivered", status: "DELIVERED" };
    default:
      return null;
  }
}

export default function Board() {
  const { user } = useAuth();
  const now = useNow(30000);
  const [q, setQ] = useState("");
  const [checkIn, setCheckIn] = useState(false);
  const board = useQuery({ queryKey: ["board"], queryFn: () => api.get<BoardData>("/visits/board"), refetchInterval: 60000 });

  const filtered = useMemo(() => {
    const term = q.trim().toUpperCase().replace(/\s/g, "");
    const items = board.data?.items ?? [];
    if (!term) return items;
    return items.filter((v) => (v.plate_canonical ?? "").includes(term) || v.visit_no.includes(term) || (v.customer?.name ?? "").toUpperCase().includes(term));
  }, [board.data, q]);

  return (
    <div>
      <PageHeader
        title="Live tracking"
        sub={board.data ? `${board.data.items.length} vehicle(s) on site` : undefined}
        actions={
          <>
            <div className="relative">
              <Search className="muted absolute top-3 left-3 h-4 w-4" />
              <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find plate / customer" className="w-56 pl-9" aria-label="Filter board" />
            </div>
            <Button variant="primary" size="lg" onClick={() => setCheckIn(true)}>
              <Plus className="h-5 w-5" /> Manual check-in
            </Button>
          </>
        }
      />
      <ErrorBox error={board.error} className="mb-4" />
      <BayStrip />
      {board.isLoading ? (
        <Spinner />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {COLUMNS.map((col) => {
            const items = filtered.filter((v) => v.status === col.status);
            return (
              <section key={col.status} className={`panel border-t-4 ${col.tone} flex min-h-40 flex-col`} aria-label={col.title}>
                <header className="flex items-center justify-between px-3 py-2">
                  <h2 className="font-semibold">{col.title}</h2>
                  <Badge>{items.length}</Badge>
                </header>
                <div className="flex flex-1 flex-col gap-2 p-2 pt-0">
                  {items.length === 0 && <p className="muted p-3 text-center text-sm">No vehicles</p>}
                  {items.map((v) => (
                    <VisitCard key={v.id} v={v} now={now} canDeliver={user?.role !== "BAY"} />
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      )}
      <CheckInModal open={checkIn} onClose={() => setCheckIn(false)} />
    </div>
  );
}

function VisitCard({ v, now, canDeliver }: { v: Visit; now: number; canDeliver: boolean }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [error, setError] = useState<unknown>(null);
  const action = nextAction(v);
  const mins = minutesSince(v.status_changed_at, now);
  const overstay = v.flags.includes("OVERSTAY");

  const run = useMutation({
    mutationFn: async () => {
      if (!action) return;
      if (action.location) return api.post(`/visits/${v.id}/location`, { location: action.location });
      return api.post(`/visits/${v.id}/status`, { status: action.status, expected_version: v.version });
    },
    onSuccess: () => {
      setError(null);
      qc.invalidateQueries({ queryKey: ["board"] });
      qc.invalidateQueries({ queryKey: ["bays"] });
    },
    onError: (e) => {
      setError(e);
      qc.invalidateQueries({ queryKey: ["board"] });
      qc.invalidateQueries({ queryKey: ["bays"] });
    },
  });

  const showAction = action && (action.status !== "DELIVERED" || canDeliver);
  return (
    <article className={`rounded-lg border bg-[var(--panel)] p-3 shadow-sm ${v.needs_review ? "border-red-400" : "border-[var(--border)]"}`}>
      <Link to={`/visits/${v.id}`} className="block">
        <div className="flex items-start gap-3">
          {v.plate_crop_url ? <Media url={v.plate_crop_url} alt="plate" className="h-10 w-24 bg-black/5" /> : null}
          <div className="min-w-0 flex-1">
            <div className="text-lg leading-tight">
              <Plate visit={v} />
            </div>
            <div className="muted mt-0.5 truncate text-xs">
              {v.visit_no} · in {time(v.arrived_at)}
            </div>
          </div>
          <span className={`text-sm font-semibold whitespace-nowrap ${overstay ? "text-red-600" : "muted"}`} title="Time in this stage">
            {duration(mins)}
          </span>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-1 text-xs">
          {v.status === "WASH_STARTED" && <LocationBadge location={v.location} />}
          {v.status === "WASH_STARTED" && v.location === "BAY_1" && v.bay1_completed_at && <Badge tone="cyan">Waiting to transfer</Badge>}
          <CategoryBadge visit={v} />
          {v.customer ? <span className="truncate">{v.customer.name || "Customer"}</span> : null}
          {v.bill && <Badge tone={v.bill.status === "PAID" ? "green" : "amber"}>{v.bill.status === "PAID" ? "Paid" : `Bill ${rupees(v.bill.total_paise)}`}</Badge>}
          <Flags flags={v.flags} hide={["MERGED"]} />
        </div>
      </Link>
      {showAction && (
        <Button className="mt-3 w-full" size="lg" variant={action!.status === "DELIVERED" ? "success" : "primary"} loading={run.isPending} onClick={() => run.mutate()}>
          {action!.label} <ArrowRight className="h-4 w-4" />
        </Button>
      )}
      {error ? (
        <div className="mt-2">
          <ErrorBox error={error} />
          {v.status === "READY_FOR_PICKUP" && (
            <Button size="sm" className="mt-2" onClick={() => nav(`/visits/${v.id}#bill`)}>
              Open visit to bill
            </Button>
          )}
        </div>
      ) : null}
    </article>
  );
}

/** Bay occupancy (logical: derived from visit state, not camera-verified presence) and exception counters. */
function BayStrip() {
  const occ = useQuery({ queryKey: ["bays"], queryFn: () => api.get<Occupancy>("/bays/occupancy"), refetchInterval: 30000 });
  if (!occ.data) return null;
  const d = occ.data;
  const plate = (id: number) => d.visits[String(id)]?.plate_display ?? d.visits[String(id)]?.visit_no ?? `#${id}`;
  const billingPending = Object.values(d.visits).filter((v) => (v.status === "WASH_COMPLETED" || v.status === "READY_FOR_PICKUP") && (!v.bill || v.bill.status !== "PAID")).length;
  const counters: [string, number, string][] = [
    ["Waiting", d.waiting.length, "amber"],
    ["Waiting to transfer", d.waiting_to_transfer.length, "cyan"],
    ["Wash complete", d.wash_completed.length, "blue"],
    ["Ready", d.ready_for_pickup.length, "green"],
    ["Bay conflicts", d.conflicts.length, "red"],
    ["Location unknown", d.unknown_location.length, "red"],
    ["Category unconfirmed", d.category_unconfirmed.length, "amber"],
    ["Needs review", d.needs_review.length, "red"],
    ["Billing pending", billingPending, "violet"],
  ];
  return (
    <section className="mb-4 flex flex-col gap-3" aria-label="Bay occupancy">
      <div className="grid gap-3 md:grid-cols-2">
        {d.bays.map((b) => (
          <div key={b.bay} className={`panel p-3 ${b.over_capacity ? "border-red-500" : ""}`}>
            <div className="flex items-center justify-between">
              <h2 className="font-semibold">{b.bay === "BAY_1" ? "Bay 1" : "Bay 2"}</h2>
              <Badge tone={b.over_capacity ? "red" : b.free ? "green" : "amber"}>
                {b.occupants.length}/{b.capacity} {b.over_capacity ? "over capacity" : b.free ? "free" : "full"}
              </Badge>
            </div>
            <div className="mt-2 flex flex-wrap gap-2 text-sm">
              {b.occupants.length === 0 && <span className="muted">Empty</span>}
              {b.occupants.map((id) => (
                <Link key={id} to={`/visits/${id}`} className="rounded-md border border-[var(--border)] px-2 py-1 font-mono hover:underline">
                  {plate(id)}
                  {d.waiting_to_transfer.includes(id) && <span className="ml-1 text-xs text-cyan-700">(done, waiting)</span>}
                  {d.conflicts.includes(id) && <span className="ml-1 text-xs text-red-600">(conflict)</span>}
                </Link>
              ))}
            </div>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap gap-2 text-xs">
        {counters.map(([name, n, tone]) => (
          <Badge key={name} tone={(n ? tone : "gray") as "gray"}>
            {name}: {n}
          </Badge>
        ))}
        <span className="muted">Occupancy is derived from visit events, not live presence sensing.</span>
      </div>
    </section>
  );
}

export function CheckInModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [plate, setPlate] = useState("");
  const [type, setType] = useState("CAR");
  const [notes, setNotes] = useState("");
  const create = useMutation({
    mutationFn: () => api.post<Visit>("/visits", { plate: plate.trim() || null, vehicle_type: type, notes: notes.trim() || null }),
    onSuccess: (v) => {
      qc.invalidateQueries({ queryKey: ["board"] });
      setPlate("");
      setNotes("");
      onClose();
      if (v.needs_review || !v.customer_id) nav(`/visits/${v.id}`);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };
  return (
    <Modal open={open} onClose={onClose} title="Manual check-in">
      <form onSubmit={submit} className="flex flex-col gap-4">
        <Notice tone="blue">Use when the entrance camera missed the vehicle or AI recognition is switched off. Leave the plate empty if it cannot be read — the visit will be marked for review instead of guessing.</Notice>
        <Field label="Number plate (optional)">
          <PlateInput value={plate} onChange={setPlate} autoFocus />
        </Field>
        <Field label="Vehicle type">
          <VehicleTypeSelect value={type} onChange={setType} />
        </Field>
        <Field label="Notes">
          <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={2000} placeholder="e.g. interior cleaning requested" />
        </Field>
        <ErrorBox error={create.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" size="lg" loading={create.isPending}>
            Check in
          </Button>
        </div>
      </form>
    </Modal>
  );
}
