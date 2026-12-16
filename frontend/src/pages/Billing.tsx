/** Billing: bills list, price list, bill detail (edit / pay / cancel) and printable receipt. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, IndianRupee, Pencil, Plus, Printer, Search, Trash2 } from "lucide-react";
import { useState } from "react";
import { flushSync } from "react-dom";
import { Link, useParams } from "react-router";
import { api } from "../api/client";
import { VEHICLE_TYPES, type Bill, type BillLine, type Page } from "../api/types";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Modal, Notice, PageHeader, Pager, Select, Spinner, Table, Tabs, Textarea, type Tone } from "../components/ui";
import { useAuth } from "../lib/auth";
import { date, dateTime, label, rupees, toPaise } from "../lib/format";
import { ExportLinks, ReasonModal, linkCls, useDebounced } from "./Visits";

interface Line extends BillLine {
  amount_paise?: number;
  note?: string | null;
}
type BillFull = Omit<Bill, "lines"> & { lines?: Line[]; cancelled_at?: string | null };

interface PriceEntry {
  id: number;
  vehicle_type: string;
  amount_paise: number;
  effective_from: string;
  note: string | null;
  created_at: string;
}
interface Prices {
  current: Record<string, PriceEntry>;
  history: PriceEntry[];
}
interface Receipt {
  business: { name: string | null; address: string | null; phone: string | null; gstin: string | null };
  bill: BillFull;
  cgst_paise: number;
  sgst_paise: number;
}

const LIMIT = 50;
const PAYMENT_MODES = ["CASH", "UPI", "CARD"] as const;
const BILL_TONE: Record<string, Tone> = { UNPAID: "amber", PAID: "green", CANCELLED: "red" };

/** Signed money: negative amounts (discounts) render as "−₹50". */
const money = (p: number | null | undefined) => (p != null && p < 0 ? `−${rupees(-p)}` : rupees(p));
const lineAmount = (l: Line) => l.amount_paise ?? l.quantity * l.unit_paise;
const pctFromBp = (bp: number) => `${(bp / 100).toLocaleString("en-IN", { maximumFractionDigits: 2 })}%`;

export const BillStatusBadge = ({ status }: { status: string }) => <Badge tone={BILL_TONE[status] ?? "gray"}>{label(status)}</Badge>;

function usePrices() {
  return useQuery({ queryKey: ["prices"], queryFn: () => api.get<Prices>("/prices"), staleTime: 60000 });
}

// ----------------------------------------------------------------------------- list page

export default function Billing() {
  const [tab, setTab] = useState<"bills" | "prices">("bills");
  return (
    <div>
      <PageHeader title="Billing" />
      <div className="mb-4">
        <Tabs
          tabs={[
            { id: "bills", label: "Bills" },
            { id: "prices", label: "Price list" },
          ]}
          value={tab}
          onChange={setTab}
        />
      </div>
      {tab === "bills" ? <BillsList /> : <PriceList />}
    </div>
  );
}

