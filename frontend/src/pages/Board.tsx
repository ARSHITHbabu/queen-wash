/** Live tracking board: every vehicle on site, by stage, updating in real time. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Plus, Search } from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../api/client";
import type { Visit, VisitStatus } from "../api/types";
import { Flags, LocationBadge, Media, Plate, PlateInput, VehicleTypeSelect } from "../components/domain";
import { Badge, Button, ErrorBox, Field, Input, Modal, Notice, PageHeader, Spinner, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { duration, label, minutesSince, rupees, time } from "../lib/format";
import { useNow } from "../lib/realtime";

interface BoardData {
  items: Visit[];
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
    },
    onError: (e) => {
      setError(e);
      qc.invalidateQueries({ queryKey: ["board"] });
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
              {v.visit_no} · {label(v.vehicle_type)} · in {time(v.arrived_at)}
            </div>
          </div>
          <span className={`text-sm font-semibold whitespace-nowrap ${overstay ? "text-red-600" : "muted"}`} title="Time in this stage">
            {duration(mins)}
          </span>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-1 text-xs">
          {v.status === "WASH_STARTED" && <LocationBadge location={v.location} />}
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
