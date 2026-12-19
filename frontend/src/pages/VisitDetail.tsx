/** One visit: evidence, status control (with audited overrides), corrections, billing, messages, timeline. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Pencil, Receipt, Send, UserPlus } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useLocation, useParams } from "react-router";
import { ApiError, api } from "../api/client";
import type { Bill, BillLine, Notification, Page, RecognitionEvent, VisitDetail as VD, VisitStatus } from "../api/types";
import { CategoryBadge, CharConfidences, Confidence, ConsentNotice, EventStatusBadge, Flags, LocationBadge, Media, Plate, PlateInput, StatusBadge, VehicleTypeSelect } from "../components/domain";
import { Badge, Button, Card, Checkbox, Empty, ErrorBox, Field, Input, Modal, Notice, Select, Spinner, Table, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { LOCATION_LABEL, STATUS_LABEL, dateTime, label, rupees, toPaise } from "../lib/format";

interface Rules {
  transitions: Record<string, Record<string, string>>;
  override_reasons: string[];
  cancel_reasons: string[];
}

export default function VisitDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const loc = useLocation();
  const validId = /^[1-9]\d{0,9}$/.test(id ?? "");
  const visit = useQuery({ queryKey: ["visit", Number(id)], queryFn: () => api.get<VD>(`/visits/${id}`), enabled: validId });
  const events = useQuery({
    queryKey: ["events", "visit", Number(id)],
    queryFn: () => api.get<Page<RecognitionEvent>>("/recognition/events", { visit_id: id, limit: 50 }),
    enabled: validId,
  });
  const [modal, setModal] = useState<null | "status" | "plate" | "details" | "register">(null);

  useEffect(() => {
    if (loc.hash === "#bill") document.getElementById("bill")?.scrollIntoView({ behavior: "smooth" });
  }, [loc.hash, visit.data]);

  if (!validId)
    return (
      <div className="flex flex-col gap-4">
        <Link to="/visits" className="muted inline-flex items-center gap-1 text-sm hover:underline">
          <ArrowLeft className="h-4 w-4" /> Visits
        </Link>
        <Empty>Visit not found. Check the link or search for the visit on the Visits page.</Empty>
      </div>
    );
  if (visit.isLoading) return <Spinner />;
  if (visit.error) return <ErrorBox error={visit.error} />;
  const v = visit.data!;
  const staff = can("OWNER", "COUNTER");
  const closed = v.status === "DELIVERED" || v.status === "CANCELLED";

  return (
    <div className="flex flex-col gap-4">
      <div>
        <Link to="/board" className="muted inline-flex items-center gap-1 text-sm hover:underline">
          <ArrowLeft className="h-4 w-4" /> Live tracking
        </Link>
      </div>
      <div className="panel flex flex-wrap items-start gap-4 p-4">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-2xl">
              <Plate visit={v} />
            </span>
            <StatusBadge status={v.status} />
            {!closed && <LocationBadge location={v.location} />}
            <CategoryBadge visit={v} />
            {!closed && v.location === "BAY_1" && v.bay1_completed_at && <Badge tone="cyan">Bay 1 done · waiting to transfer</Badge>}
          </div>
          <div className="muted mt-1 text-sm">
            {v.visit_no} · arrived {dateTime(v.arrived_at)} · via {label(v.created_via)}
            {v.entry_source_code ? ` (${v.entry_source_code})` : ""}
          </div>
          <div className="mt-2">
            <Flags flags={v.flags} />
          </div>
          {v.cancel_reason && <p className="mt-2 text-sm text-red-600">Cancelled: {v.cancel_reason}</p>}
          {v.merged_into_visit_id && (
            <p className="mt-2 text-sm">
              Merged into <Link className="underline" to={`/visits/${v.merged_into_visit_id}`}>visit #{v.merged_into_visit_id}</Link>
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="lg" variant="primary" onClick={() => setModal("status")}>
            Change status
          </Button>
          <Button size="lg" onClick={() => setModal("plate")}>
            <Pencil className="h-4 w-4" /> Correct plate
          </Button>
          <Button size="lg" onClick={() => setModal("details")}>
            Edit details
          </Button>
          {v.status === "WASH_STARTED" && v.location === "BAY_1" && !v.bay1_completed_at && <BayDoneButton visitId={v.id} />}
        </div>
      </div>

      {v.needs_review && (
        <Notice>
          This visit needs review (uncertain or missing plate). WhatsApp messages are held until it is resolved. <Link to="/review" className="underline">Open review queue</Link>
        </Notice>
      )}

      {!closed && <CategoryCard visit={v} />}

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Camera evidence" className="lg:col-span-2">
          <div className="flex flex-wrap gap-3">
            <Media url={v.snapshot_url} alt="vehicle snapshot" className="max-h-64 w-full max-w-md bg-black/5" />
            <Media url={v.plate_crop_url} alt="plate crop" className="h-24 w-56 bg-black/5" />
          </div>
        </Card>
        <Card title="Customer & vehicle">
          {v.customer ? (
            <div className="flex flex-col gap-1 text-sm">
              {staff ? (
                <Link to={`/customers/${v.customer.id}`} className="font-medium underline">
                  {v.customer.name || "Unnamed customer"}
                </Link>
              ) : (
                <span className="font-medium">{v.customer.name || "Customer"}</span>
              )}
              <span>{v.customer.phone}</span>
              <span>{v.customer.whatsapp_consent ? <Badge tone="green">WhatsApp consent</Badge> : <Badge>No WhatsApp consent</Badge>}</span>
              {v.vehicle && (
                <Link to={`/vehicles/${v.vehicle.id}`} className="muted mt-2 underline">
                  {[v.vehicle.make, v.vehicle.model, v.vehicle.colour].filter(Boolean).join(" · ") || "Vehicle record"}
                </Link>
              )}
            </div>
          ) : (
            <div className="flex flex-col gap-3 text-sm">
              <p className="muted">{v.plate_canonical ? "This vehicle is not registered to a customer." : "No plate recorded yet — correct the plate first."}</p>
              {staff && v.plate_canonical && (
                <Button onClick={() => setModal("register")}>
                  <UserPlus className="h-4 w-4" /> Register customer
                </Button>
              )}
            </div>
          )}
          {v.notes && <p className="mt-3 rounded-lg bg-[var(--panel-2)] p-2 text-sm">{v.notes}</p>}
        </Card>
      </div>

      {staff && <BillSection visitId={v.id} status={v.status} />}
      {staff && <MessagesSection visitId={v.id} />}

      <Card title="Recognition events" padded={false}>
        {events.data?.items.length ? (
          <Table head={["Captured", "Point", "Read", "Confidence", "Support", "Result", "Image"]}>
            {events.data.items.map((e) => (
              <tr key={e.id}>
                <td className="whitespace-nowrap">{dateTime(e.captured_at)}</td>
                <td>{label(e.source_role)}</td>
                <td>{e.plate_raw ? <CharConfidences text={e.plate_raw} probs={e.char_confidences} /> : <span className="muted">no plate</span>}</td>
                <td>
                  <Confidence value={e.ocr_confidence} />
                </td>
                <td>{e.support ?? "—"}</td>
                <td className="max-w-xs">
                  <EventStatusBadge status={e.processing_status} />
                  <div className="muted text-xs">{e.outcome}</div>
                </td>
                <td>
                  <Media url={e.plate_crop_url || e.snapshot_url} alt="event" className="h-10 w-24" />
                </td>
              </tr>
            ))}
          </Table>
        ) : (
          <Empty>No camera events (manual visit).</Empty>
        )}
      </Card>

      <Card title="Timeline">
        <ol className="relative flex flex-col gap-3 border-l border-[var(--border)] pl-4">
          {[...v.timeline]
            .sort((a, b) => a.at.localeCompare(b.at))
            .map((t, i) => (
              <li key={i} className="text-sm">
                <span className="absolute -left-1.5 mt-1.5 h-3 w-3 rounded-full bg-brand" />
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">
                    {t.kind === "status" ? STATUS_LABEL[t.to] ?? t.to : t.kind === "location" ? `Moved to ${LOCATION_LABEL[t.to] ?? t.to}` : t.to}
                  </span>
                  {t.is_override && <Badge tone="red">override</Badge>}
                  {t.is_backfill && <Badge tone="violet">backfilled</Badge>}
                  <span className="muted text-xs">
                    {dateTime(t.at)} · {label(t.source)} {t.origin ? `(${label(t.origin)})` : ""} {t.user ? `· ${t.user}` : ""}
                  </span>
                </div>
                {t.reason && <div className="muted text-xs">Reason: {t.reason}</div>}
              </li>
            ))}
        </ol>
      </Card>

      <StatusModal open={modal === "status"} onClose={() => setModal(null)} visit={v} />
      <PlateModal open={modal === "plate"} onClose={() => setModal(null)} visit={v} />
      <DetailsModal open={modal === "details"} onClose={() => setModal(null)} visit={v} />
      <RegisterModal open={modal === "register"} onClose={() => setModal(null)} visit={v} />
    </div>
  );
}

function useInvalidateVisit(id: number) {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["visit", id] });
    qc.invalidateQueries({ queryKey: ["board"] });
    qc.invalidateQueries({ queryKey: ["visits"] });
    qc.invalidateQueries({ queryKey: ["bays"] });
    // Registration, plate or category changes can confirm the category and change the price.
    qc.invalidateQueries({ queryKey: ["bills", "draft", id] });
  };
}

function StatusModal({ open, onClose, visit }: { open: boolean; onClose: () => void; visit: VD }) {
  const { user } = useAuth();
  const rules = useQuery({ queryKey: ["visit-rules"], queryFn: () => api.get<Rules>("/visits/rules"), staleTime: Infinity });
  const refresh = useInvalidateVisit(visit.id);
  const [target, setTarget] = useState("");
  const [reason, setReason] = useState("");
  const [location, setLocation] = useState(visit.location);
  const options = Object.entries(rules.data?.transitions[visit.status] ?? {}).filter(([to, kind]) => kind !== "INVALID" && !(user?.role === "BAY" && (to === "DELIVERED" || to === "CANCELLED")));
  const kind = rules.data?.transitions[visit.status]?.[target];
  const needsReason = kind === "OVERRIDE" || target === "CANCELLED";
  const reasons = target === "CANCELLED" ? rules.data?.cancel_reasons : rules.data?.override_reasons;

  const status = useMutation({
    mutationFn: () => api.post(`/visits/${visit.id}/status`, { status: target as VisitStatus, reason: reason || null, override: kind === "OVERRIDE", expected_version: visit.version }),
    onSuccess: () => {
      refresh();
      onClose();
    },
    onError: refresh,
  });
  const [forceReason, setForceReason] = useState("");
  const move = useMutation({
    mutationFn: (force: boolean) =>
      api.post(`/visits/${visit.id}/location`, { location, force, reason: force ? forceReason : null, expected_version: visit.version }),
    onSuccess: () => {
      refresh();
      onClose();
    },
  });

  return (
    <Modal open={open} onClose={onClose} title={`Change status – ${visit.plate_display ?? visit.visit_no}`}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          status.mutate();
        }}
      >
        <Field label="New status" hint={kind === "FORWARD_SKIP" ? "A stage will be marked as skipped." : kind === "OVERRIDE" ? "Override: a reason is required and the change is audited." : undefined}>
          <Select value={target} onChange={(e) => setTarget(e.target.value)} required>
            <option value="">Choose…</option>
            {options.map(([to, k]) => (
              <option key={to} value={to}>
                {STATUS_LABEL[to] ?? to}
                {k === "OVERRIDE" ? " (override)" : k === "FORWARD_SKIP" ? " (skips a step)" : ""}
              </option>
            ))}
          </Select>
        </Field>
        {needsReason && (
          <Field label="Reason">
            <Select value={reasons?.includes(reason) ? reason : reason ? "__other" : ""} onChange={(e) => setReason(e.target.value === "__other" ? " " : e.target.value)} required>
              <option value="">Choose…</option>
              {reasons?.map((r) => (
                <option key={r}>{r}</option>
              ))}
              <option value="__other">Other…</option>
            </Select>
            {reason && !reasons?.includes(reason) && <Input className="mt-2" value={reason.trimStart()} onChange={(e) => setReason(e.target.value)} placeholder="Describe the reason" required minLength={3} />}
          </Field>
        )}
        <ErrorBox error={status.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Close
          </Button>
          <Button type="submit" variant="primary" disabled={!target} loading={status.isPending}>
            Apply
          </Button>
        </div>
      </form>
      {visit.status !== "DELIVERED" && visit.status !== "CANCELLED" && (
        <div className="mt-6 border-t border-[var(--border)] pt-4">
          <Field label="Correct location only (status unchanged)">
            <div className="flex gap-2">
              <Select value={location} onChange={(e) => setLocation(e.target.value as VD["location"])} className="flex-1">
                {Object.entries(LOCATION_LABEL).map(([k, l]) => (
                  <option key={k} value={k}>
                    {l}
                  </option>
                ))}
              </Select>
              <Button onClick={() => move.mutate(false)} loading={move.isPending} disabled={location === visit.location}>
                Move
              </Button>
            </div>
          </Field>
          <ErrorBox error={move.error} className="mt-2" />
          {move.error instanceof ApiError && move.error.code === "bay_occupied" && (
            <div className="mt-3 flex flex-col gap-2 rounded-lg border border-amber-300 p-3 text-sm">
              <p>
                The bay is full. If both vehicles really are there, record it anyway: the other vehicle is <b>not</b> moved out, both are flagged as a bay conflict and a review item is
                created.
              </p>
              <Input value={forceReason} onChange={(e) => setForceReason(e.target.value)} placeholder="Reason (required), e.g. long bay holds two bikes" minLength={3} />
              <Button variant="danger" disabled={forceReason.trim().length < 3} loading={move.isPending} onClick={() => move.mutate(true)}>
                Record move anyway
              </Button>
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}

function PlateModal({ open, onClose, visit }: { open: boolean; onClose: () => void; visit: VD }) {
  const refresh = useInvalidateVisit(visit.id);
  const [plate, setPlate] = useState(visit.plate_display ?? "");
  const [reason, setReason] = useState("");
  const m = useMutation({
    mutationFn: () => api.post(`/visits/${visit.id}/plate`, { plate, reason: reason || null }),
    onSuccess: () => {
      refresh();
      onClose();
    },
  });
  return (
    <Modal open={open} onClose={onClose} title="Correct number plate">
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          m.mutate();
        }}
      >
        <Media url={visit.plate_crop_url} alt="plate crop" className="h-24 w-full bg-black/5" />
        <Field label="Correct plate">
          <PlateInput value={plate} onChange={setPlate} autoFocus required />
        </Field>
        <Field label="Reason (optional)">
          <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. camera misread 8 as B" />
        </Field>
        <ErrorBox error={m.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={m.isPending}>
            Save correction
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function DetailsModal({ open, onClose, visit }: { open: boolean; onClose: () => void; visit: VD }) {
  const refresh = useInvalidateVisit(visit.id);
  const [type, setType] = useState(visit.vehicle_type ?? "");
  const [notes, setNotes] = useState(visit.notes ?? "");
  const m = useMutation({
    mutationFn: () => api.patch(`/visits/${visit.id}`, { vehicle_type: type || null, notes }),
    onSuccess: () => {
      refresh();
      onClose();
    },
  });
  return (
    <Modal open={open} onClose={onClose} title="Edit visit details">
      <div className="flex flex-col gap-4">
        <Field label="Vehicle type">
          <VehicleTypeSelect value={type} onChange={setType} allowEmpty />
        </Field>
        <Field label="Notes">
          <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={2000} />
        </Field>
        <ErrorBox error={m.error} />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={m.isPending} onClick={() => m.mutate()}>
            Save
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function RegisterModal({ open, onClose, visit }: { open: boolean; onClose: () => void; visit: VD }) {
  const refresh = useInvalidateVisit(visit.id);
  const [f, setF] = useState({ phone: "", name: "", whatsapp_consent: false, make: "", model: "", colour: "", vehicle_type: visit.vehicle_type || "CAR" });
  const m = useMutation({
    mutationFn: () =>
      api.post("/registrations", { ...f, plate: visit.plate_display ?? visit.plate_canonical, make: f.make || null, model: f.model || null, colour: f.colour || null }),
    onSuccess: () => {
      refresh();
      onClose();
    },
  });
  return (
    <Modal open={open} onClose={onClose} title={`Register ${visit.plate_display}`}>
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          m.mutate();
        }}
      >
        <Field label="Mobile number" hint="Existing customers are matched by phone.">
          <Input value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} inputMode="tel" required autoFocus placeholder="98470 12345" />
        </Field>
        <Field label="Name">
          <Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        </Field>
        <Field label="Vehicle type" hint="Pre-filled from the camera; it sets the price.">
          <VehicleTypeSelect value={f.vehicle_type} onChange={(vehicle_type) => setF({ ...f, vehicle_type })} />
        </Field>
        <div className="grid grid-cols-3 gap-2">
          <Field label="Make">
            <Input value={f.make} onChange={(e) => setF({ ...f, make: e.target.value })} />
          </Field>
          <Field label="Model">
            <Input value={f.model} onChange={(e) => setF({ ...f, model: e.target.value })} />
          </Field>
          <Field label="Colour">
            <Input value={f.colour} onChange={(e) => setF({ ...f, colour: e.target.value })} />
          </Field>
        </div>
        <ConsentNotice />
        <Checkbox label="Customer agrees to WhatsApp updates (read the notice above to them)" checked={f.whatsapp_consent} onChange={(c) => setF({ ...f, whatsapp_consent: c })} />
        <ErrorBox error={m.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={m.isPending}>
            Register
          </Button>
        </div>
      </form>
    </Modal>
  );
}

interface Draft {
  lines: BillLine[];
  existing: Bill | null;
  price_pending: boolean;
  pending_reason: string | null;
  vehicle_type: string | null;
  vehicle_type_status: string;
  prices: Record<string, number>;
}

function BillSection({ visitId, status }: { visitId: number; status: string }) {
  const qc = useQueryClient();
  const draft = useQuery({ queryKey: ["bills", "draft", visitId], queryFn: () => api.get<Draft>(`/visits/${visitId}/bill-draft`) });
  const [lines, setLines] = useState<BillLine[] | null>(null);
  const [notes, setNotes] = useState("");
  const [confirmType, setConfirmType] = useState("");
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["bills"] });
    qc.invalidateQueries({ queryKey: ["visit", visitId] });
    qc.invalidateQueries({ queryKey: ["board"] });
  };
  const create = useMutation({
    mutationFn: () => api.post<Bill>("/bills", { visit_id: visitId, lines, notes: notes || null, confirm_vehicle_type: draft.data?.price_pending ? confirmType || null : null }),
    onSuccess: refresh,
  });
  const pickType = (t: string) => {
    // The price comes from the price list for the confirmed category - never from the AI suggestion or "OTHER".
    setConfirmType(t);
    const price = draft.data?.prices[t];
    if (!t || price === undefined) return;
    setLines((lines ?? []).filter((l) => l.kind !== "BASE").length === (lines ?? []).length
      ? [{ kind: "BASE", description: `${t.charAt(0) + t.slice(1).toLowerCase()} wash`, quantity: 1, unit_paise: price, from_price_list: true }, ...(lines ?? [])]
      : (lines ?? []).map((l) => (l.kind === "BASE" ? { ...l, description: `${t.charAt(0) + t.slice(1).toLowerCase()} wash`, unit_paise: price, from_price_list: true } : l)));
  };
  const pending = !!draft.data?.price_pending;
  const pay = useMutation({ mutationFn: (mode: string) => api.post(`/bills/${draft.data!.existing!.id}/pay`, { payment_mode: mode }), onSuccess: refresh });
  const draftKey = draft.data ? `${draft.data.vehicle_type}:${draft.data.vehicle_type_status}` : "";
  const [linesKey, setLinesKey] = useState("");
  useEffect(() => {
    // Re-seed the draft when the category changes (confirmed elsewhere on the page) so the price follows it.
    if (draft.data && (!lines || draftKey !== linesKey)) {
      setLines(draft.data.lines);
      setLinesKey(draftKey);
    }
  }, [draft.data, lines, draftKey, linesKey]);

  if (draft.isLoading) return <Spinner />;
  const b = draft.data?.existing;
  return (
    <div id="bill">
      <Card title={<span className="flex items-center gap-2"><Receipt className="h-4 w-4" /> Bill</span>} actions={b && <Link to={`/billing/${b.id}`} className="text-sm underline">Open bill / receipt</Link>}>
        <ErrorBox error={draft.error} />
        {b ? (
          <div className="flex flex-wrap items-center gap-4">
            <div>
              <div className="font-mono font-semibold">{b.bill_no}</div>
              <div className="text-2xl font-semibold">{rupees(b.total_paise)}</div>
            </div>
            <Badge tone={b.status === "PAID" ? "green" : "amber"}>{b.status === "PAID" ? `Paid (${b.payment_mode})` : "Unpaid"}</Badge>
            {b.status === "UNPAID" && (
              <div className="flex flex-wrap gap-2">
                {["CASH", "UPI", "CARD"].map((m) => (
                  <Button key={m} size="lg" variant="success" loading={pay.isPending && pay.variables === m} onClick={() => pay.mutate(m)}>
                    Paid by {m}
                  </Button>
                ))}
              </div>
            )}
            <ErrorBox error={pay.error} />
          </div>
        ) : status === "CANCELLED" ? (
          <Empty>Cancelled visits are not billed.</Empty>
        ) : (
          <div className="flex flex-col gap-3">
            {pending && (
              <Notice>
                <div className="flex flex-col gap-2">
                  <span>
                    <b>Price pending.</b> {draft.data?.pending_reason}
                  </span>
                  <Field label="Confirm vehicle category to price this bill">
                    <VehicleTypeSelect value={confirmType} onChange={pickType} allowEmpty />
                  </Field>
                </div>
              </Notice>
            )}
            {(lines ?? []).map((l, i) => (
              <div key={i} className="grid grid-cols-[1fr_5rem_7rem_auto] items-end gap-2">
                <Field label={i === 0 ? "Description" : " "}>
                  <Input value={l.description} onChange={(e) => setLines(lines!.map((x, j) => (j === i ? { ...x, description: e.target.value } : x)))} />
                </Field>
                <Field label={i === 0 ? "Qty" : " "}>
                  <Input type="number" min={1} value={l.quantity} onChange={(e) => setLines(lines!.map((x, j) => (j === i ? { ...x, quantity: Number(e.target.value) } : x)))} />
                </Field>
                <Field label={l.kind === "ADJUSTMENT" ? "Discount ₹" : i === 0 ? "Price ₹" : " "}>
                  <Input
                    type="number"
                    min={0}
                    step="0.01"
                    value={Math.abs(l.unit_paise) / 100}
                    onChange={(e) => {
                      const amount = toPaise(e.target.value) * (l.kind === "ADJUSTMENT" ? -1 : 1); // discounts are stored negative
                      setLines(lines!.map((x, j) => (j === i ? { ...x, unit_paise: amount, from_price_list: false } : x)));
                    }}
                  />
                </Field>
                <Button variant="ghost" onClick={() => setLines(lines!.filter((_, j) => j !== i))} disabled={lines!.length === 1} aria-label="Remove line">
                  ✕
                </Button>
              </div>
            ))}
            <div className="flex flex-wrap gap-2">
              <Button size="sm" onClick={() => setLines([...(lines ?? []), { kind: "EXTRA", description: "", quantity: 1, unit_paise: 0 }])}>
                + Extra charge
              </Button>
              <Button size="sm" onClick={() => setLines([...(lines ?? []), { kind: "ADJUSTMENT", description: "Discount", quantity: 1, unit_paise: 0 }])}>
                + Discount
              </Button>
            </div>
            {lines?.some((l) => l.from_price_list === false) && (
              <Field label="Reason for price change (required)">
                <Input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="e.g. extra-dirty vehicle" />
              </Field>
            )}
            <div className="flex items-center justify-between">
              <span className="text-lg font-semibold">Subtotal {rupees((lines ?? []).reduce((s, l) => s + l.quantity * l.unit_paise, 0))}</span>
              <Button variant="primary" size="lg" loading={create.isPending} disabled={pending && !confirmType} onClick={() => create.mutate()}>
                {pending ? "Confirm category & create bill" : "Create bill"}
              </Button>
            </div>
            <ErrorBox error={create.error} />
          </div>
        )}
      </Card>
    </div>
  );
}

function MessagesSection({ visitId }: { visitId: number }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["notifications", "visit", visitId], queryFn: () => api.get<Page<Notification> & { provider: { is_simulated: boolean } }>("/notifications", { visit_id: visitId }) });
  const resend = useMutation({ mutationFn: (id: number) => api.post(`/notifications/${id}/resend`), onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }) });
  if (!q.data?.items.length) return null;
  return (
    <Card title="WhatsApp messages" padded={false} actions={q.data.provider.is_simulated && <Badge tone="amber">Mock provider – nothing is really sent</Badge>}>
      <Table head={["Message", "To", "Status", "When", ""]}>
        {q.data.items.map((n) => (
          <tr key={n.id}>
            <td>
              <div className="font-medium">{label(n.template_code)}</div>
              <div className="muted max-w-md truncate text-xs" title={n.rendered_body}>
                {n.rendered_body}
              </div>
            </td>
            <td className="whitespace-nowrap">{n.to_phone ?? "—"}</td>
            <td>
              <Badge tone={n.status === "FAILED" ? "red" : n.is_simulated ? "amber" : n.status === "DELIVERED" || n.status === "READ" ? "green" : "gray"}>{n.delivery_label}</Badge>
              {n.error && <div className="text-xs text-red-600">{n.error}</div>}
            </td>
            <td className="whitespace-nowrap">{dateTime(n.sent_at || n.queued_at)}</td>
            <td>
              <Button size="sm" onClick={() => resend.mutate(n.id)} loading={resend.isPending && resend.variables === n.id}>
                <Send className="h-3 w-3" /> Resend
              </Button>
            </td>
          </tr>
        ))}
      </Table>
      <ErrorBox error={resend.error} className="m-3" />
    </Card>
  );
}

function BayDoneButton({ visitId }: { visitId: number }) {
  const refresh = useInvalidateVisit(visitId);
  const m = useMutation({ mutationFn: () => api.post(`/visits/${visitId}/bay-done`, { bay: "BAY_1" }), onSuccess: refresh });
  return (
    <span className="flex flex-col">
      <Button size="lg" onClick={() => m.mutate()} loading={m.isPending} title="Bay 1 work finished; the vehicle stays in Bay 1 until Bay 2 is free">
        Bay 1 done
      </Button>
      <ErrorBox error={m.error} />
    </span>
  );
}

/** Raw AI class, suggestion and confirmed category are shown separately; confirming updates the vehicle record and unpaid bill. */
function CategoryCard({ visit }: { visit: VD }) {
  const refresh = useInvalidateVisit(visit.id);
  const qc = useQueryClient();
  const [type, setType] = useState(visit.vehicle_type ?? "");
  const [reason, setReason] = useState("");
  const confirmed = visit.vehicle_type_status === "CONFIRMED";
  const m = useMutation({
    mutationFn: () => api.post(`/visits/${visit.id}/category`, { vehicle_type: type, reason: reason || null }),
    onSuccess: () => {
      refresh();
      qc.invalidateQueries({ queryKey: ["bills"] });
    },
  });
  return (
    <Card title="Vehicle category">
      <div className="flex flex-wrap items-end gap-4 text-sm">
        <div className="flex flex-col gap-1">
          <CategoryBadge visit={visit} />
          <span className="muted text-xs">
            {confirmed
              ? `Confirmed from ${visit.vehicle_type_source === "VEHICLE_RECORD" ? "the registered vehicle" : "staff"}${visit.vehicle_type_confirmed_at ? ` · ${dateTime(visit.vehicle_type_confirmed_at)}` : ""}`
              : "Not confirmed: billing waits for confirmation; the wash can continue."}
          </span>
          {visit.ai_vehicle_class && (
            <span className="muted text-xs">
              Camera saw “{visit.ai_vehicle_class}”{visit.ai_vehicle_confidence != null ? ` (${Math.round(visit.ai_vehicle_confidence * 100)}%)` : ""} → suggested {label(visit.ai_vehicle_type)}. The detector cannot tell autos, vans or pickups from lorries.
            </span>
          )}
        </div>
        <Field label={confirmed ? "Change category" : "Confirm category"}>
          <VehicleTypeSelect value={type} onChange={setType} allowEmpty />
        </Field>
        {confirmed && (
          <Field label="Reason">
            <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why is it changing?" />
          </Field>
        )}
        <Button variant={confirmed ? "secondary" : "primary"} disabled={!type || (confirmed && type === visit.vehicle_type)} loading={m.isPending} onClick={() => m.mutate()}>
          {confirmed ? "Update" : "Confirm"}
        </Button>
      </div>
      <ErrorBox error={m.error} className="mt-2" />
    </Card>
  );
}