function BillsList() {
  const [text, setText] = useState("");
  const q = useDebounced(text.trim());
  const [f, setF] = useState({ status: "", mode: "", from: "", to: "" });
  const [offset, setOffset] = useState(0);
  const patch = (p: Partial<typeof f>) => {
    setF((x) => ({ ...x, ...p }));
    setOffset(0);
  };
  const params = { q: q || undefined, status: f.status || undefined, payment_mode: f.mode || undefined, date_from: f.from || undefined, date_to: f.to || undefined, limit: LIMIT, offset };
  const list = useQuery({ queryKey: ["bills", "list", params], queryFn: () => api.get<Page<Bill>>("/bills", params), placeholderData: keepPreviousData });
  const items = list.data?.items ?? [];

  return (
    <>
      <Card className="mb-4" title={list.data ? `${list.data.total} bill${list.data.total === 1 ? "" : "s"}` : "Bills"} actions={<ExportLinks dataset="bills" start={f.from} end={f.to} />}>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <Field label="Search" className="sm:col-span-2 lg:col-span-1">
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
                placeholder="Bill no or plate"
              />
            </div>
          </Field>
          <Field label="Status">
            <Select value={f.status} onChange={(e) => patch({ status: e.target.value })}>
              <option value="">All</option>
              {Object.keys(BILL_TONE).map((s) => (
                <option key={s} value={s}>
                  {label(s)}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Payment mode">
            <Select value={f.mode} onChange={(e) => patch({ mode: e.target.value })}>
              <option value="">All</option>
              {PAYMENT_MODES.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="From">
            <Input type="date" value={f.from} onChange={(e) => patch({ from: e.target.value })} />
          </Field>
          <Field label="To">
            <Input type="date" value={f.to} min={f.from || undefined} onChange={(e) => patch({ to: e.target.value })} />
          </Field>
        </div>
      </Card>
      <ErrorBox error={list.error} className="mb-4" />
      <Card padded={false}>
        {list.isPending ? (
          <Spinner />
        ) : (
          <>
            <Table head={["Bill", "Date", "Plate", "Customer", "Type", "Total", "Status", "Paid by"]} empty={!items.length}>
              {items.map((b) => (
                <tr key={b.id}>
                  <td className="whitespace-nowrap">
                    <Link className={linkCls} to={`/billing/${b.id}`}>
                      {b.bill_no}
                    </Link>
                  </td>
                  <td className="whitespace-nowrap">{dateTime(b.created_at)}</td>
                  <td className="whitespace-nowrap">{b.plate_snapshot ? <span className="plate">{b.plate_snapshot}</span> : <span className="muted">—</span>}</td>
                  <td>{b.customer_name_snapshot || "—"}</td>
                  <td>{label(b.vehicle_type_snapshot)}</td>
                  <td className="text-right whitespace-nowrap tabular-nums">{rupees(b.total_paise)}</td>
                  <td>
                    <BillStatusBadge status={b.status} />
                  </td>
                  <td>{b.payment_mode ?? "—"}</td>
                </tr>
              ))}
            </Table>
            <Pager total={list.data?.total ?? 0} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </Card>
    </>
  );
}

function PriceList() {
  const { can } = useAuth();
  const owner = can("OWNER");
  const prices = usePrices();
  const [editing, setEditing] = useState<string | null>(null);
  if (prices.isPending) return <Spinner />;
  if (prices.error) return <ErrorBox error={prices.error} />;
  const { current, history } = prices.data;
  return (
    <div className="flex flex-col gap-4">
      {!owner && <Notice tone="blue">Only the owner can change prices.</Notice>}
      <Card title="Current prices" padded={false}>
        <Table head={["Vehicle type", "Price", "Effective from", "Note", ...(owner ? [""] : [])]}>
          {VEHICLE_TYPES.map((t) => {
            const e = current[t];
            return (
              <tr key={t}>
                <td className="font-medium">{label(t)}</td>
                <td className="tabular-nums">{e ? rupees(e.amount_paise) : <span className="muted">Not set</span>}</td>
                <td className="whitespace-nowrap">{dateTime(e?.effective_from)}</td>
                <td>{e?.note || "—"}</td>
                {owner && (
                  <td className="text-right">
                    <Button size="sm" onClick={() => setEditing(t)}>
                      <Pencil className="h-4 w-4" /> Change
                    </Button>
                  </td>
                )}
              </tr>
            );
          })}
        </Table>
      </Card>
      <Card title="Price history" padded={false}>
        <Table head={["Effective from", "Vehicle type", "Price", "Note"]} empty={!history.length}>
          {history.map((h) => (
            <tr key={h.id}>
              <td className="whitespace-nowrap">{dateTime(h.effective_from)}</td>
              <td>{label(h.vehicle_type)}</td>
              <td className="tabular-nums">{rupees(h.amount_paise)}</td>
              <td>{h.note || "—"}</td>
            </tr>
          ))}
        </Table>
      </Card>
      {editing && <PriceModal vehicleType={editing} current={current[editing]} onClose={() => setEditing(null)} />}
    </div>
  );
}

function PriceModal({ vehicleType, current, onClose }: { vehicleType: string; current?: PriceEntry; onClose: () => void }) {
  const qc = useQueryClient();
  const [amount, setAmount] = useState(current ? String(current.amount_paise / 100) : "");
  const [note, setNote] = useState("");
  const valid = amount.trim() !== "" && Number.isFinite(Number(amount)) && Number(amount) >= 0;
  const save = useMutation({
    mutationFn: () => api.post("/prices", { vehicle_type: vehicleType, amount_paise: toPaise(amount), note: note.trim() || null }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["prices"] });
      onClose();
    },
  });
  return (
    <Modal open onClose={onClose} title={`Change ${label(vehicleType).toLowerCase()} price`}>
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (valid) save.mutate();
        }}
      >
        <p className="muted text-sm">Current: {current ? rupees(current.amount_paise) : "not set"}. The new price applies to bills created from now on; existing bills are unchanged.</p>
        <Field label="New price (₹)">
          <Input type="number" inputMode="decimal" min={0} step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} required autoFocus />
        </Field>
        <Field label="Note (optional)">
          <Input value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} />
        </Field>
        <ErrorBox error={save.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={save.isPending} disabled={!valid}>
            Save price
          </Button>
        </div>
      </form>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- bill detail

export function BillPage() {
  const id = Number(useParams().id);
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [paying, setPaying] = useState(false);
  const [cancelling, setCancelling] = useState(false);

  // Keys start with "bills" so bill.* live messages refresh them.
  const bill = useQuery({ queryKey: ["bills", "detail", id], queryFn: () => api.get<BillFull>(`/bills/${id}`), enabled: Number.isFinite(id) });
  const receipt = useQuery({ queryKey: ["bills", "receipt", id], queryFn: () => api.get<Receipt>(`/bills/${id}/receipt`), enabled: Number.isFinite(id) });

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["bills"] });
    qc.invalidateQueries({ queryKey: ["visit"] });
    qc.invalidateQueries({ queryKey: ["visits"] });
    qc.invalidateQueries({ queryKey: ["notifications"] });
  };
  const cancel = useMutation({
    mutationFn: (reason: string) => api.post<BillFull>(`/bills/${id}/cancel`, { reason }),
    onSuccess: () => {
      refresh();
      setCancelling(false);
    },
  });

  if (bill.isPending) return <Spinner />;
  if (bill.error) return <ErrorBox error={bill.error} />;
  const b = bill.data;
  const lines = b.lines ?? [];
  const unpaid = b.status === "UNPAID";

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-2">
            Bill {b.bill_no} <BillStatusBadge status={b.status} />
          </span>
        }
        sub={
          <>
            <Link to="/billing" className={linkCls}>
              Billing
            </Link>{" "}
            ·{" "}
            <Link to={`/visits/${b.visit_id}`} className={linkCls}>
              Visit
            </Link>{" "}
            · created {dateTime(b.created_at)}
          </>
        }
        actions={
          <>
            {unpaid && !editing && (
              <Button onClick={() => setEditing(true)}>
                <Pencil className="h-4 w-4" /> Edit lines
              </Button>
            )}
            {b.status !== "CANCELLED" && (
              <Button variant="danger" onClick={() => setCancelling(true)}>
                <Ban className="h-4 w-4" /> Cancel bill
              </Button>
            )}
            {unpaid && (
              <Button variant="success" size="lg" onClick={() => setPaying(true)} disabled={editing}>
                <IndianRupee className="h-4 w-4" /> Take payment · {rupees(b.total_paise)}
              </Button>
            )}
          </>
        }
      />

      {b.status === "CANCELLED" && (
        <Notice>
          Cancelled{b.cancelled_at ? ` ${dateTime(b.cancelled_at)}` : ""}. Reason: {b.cancelled_reason || "—"}
        </Notice>
      )}
      {b.status === "PAID" && (
        <Notice tone="green">
          Paid by {b.payment_mode ?? "—"} on {dateTime(b.paid_at)}.
        </Notice>
      )}

      <div className="grid gap-4 xl:grid-cols-[1fr_24rem]">
        <div className="flex flex-col gap-4">
          {editing ? (
            <LineEditor bill={b} onDone={() => setEditing(false)} onSaved={refresh} />
          ) : (
            <Card title="Lines" padded={false}>
              <Table head={["Description", "Kind", "Qty", "Unit", "Amount"]} empty={!lines.length}>
                {lines.map((l, i) => (
                  <tr key={l.id ?? i}>
                    <td>
                      {l.description}
                      {l.note && <div className="muted text-xs">Note: {l.note}</div>}
                    </td>
                    <td>
                      <Badge tone={l.kind === "ADJUSTMENT" ? "violet" : l.kind === "EXTRA" ? "blue" : "gray"}>{l.kind === "ADJUSTMENT" && l.unit_paise < 0 ? "Discount" : label(l.kind)}</Badge>
                    </td>
                    <td className="tabular-nums">{l.quantity}</td>
                    <td className="tabular-nums whitespace-nowrap">{money(l.unit_paise)}</td>
                    <td className="text-right tabular-nums whitespace-nowrap">{money(lineAmount(l))}</td>
                  </tr>
                ))}
              </Table>
              <Totals bill={b} cgst={receipt.data?.cgst_paise} sgst={receipt.data?.sgst_paise} />
            </Card>
          )}
          <Card title="Details">
            <dl className="grid grid-cols-[8rem_1fr] gap-x-3 gap-y-2 text-sm">
              <dt className="muted">Plate</dt>
              <dd>{b.plate_snapshot ? <span className="plate">{b.plate_snapshot}</span> : "—"}</dd>
              <dt className="muted">Vehicle type</dt>
              <dd>{label(b.vehicle_type_snapshot)}</dd>
              <dt className="muted">Customer</dt>
              <dd>
                {b.customer_id ? (
                  <Link className={linkCls} to={`/customers/${b.customer_id}`}>
                    {b.customer_name_snapshot || "Unnamed"}
                  </Link>
                ) : (
                  b.customer_name_snapshot || "—"
                )}
              </dd>
              <dt className="muted">Financial year</dt>
              <dd>{b.financial_year}</dd>
              <dt className="muted">GST</dt>
              <dd>{b.gst_enabled ? `${pctFromBp(b.tax_rate_bp)} · GSTIN ${b.gstin ?? "—"} · SAC ${b.sac_code ?? "—"}` : "Not applied"}</dd>
              <dt className="muted">Notes</dt>
              <dd className="whitespace-pre-wrap">{b.notes || "—"}</dd>
            </dl>
          </Card>
        </div>

        <ReceiptPanel receipt={receipt.data} loading={receipt.isPending} error={receipt.error} />
      </div>

      {paying && (
        <PayModal
          bill={b}
          onClose={() => setPaying(false)}
          onPaid={() => {
            refresh();
            setPaying(false);
          }}
        />
      )}
      <ReasonModal
        open={cancelling}
        onClose={() => {
          cancel.reset();
          setCancelling(false);
        }}
        title={`Cancel bill ${b.bill_no}`}
        confirmLabel="Cancel bill"
        onConfirm={(r) => cancel.mutate(r)}
        pending={cancel.isPending}
        error={cancel.error}
      >
        <Notice>
          Bills are never deleted: this bill ({rupees(b.total_paise)}{b.status === "PAID" ? `, paid by ${b.payment_mode ?? "—"}` : ""}) stays on record as cancelled. A new bill can then be created from the visit.
        </Notice>
      </ReasonModal>
    </div>
  );
}

