/**
 * Manual review queue: uncertain reads, unmatched bay events, possible duplicates.
 * Suggestions are offered for one-tap confirmation; nothing is applied without a staff action.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Link2, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import type { Page, ReviewItem, Suggestion } from "../api/types";
import { CharConfidences, Confidence, Media, Plate, PlateInput, StatusBadge, VehicleTypeSelect } from "../components/domain";
import { Badge, Button, Card, Checkbox, Empty, ErrorBox, Field, Input, Modal, PageHeader, Select, Spinner, Tabs } from "../components/ui";
import { useAuth } from "../lib/auth";
import { dateTime, label } from "../lib/format";

const KIND_LABEL: Record<string, string> = {
  LOW_CONFIDENCE: "Low confidence read",
  INVALID_PLATE: "Invalid plate read",
  AMBIGUOUS_PLATE: "Ambiguous plate",
  NEAR_MATCH: "Close to a known plate",
  UNIDENTIFIED_VEHICLE: "Vehicle without readable plate",
  RETROACTIVE_VISIT: "Entry was missed",
  POSSIBLE_DUPLICATE_VISIT: "Possible duplicate visit",
  CONFLICTING_READS: "Conflicting reads",
  UNMATCHED_BAY_EVENT: "Unmatched bay detection",
  BAY_CONFLICT: "Bay conflict",
  PLATE_ONLY_READ: "Plate text without a vehicle",
};

export default function Review() {
  const [status, setStatus] = useState<"OPEN" | "RESOLVED" | "REJECTED">("OPEN");
  const [kind, setKind] = useState("");
  const q = useQuery({ queryKey: ["review", status, kind], queryFn: () => api.get<Page<ReviewItem>>("/review", { status, kind: kind || undefined, limit: 100 }) });
  return (
    <div>
      <PageHeader
        title="Review queue"
        sub="Confirm uncertain recognitions. The system never guesses a plate — staff decide."
        actions={
          <Select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Filter by kind">
            <option value="">All kinds</option>
            {Object.entries(KIND_LABEL).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </Select>
        }
      />
      <Tabs
        value={status}
        onChange={setStatus}
        tabs={[
          { id: "OPEN", label: `Open${status === "OPEN" && q.data ? ` (${q.data.total})` : ""}` },
          { id: "RESOLVED", label: "Resolved" },
          { id: "REJECTED", label: "Rejected" },
        ]}
      />
      <div className="mt-4 flex flex-col gap-4">
        <ErrorBox error={q.error} />
        {q.isLoading && <Spinner />}
        {q.data?.items.length === 0 && <Card><Empty>{status === "OPEN" ? "Nothing to review. 🎉" : "No items."}</Empty></Card>}
        {q.data?.items.map((it) => (
          <ReviewCard key={it.id} item={it} />
        ))}
      </div>
    </div>
  );
}

function ReviewCard({ item }: { item: ReviewItem }) {
  const qc = useQueryClient();
  const { can } = useAuth();
  const [plate, setPlate] = useState(item.event?.plate_display || item.event?.plate_raw || "");
  const [reject, setReject] = useState(false);
  const [assign, setAssign] = useState(false);
  const [category, setCategory] = useState("");
  const categoryOpen = !!item.visit && item.visit.vehicle_type_status !== "CONFIRMED";
  const open = item.status === "OPEN";
  const done = () => {
    ["review", "board", "visits", "visit", "live"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  };
  const act = useMutation({
    mutationFn: (a: { path: string; body: unknown }) => api.post(`/review/${item.id}/${a.path}`, a.body),
    onSuccess: done,
  });
  const ev = item.event;
  const pick = (s: Suggestion) => {
    if (s.type === "open_visit" && s.visit_id) act.mutate({ path: "assign", body: { visit_id: s.visit_id, reason: `suggestion: ${s.reason}` } });
    else if (s.type === "merge" && s.visit_id && item.visit_id) act.mutate({ path: "merge", body: { keep_visit_id: item.visit_id, remove_visit_id: s.visit_id, reason: s.reason } });
    else if (s.plate) act.mutate({ path: "confirm-plate", body: { plate: s.plate, reason: `suggestion: ${s.reason}` } });
  };

  return (
    <section className={`panel p-4 ${open ? "" : "opacity-80"}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={item.kind === "POSSIBLE_DUPLICATE_VISIT" || item.kind === "UNIDENTIFIED_VEHICLE" ? "red" : "amber"}>{KIND_LABEL[item.kind] ?? item.kind}</Badge>
            <span className="muted text-xs">{dateTime(item.created_at)}</span>
          </div>
          <p className="mt-1 font-medium">{item.summary}</p>
        </div>
        {item.visit && (
          <Link to={`/visits/${item.visit.id}`} className="flex items-center gap-2 text-sm underline">
            {item.visit.visit_no} <StatusBadge status={item.visit.status} />
          </Link>
        )}
      </div>

      <div className="mt-3 grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <div className="flex flex-col gap-2">
          <Media url={ev?.plate_crop_url} alt="plate crop" className="h-28 w-full bg-black/5" />
          <Media url={ev?.snapshot_url || item.visit?.snapshot_url} alt="vehicle snapshot" className="max-h-56 w-full bg-black/5" />
        </div>
        <div className="flex flex-col gap-3 text-sm">
          {ev && (
            <dl className="grid grid-cols-[8rem_1fr] gap-x-3 gap-y-1">
              <dt className="muted">Camera read</dt>
              <dd>{ev.plate_raw ? <CharConfidences text={ev.plate_raw} probs={ev.char_confidences} /> : <span className="muted">nothing readable</span>}</dd>
              <dt className="muted">Confidence</dt>
              <dd>
                <Confidence value={ev.ocr_confidence} /> {ev.support != null && <span className="muted">· {ev.support} independent reading(s)</span>}
                {ev.agreement != null && <span className="muted"> · agreement {(ev.agreement * 100).toFixed(0)}%</span>}
              </dd>
              <dt className="muted">Detection point</dt>
              <dd>
                {label(ev.source_role)} · {dateTime(ev.captured_at)}
              </dd>
              {!!ev.plate_issues?.length && (
                <>
                  <dt className="muted">Issues</dt>
                  <dd>{ev.plate_issues.join("; ")}</dd>
                </>
              )}
              {!!ev.alternatives?.length && (
                <>
                  <dt className="muted">Other reads</dt>
                  <dd className="flex flex-wrap gap-1">
                    {ev.alternatives.map((a) => (
                      <span key={a.plate} className="plate rounded bg-[var(--panel-2)] px-1.5" title={`${a.votes} vote(s), mean ${a.mean_confidence}`}>
                        {a.plate}
                      </span>
                    ))}
                  </dd>
                </>
              )}
            </dl>
          )}
          {item.related_visit && (
            <p>
              Related visit: <Link className="underline" to={`/visits/${item.related_visit.id}`}>{item.related_visit.visit_no}</Link> <Plate visit={item.related_visit} />
            </p>
          )}

          {open ? (
            <>
              {!!item.suggestions?.length && (
                <div>
                  <div className="muted mb-1 text-xs font-medium uppercase">Suggestions (tap to confirm)</div>
                  <div className="flex flex-wrap gap-2">
                    {item.suggestions.map((s, i) => (
                      <Button key={i} size="lg" onClick={() => pick(s)} loading={act.isPending} title={s.reason}>
                        {s.type === "open_visit" || s.type === "merge" ? <Link2 className="h-4 w-4" /> : <Check className="h-4 w-4" />}
                        <span className="plate">{s.plate ?? s.visit_no}</span>
                        <span className="muted text-xs">{s.type === "open_visit" ? `visit ${s.visit_no}` : s.type === "merge" ? "merge" : s.registered || s.type === "registered" ? "registered" : "format fix"}</span>
                      </Button>
                    ))}
                  </div>
                </div>
              )}
              {item.kind !== "UNMATCHED_BAY_EVENT" && item.kind !== "POSSIBLE_DUPLICATE_VISIT" && item.kind !== "BAY_CONFLICT" && (
                <form
                  className="flex flex-wrap items-end gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    act.mutate(
                      { path: "confirm-plate", body: { plate } },
                      {
                        // Plate and category confirmed in one step; the category call runs only after the plate is saved.
                        onSuccess: () => {
                          if (categoryOpen && category) api.post(`/visits/${item.visit!.id}/category`, { vehicle_type: category, reason: "confirmed in review" }).then(done, done);
                        },
                      },
                    );
                  }}
                >
                  <Field label="Plate as seen in the image" className="min-w-56 flex-1">
                    <PlateInput value={plate} onChange={setPlate} />
                  </Field>
                  {categoryOpen && (
                    <Field label={`Category (AI: ${item.visit!.vehicle_type ?? "unknown"}${item.visit!.ai_vehicle_class ? `, saw "${item.visit!.ai_vehicle_class}"` : ""})`}>
                      <VehicleTypeSelect value={category} onChange={setCategory} allowEmpty />
                    </Field>
                  )}
                  <Button type="submit" variant="primary" size="lg" loading={act.isPending} disabled={!plate.trim()}>
                    {categoryOpen && category ? "Confirm plate & category" : "Confirm plate"}
                  </Button>
                </form>
              )}
              <div className="flex flex-wrap gap-2">
                {item.kind === "UNMATCHED_BAY_EVENT" || item.kind === "NEAR_MATCH" ? (
                  <Button onClick={() => setAssign(true)}>
                    <Link2 className="h-4 w-4" /> Assign to visit…
                  </Button>
                ) : null}
                {item.kind === "BAY_CONFLICT" && (
                  <Button variant="success" onClick={() => act.mutate({ path: "approve", body: { note: "bay conflict acknowledged" } })} loading={act.isPending}>
                    <Check className="h-4 w-4" /> Acknowledge (positions checked)
                  </Button>
                )}
                {(item.kind === "RETROACTIVE_VISIT" || item.kind === "POSSIBLE_DUPLICATE_VISIT" || item.kind === "NEAR_MATCH") && (
                  <Button variant="success" onClick={() => act.mutate({ path: "approve", body: {} })} loading={act.isPending}>
                    <Check className="h-4 w-4" /> Looks right
                  </Button>
                )}
                <Button variant="ghost" onClick={() => setReject(true)}>
                  <X className="h-4 w-4" /> Reject
                </Button>
              </div>
              <ErrorBox error={act.error} />
            </>
          ) : (
            <p className="muted">
              {item.status.toLowerCase()} {item.resolved_at ? dateTime(item.resolved_at) : ""} {item.resolution ? `— ${item.resolution}` : ""}
            </p>
          )}
        </div>
      </div>
      <RejectModal open={reject} onClose={() => setReject(false)} item={item} canCancel={!!item.visit_id && can("OWNER", "COUNTER")} onDone={done} />
      <AssignModal open={assign} onClose={() => setAssign(false)} item={item} onDone={done} />
    </section>
  );
}

function RejectModal({ open, onClose, item, canCancel, onDone }: { open: boolean; onClose: () => void; item: ReviewItem; canCancel: boolean; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const [cancelVisit, setCancelVisit] = useState(false);
  const m = useMutation({
    mutationFn: () => api.post(`/review/${item.id}/reject`, { reason, cancel_visit: cancelVisit }),
    onSuccess: () => {
      onDone();
      onClose();
    },
  });
  return (
    <Modal open={open} onClose={onClose} title="Reject detection">
      <div className="flex flex-col gap-3">
        <Field label="Reason">
          <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. false detection (passer-by)" autoFocus />
        </Field>
        {canCancel && <Checkbox label="Also cancel the visit created from this detection" checked={cancelVisit} onChange={setCancelVisit} />}
        <ErrorBox error={m.error} />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Back</Button>
          <Button variant="danger" disabled={reason.trim().length < 3} loading={m.isPending} onClick={() => m.mutate()}>
            Reject
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function AssignModal({ open, onClose, item, onDone }: { open: boolean; onClose: () => void; item: ReviewItem; onDone: () => void }) {
  const board = useQuery({ queryKey: ["board"], queryFn: () => api.get<{ items: ReviewItem["visit"][] }>("/visits/board"), enabled: open });
  const m = useMutation({
    mutationFn: (visitId: number) => api.post(`/review/${item.id}/assign`, { visit_id: visitId }),
    onSuccess: () => {
      onDone();
      onClose();
    },
  });
  return (
    <Modal open={open} onClose={onClose} title="Which vehicle was it?">
      {board.isLoading && <Spinner />}
      <div className="flex flex-col gap-2">
        {board.data?.items.map(
          (v) =>
            v && (
              <button key={v.id} onClick={() => m.mutate(v.id)} className="flex min-h-12 items-center justify-between gap-2 rounded-lg border border-[var(--border)] px-3 text-left hover:bg-[var(--panel-2)]">
                <span>
                  <Plate visit={v} /> <span className="muted text-xs">{v.visit_no}</span>
                </span>
                <StatusBadge status={v.status} />
              </button>
            ),
        )}
        {board.data?.items.length === 0 && <Empty>No open visits.</Empty>}
      </div>
      <ErrorBox error={m.error} className="mt-3" />
    </Modal>
  );
}
