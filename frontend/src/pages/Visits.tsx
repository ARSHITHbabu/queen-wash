/** Visit history with filters, plus small helpers shared by the customer/vehicle/billing pages. */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Download, Search } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { API, api, qs } from "../api/client";
import { VEHICLE_TYPES, type Page, type Visit } from "../api/types";
import { CategoryBadge, Flags, Plate, StatusBadge } from "../components/domain";
import { Button, Card, Checkbox, ErrorBox, Field, Input, Modal, PageHeader, Pager, Select, Spinner, Table, Textarea } from "../components/ui";
import { useAuth } from "../lib/auth";
import { FLAG_LABEL, STATUS_LABEL, dateTime, label, rupees } from "../lib/format";

// ----------------------------------------------------------------------------- shared helpers

export function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setV(value), ms);
    return () => window.clearTimeout(t);
  }, [value, ms]);
  return v;
}

export const linkCls = "font-medium text-brand hover:underline dark:text-blue-300";

/** Visit rows; customer and bill columns adapt to the viewer's role. */
export function VisitTable({ visits, showCustomer = true }: { visits: Visit[]; showCustomer?: boolean }) {
  const { can } = useAuth();
  const staff = can("OWNER", "COUNTER");
  const head = ["Visit", "Plate", "Type", ...(showCustomer ? ["Customer"] : []), "Status", "Arrived", "Delivered", ...(staff ? ["Bill"] : [])];
  return (
    <Table head={head} empty={!visits.length}>
      {visits.map((v) => (
        <tr key={v.id}>
          <td className="whitespace-nowrap">
            <Link className={linkCls} to={`/visits/${v.id}`}>
              {v.visit_no}
            </Link>
          </td>
          <td className="whitespace-nowrap">
            <Plate visit={v} />
          </td>
          <td>
            <CategoryBadge visit={v} />
          </td>
          {showCustomer && (
            <td>
              {v.customer ? (
                <div className="flex flex-col">
                  {staff ? (
                    <Link className={linkCls} to={`/customers/${v.customer.id}`}>
                      {v.customer.name || "Unnamed"}
                    </Link>
                  ) : (
                    <span>{v.customer.name || "Unnamed"}</span>
                  )}
                  <span className="muted text-xs">{v.customer.phone ?? "—"}</span>
                </div>
              ) : (
                <span className="muted">—</span>
              )}
            </td>
          )}
          <td>
            <div className="flex flex-wrap gap-1">
              <StatusBadge status={v.status} />
              <Flags flags={v.flags} />
            </div>
          </td>
          <td className="whitespace-nowrap">{dateTime(v.arrived_at)}</td>
          <td className="whitespace-nowrap">{dateTime(v.delivered_at)}</td>
          {staff && (
            <td className="whitespace-nowrap">
              {v.bill ? (
                <Link className={linkCls} to={`/billing/${v.bill.id}`}>
                  {v.bill.bill_no} · {rupees(v.bill.total_paise)} · {label(v.bill.status)}
                </Link>
              ) : (
                <span className="muted">—</span>
              )}
            </td>
          )}
        </tr>
      ))}
    </Table>
  );
}

interface ReasonModalProps {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  children?: ReactNode;
  confirmLabel: string;
  onConfirm: (reason: string) => void;
  pending?: boolean;
  error?: unknown;
  variant?: "danger" | "primary";
  /** Extra gate (e.g. an "I understand" checkbox rendered in children). */
  confirmDisabled?: boolean;
  reasonRequired?: boolean;
}

/** Confirmation dialog for audited actions; the reason is recorded server-side. */
export function ReasonModal(props: ReasonModalProps) {
  return props.open ? <ReasonModalBody {...props} /> : null;
}

function ReasonModalBody({ onClose, title, children, confirmLabel, onConfirm, pending, error, variant = "danger", confirmDisabled, reasonRequired = true }: ReasonModalProps) {
  const [reason, setReason] = useState("");
  const ok = (!reasonRequired || reason.trim().length >= 3) && !confirmDisabled;
  return (
    <Modal open onClose={onClose} title={title}>
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (ok) onConfirm(reason.trim());
        }}
      >
        {children}
        <Field label={reasonRequired ? "Reason" : "Reason (optional)"} hint={reasonRequired ? "Required (at least 3 characters). Recorded in the audit log." : "Recorded in the audit log."}>
          <Textarea value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} autoFocus />
        </Field>
        <ErrorBox error={error} />
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Back
          </Button>
          <Button type="submit" variant={variant} loading={pending} disabled={!ok}>
            {confirmLabel}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

/** Owner-only CSV/XLSX export links (plain hrefs: same-origin cookie session). */
export function ExportLinks({ dataset, start, end }: { dataset: "visits" | "bills"; start?: string; end?: string }) {
  const { can } = useAuth();
  if (!can("OWNER")) return null;
  const href = (fmt: string) => `${API}/analytics/export${qs({ dataset, fmt, start: start || undefined, end: end || undefined })}`;
  const cls = "inline-flex h-10 items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--panel)] px-4 text-sm font-medium hover:bg-[var(--panel-2)]";
  const title = start || end ? "Exports the selected date range" : "No dates selected: exports today only";
  return (
    <>
      <a className={cls} href={href("csv")} title={title}>
        <Download className="h-4 w-4" /> CSV
      </a>
      <a className={cls} href={href("xlsx")} title={title}>
        <Download className="h-4 w-4" /> Excel
      </a>
    </>
  );
}