function Totals({ bill, cgst, sgst }: { bill: BillFull; cgst?: number; sgst?: number }) {
  const half = pctFromBp(bill.tax_rate_bp / 2);
  return (
    <dl className="ml-auto grid max-w-xs grid-cols-[1fr_auto] gap-x-6 gap-y-1 p-4 text-sm tabular-nums">
      <dt className="muted">Subtotal</dt>
      <dd className="text-right">{money(bill.subtotal_paise)}</dd>
      {bill.gst_enabled && (
        <>
          <dt className="muted">CGST {half}</dt>
          <dd className="text-right">{rupees(cgst)}</dd>
          <dt className="muted">SGST {half}</dt>
          <dd className="text-right">{rupees(sgst)}</dd>
        </>
      )}
      <dt className="font-semibold">Total</dt>
      <dd className="text-right text-base font-semibold">{rupees(bill.total_paise)}</dd>
    </dl>
  );
}

// ----------------------------------------------------------------------------- line editor

interface DraftLine {
  key: number;
  kind: string;
  description: string;
  quantity: string;
  /** Rupees as typed. For ADJUSTMENT this is the positive discount; it is negated on save. */
  amount: string;
  note: string;
  from_price_list: boolean | null;
}

let nextKey = 1;
const toDraft = (l: Line): DraftLine => ({
  key: nextKey++,
  kind: l.kind,
  description: l.description,
  quantity: String(l.quantity),
  amount: String((l.kind === "ADJUSTMENT" ? -l.unit_paise : l.unit_paise) / 100),
  note: l.note ?? "",
  from_price_list: l.from_price_list ?? null,
});
const unitPaise = (d: DraftLine) => (d.kind === "ADJUSTMENT" ? -toPaise(d.amount) : toPaise(d.amount));