// ----------------------------------------------------------------------------- page

const LIMIT = 50;
const STATUSES = Object.keys(STATUS_LABEL);

interface Filters {
  status: string[];
  from: string;
  to: string;
  review: boolean;
  flag: string;
  type: string;
}

export default function Visits() {
  const { can } = useAuth();
  const [sp] = useSearchParams();
  // Filters can be pre-set by links from other pages (e.g. /visits?status=ARRIVED&date_from=2026-12-01).
  const [f, setF] = useState<Filters>(() => ({
    status: sp.getAll("status"),
    from: sp.get("date_from") ?? "",
    to: sp.get("date_to") ?? "",
    review: sp.get("needs_review") === "true",
    flag: sp.get("flag") ?? "",
    type: sp.get("vehicle_type") ?? "",
  }));
  const [qText, setQText] = useState(sp.get("q") ?? "");
  const q = useDebounced(qText.trim());
  const [offset, setOffset] = useState(0);
  const patch = (p: Partial<Filters>) => {
    setF((x) => ({ ...x, ...p }));
    setOffset(0);
  };

  const params = {
    q: q || undefined,
    status: f.status,
    date_from: f.from || undefined,
    date_to: f.to || undefined,
    needs_review: f.review || undefined,
    flag: f.flag || undefined,
    vehicle_type: f.type || undefined,
    limit: LIMIT,
    offset,
  };
  const list = useQuery({
    queryKey: ["visits", "history", params],
    queryFn: () => api.get<Page<Visit>>("/visits", params),
    placeholderData: keepPreviousData,
  });

  const toggleStatus = (s: string) => patch({ status: f.status.includes(s) ? f.status.filter((x) => x !== s) : [...f.status, s] });
  const anyFilter = !!(q || f.status.length || f.from || f.to || f.review || f.flag || f.type);

  return (
    <div>
      <PageHeader
        title="Visits"
        sub={
          (list.data ? `${list.data.total} visit${list.data.total === 1 ? "" : "s"}` : "Visit history") +
          (can("BAY") ? " · bay staff see today's visits only" : "")
        } actions={<ExportLinks dataset="visits" start={f.from} end={f.to} />} />

      <Card className="mb-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Search" className="sm:col-span-2">
            <div className="relative">
              <Search className="muted pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2" />
              <Input
                className="w-full pl-9"
                value={qText}
                onChange={(e) => {
                  setQText(e.target.value);
                  setOffset(0);
                }}
                placeholder="Plate, visit no, customer name or phone"
                type="search"
              />
            </div>
          </Field>
          <Field label="From">
            <Input type="date" value={f.from} onChange={(e) => patch({ from: e.target.value })} />
          </Field>
          <Field label="To">
            <Input type="date" value={f.to} min={f.from || undefined} onChange={(e) => patch({ to: e.target.value })} />
          </Field>
          <Field label="Vehicle type">
            <Select value={f.type} onChange={(e) => patch({ type: e.target.value })}>
              <option value="">All types</option>
              {VEHICLE_TYPES.map((t) => (
                <option key={t} value={t}>
                  {label(t)}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Flag">
            <Select value={f.flag} onChange={(e) => patch({ flag: e.target.value })}>
              <option value="">Any</option>
              {Object.entries(FLAG_LABEL).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </Select>
          </Field>
          <div className="flex items-end">
            <Checkbox label="Needs review only" checked={f.review} onChange={(v) => patch({ review: v })} />
          </div>
          <div className="flex items-end justify-start lg:justify-end">
            {anyFilter && (
              <Button
                variant="ghost"
                onClick={() => {
                  setQText("");
                  patch({ status: [], from: "", to: "", review: false, flag: "", type: "" });
                }}
              >
                Clear filters
              </Button>
            )}
          </div>
        </div>
        <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Status">
          {STATUSES.map((s) => {
            const on = f.status.includes(s);
            return (
              <button
                key={s}
                type="button"
                aria-pressed={on}
                onClick={() => toggleStatus(s)}
                className={`h-10 rounded-full border px-4 text-sm ${on ? "border-brand bg-brand text-white" : "border-[var(--border)] hover:bg-[var(--panel-2)]"}`}
              >
                {STATUS_LABEL[s]}
              </button>
            );
          })}
        </div>
      </Card>

      <ErrorBox error={list.error} className="mb-4" />
      <Card padded={false}>
        {list.isPending ? (
          <Spinner />
        ) : (
          <>
            <VisitTable visits={list.data?.items ?? []} />
            <Pager total={list.data?.total ?? 0} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </Card>
    </div>
  );
}