function LineEditor({ bill, onDone, onSaved }: { bill: BillFull; onDone: () => void; onSaved: () => void }) {
  const prices = usePrices();
  const [lines, setLines] = useState<DraftLine[]>(() => (bill.lines ?? []).map(toDraft));
  const [notes, setNotes] = useState(bill.notes ?? "");
  const listPrice = bill.vehicle_type_snapshot ? prices.data?.current[bill.vehicle_type_snapshot]?.amount_paise : undefined;

  const set = (key: number, p: Partial<DraftLine>) => setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...p } : l)));
  const add = (kind: "EXTRA" | "ADJUSTMENT") =>
    setLines((ls) => [...ls, { key: nextKey++, kind, description: kind === "ADJUSTMENT" ? "Discount" : "", quantity: "1", amount: "", note: "", from_price_list: false }]);

  const invalid = lines.find((l) => {
    const qty = Number(l.quantity);
    const amt = Number(l.amount);
    return !l.description.trim() || !Number.isInteger(qty) || qty < 1 || qty > 100 || l.amount.trim() === "" || !Number.isFinite(amt) || amt < 0;
  });
  const subtotal = lines.reduce((s, l) => s + (Number(l.quantity) || 0) * unitPaise(l), 0);
  const priceChanged = (l: DraftLine) => l.kind === "BASE" && listPrice != null && toPaise(l.amount) !== listPrice;
  const problem = !lines.length
    ? "A bill needs at least one line."
    : invalid
      ? "Each line needs a description, a quantity of 1–100 and a non-negative amount."
      : subtotal < 0
        ? "Discounts cannot exceed the bill amount."
        : null;

  const save = useMutation({
    mutationFn: () =>
      api.put<BillFull>(`/bills/${bill.id}/lines`, {
        lines: lines.map((l) => ({
          kind: l.kind,
          description: l.description.trim(),
          quantity: Number(l.quantity),
          unit_paise: unitPaise(l),
          from_price_list: l.kind === "BASE" ? !priceChanged(l) && l.from_price_list !== false : false,
          note: l.note.trim() || null,
        })),
        notes: notes.trim() || null,
      }),
    onSuccess: () => {
      onSaved();
      onDone();
    },
  });

  return (
    <Card title="Edit lines" actions={<span className="muted text-xs">Only unpaid bills can be edited</span>}>
      <div className="flex flex-col gap-3">
        {lines.map((l) => {
          const isDiscount = l.kind === "ADJUSTMENT";
          return (
            <div key={l.key} className="rounded-lg border border-[var(--border)] p-3">
              <div className="grid gap-2 sm:grid-cols-[8rem_1fr_5rem_8rem_auto] sm:items-end">
                <Field label="Kind">
                  <Select value={l.kind} onChange={(e) => set(l.key, { kind: e.target.value })}>
                    <option value="BASE">Base wash</option>
                    <option value="EXTRA">Extra</option>
                    <option value="ADJUSTMENT">Discount</option>
                  </Select>
                </Field>
                <Field label="Description">
                  <Input value={l.description} onChange={(e) => set(l.key, { description: e.target.value })} maxLength={200} />
                </Field>
                <Field label="Qty">
                  <Input type="number" inputMode="numeric" min={1} max={100} step={1} value={l.quantity} onChange={(e) => set(l.key, { quantity: e.target.value })} />
                </Field>
                <Field label={isDiscount ? "Discount ₹" : "Unit ₹"}>
                  <Input type="number" inputMode="decimal" min={0} step="0.01" value={l.amount} onChange={(e) => set(l.key, { amount: e.target.value })} />
                </Field>
                <Button type="button" variant="ghost" aria-label="Remove line" title="Remove line" onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))}>
                  <Trash2 className="h-4 w-4" />
                </Button>
              </div>
              {(l.kind === "BASE" || l.note) && (
                <Field
                  className="mt-2"
                  label={priceChanged(l) ? "Reason for price change (required)" : "Line note"}
                  hint={listPrice != null ? `Price list: ${rupees(listPrice)} for ${label(bill.vehicle_type_snapshot).toLowerCase()}` : undefined}
                  error={priceChanged(l) && !l.note.trim() ? "Explain why this differs from the price list" : null}
                >
                  <Input value={l.note} onChange={(e) => set(l.key, { note: e.target.value })} maxLength={500} />
                </Field>
              )}
              <div className="muted mt-2 text-right text-xs tabular-nums">Line total: {money((Number(l.quantity) || 0) * unitPaise(l))}</div>
            </div>
          );
        })}
        {!lines.length && <Empty>No lines.</Empty>}
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" onClick={() => add("EXTRA")}>
            <Plus className="h-4 w-4" /> Extra charge
          </Button>
          <Button type="button" size="sm" onClick={() => add("ADJUSTMENT")}>
            <Plus className="h-4 w-4" /> Discount
          </Button>
        </div>
        <Field label="Bill notes">
          <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={1000} />
        </Field>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-sm">
            Subtotal: <strong className="tabular-nums">{money(subtotal)}</strong>
            {bill.gst_enabled && <span className="muted"> + GST (calculated on save)</span>}
          </span>
          <div className="flex gap-2">
            <Button type="button" onClick={onDone}>
              Discard
            </Button>
            <Button type="button" variant="primary" loading={save.isPending} disabled={!!problem} onClick={() => save.mutate()}>
              Save lines
            </Button>
          </div>
        </div>
        {problem && <p className="text-sm text-red-600">{problem}</p>}
        <ErrorBox error={save.error} />
      </div>
    </Card>
  );
}

// ----------------------------------------------------------------------------- payment

function PayModal({ bill, onClose, onPaid }: { bill: BillFull; onClose: () => void; onPaid: () => void }) {
  const [mode, setMode] = useState<(typeof PAYMENT_MODES)[number] | null>(null);
  const [receipt, setReceipt] = useState<"default" | "yes" | "no">("default");
  const pay = useMutation({
    mutationFn: () => api.post<BillFull>(`/bills/${bill.id}/pay`, { payment_mode: mode, send_receipt: receipt === "default" ? null : receipt === "yes" }),
    onSuccess: onPaid,
  });
  return (
    <Modal open onClose={onClose} title={`Take payment · ${bill.bill_no}`}>
      <div className="flex flex-col gap-4">
        <div className="text-center">
          <div className="muted text-xs uppercase">Amount due</div>
          <div className="text-3xl font-semibold tabular-nums">{rupees(bill.total_paise)}</div>
        </div>
        <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label="Payment mode">
          {PAYMENT_MODES.map((m) => (
            <Button key={m} size="lg" role="radio" aria-checked={mode === m} variant={mode === m ? "primary" : "secondary"} onClick={() => setMode(m)}>
              {m}
            </Button>
          ))}
        </div>
        <Field label="WhatsApp receipt" hint="Only sent to customers who have given WhatsApp consent.">
          <Select value={receipt} onChange={(e) => setReceipt(e.target.value as typeof receipt)}>
            <option value="default">As per settings</option>
            <option value="yes">Send receipt</option>
            <option value="no">Don't send</option>
          </Select>
        </Field>
        <ErrorBox error={pay.error} />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Back</Button>
          <Button variant="success" size="lg" disabled={!mode} loading={pay.isPending} onClick={() => pay.mutate()}>
            Confirm {mode ? `${mode} ` : ""}payment
          </Button>
        </div>
      </div>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- receipt

function ReceiptPanel({ receipt, loading, error }: { receipt?: Receipt; loading: boolean; error: unknown }) {
  const [fmt, setFmt] = useState<"80mm" | "a4">("80mm");
  const print = (f: "80mm" | "a4") => {
    flushSync(() => setFmt(f)); // apply the format class before the print dialog snapshots the page
    window.print();
  };
  return (
    <Card
      title="Receipt"
      actions={
        <>
          <Button size="sm" onClick={() => print("80mm")} disabled={!receipt}>
            <Printer className="h-4 w-4" /> Print 80 mm
          </Button>
          <Button size="sm" onClick={() => print("a4")} disabled={!receipt}>
            <Printer className="h-4 w-4" /> Print A4
          </Button>
        </>
      }
    >
      <ErrorBox error={error} />
      {loading ? (
        <Spinner />
      ) : receipt ? (
        <div className="overflow-x-auto rounded-lg bg-white p-3 text-black">
          <style>{fmt === "80mm" ? "@media print { @page { size: 80mm auto; margin: 3mm; } }" : "@media print { @page { size: A4; margin: 15mm; } }"}</style>
          <ReceiptView r={receipt} thermal={fmt === "80mm"} />
        </div>
      ) : null}
    </Card>
  );
}

function ReceiptView({ r, thermal }: { r: Receipt; thermal: boolean }) {
  const b = r.bill;
  const lines = b.lines ?? [];
  const half = pctFromBp(b.tax_rate_bp / 2);
  const row = "flex justify-between gap-2";
  return (
    <div className={`print-area mx-auto font-mono text-xs ${thermal ? "print-80mm max-w-[72mm]" : "max-w-[180mm] p-4 text-sm"}`}>
      <div className="text-center">
        <div className="text-base font-bold">{r.business.name || "—"}</div>
        {r.business.address && <div className="whitespace-pre-line">{r.business.address}</div>}
        {r.business.phone && <div>Ph: {r.business.phone}</div>}
        {b.gst_enabled && <div>GSTIN: {r.business.gstin || b.gstin || "—"}</div>}
        <div className="mt-1 font-bold">{b.gst_enabled ? "TAX INVOICE" : "RECEIPT"}</div>
        {b.status !== "PAID" && <div className="mt-1 border border-black px-1 font-bold">{b.status === "CANCELLED" ? "CANCELLED" : "UNPAID"}</div>}
      </div>
      <hr className="my-2 border-dashed border-black" />
      <div className={row}>
        <span>Bill no</span>
        <span>{b.bill_no}</span>
      </div>
      <div className={row}>
        <span>Date</span>
        <span>{dateTime(b.paid_at ?? b.created_at)}</span>
      </div>
      <div className={row}>
        <span>Vehicle</span>
        <span>{b.plate_snapshot || "—"}</span>
      </div>
      <div className={row}>
        <span>Type</span>
        <span>{label(b.vehicle_type_snapshot)}</span>
      </div>
      <div className={row}>
        <span>Customer</span>
        <span>{b.customer_name_snapshot || "—"}</span>
      </div>
      {b.gst_enabled && b.sac_code && (
        <div className={row}>
          <span>SAC</span>
          <span>{b.sac_code}</span>
        </div>
      )}
      <hr className="my-2 border-dashed border-black" />
      {lines.map((l, i) => (
        <div key={l.id ?? i} className="mb-1">
          <div className={row}>
            <span>{l.description}</span>
            <span className="whitespace-nowrap">{money(lineAmount(l))}</span>
          </div>
          {l.quantity > 1 && (
            <div className="pl-2">
              {l.quantity} × {money(l.unit_paise)}
            </div>
          )}
        </div>
      ))}
      <hr className="my-2 border-dashed border-black" />
      <div className={row}>
        <span>Subtotal</span>
        <span>{money(b.subtotal_paise)}</span>
      </div>
      {b.gst_enabled && (
        <>
          <div className={row}>
            <span>CGST {half}</span>
            <span>{rupees(r.cgst_paise)}</span>
          </div>
          <div className={row}>
            <span>SGST {half}</span>
            <span>{rupees(r.sgst_paise)}</span>
          </div>
        </>
      )}
      <div className={`${row} mt-1 text-sm font-bold`}>
        <span>TOTAL</span>
        <span>{rupees(b.total_paise)}</span>
      </div>
      <div className={row}>
        <span>Payment</span>
        <span>{b.payment_mode ?? (b.status === "PAID" ? "—" : "Not paid")}</span>
      </div>
      <hr className="my-2 border-dashed border-black" />
      <div className="text-center">Thank you! · {date(b.paid_at ?? b.created_at)}</div>
    </div>
  );
}
