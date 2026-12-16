/**
 * AI Recognition & Testing.
 * - Recognition only: run the real models on an upload and inspect every detection; visits never change.
 * - Operational: the upload behaves as if captured by the chosen detection point (camera role).
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Ban, Cpu, FileVideo, ShieldAlert, Upload } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api, uploadWithProgress } from "../api/client";
import type { Detection, Job, Source, TrackEntry } from "../api/types";
import { CharConfidences, Confidence, EventStatusBadge, Media } from "../components/domain";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Notice, PageHeader, Select, Spinner, Table, Tabs } from "../components/ui";
import { conf, dateTime, label } from "../lib/format";

interface ModelInfo {
  recognition_enabled: boolean;
  components: { role: string; name: string; loaded: boolean; version: string | null; error: string | null; licence: string; commercial: string; source: string }[];
  runtime?: Record<string, unknown>;
  [k: string]: unknown;
}

const JOB_TONE = { QUEUED: "gray", RUNNING: "blue", COMPLETED: "green", FAILED: "red", CANCELLED: "gray" } as const;

export default function Recognition() {
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: () => api.get<Job[]>("/recognition/jobs", { limit: 50 }), refetchInterval: (q) => (q.state.data?.some((j) => j.status === "RUNNING" || j.status === "QUEUED") ? 3000 : false) });
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title="AI recognition & testing" sub="Run the real detection and OCR models on images or videos. Results show exactly what the models reported." />
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <UploadCard />
        <ModelsCard />
      </div>
      <Card title="Processing jobs" padded={false}>
        <ErrorBox error={jobs.error} className="m-3" />
        {jobs.isLoading ? (
          <Spinner />
        ) : (
          <Table head={["#", "File", "Mode", "Status", "Result", "Created"]} empty={!jobs.data?.length}>
            {jobs.data?.map((j) => (
              <tr key={j.id}>
                <td>
                  <Link className="underline" to={`/recognition/jobs/${j.id}`}>
                    {j.id}
                  </Link>
                </td>
                <td>{j.kind === "VIDEO_RECOGNITION" ? "Video" : "Image"}</td>
                <td>{j.mode === "OPERATIONAL" ? <Badge tone="violet">Operational</Badge> : <Badge>Recognition only</Badge>}</td>
                <td>
                  <Badge tone={JOB_TONE[j.status]}>{j.status === "RUNNING" ? `Running ${Math.round(j.progress * 100)}%` : j.status}</Badge>
                </td>
                <td className="text-xs">{summaryLine(j)}</td>
                <td className="whitespace-nowrap">{dateTime(j.created_at)}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}

function summaryLine(j: Job) {
  const s = j.summary;
  if (j.error) return <span className="text-red-600">{j.error}</span>;
  if (!s) return "—";
  if (s.type === "image") return `${s.vehicles} vehicle(s), ${s.plates} plate(s), ${s.plates_accepted} accepted`;
  if (s.type === "video") return `${s.frames_processed} frames, ${s.tracks.length} track(s), ${s.events.length} event(s)`;
  return "—";
}

/** Convert a datetime-local value (interpreted as IST) to ISO with +05:30. */
const istToIso = (v: string) => (v ? `${v}:00+05:30` : "");

function UploadCard() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api.get<Source[]>("/sources") });
  const [file, setFile] = useState<File | null>(null);
  const [mode, setMode] = useState<"RECOGNITION_ONLY" | "OPERATIONAL">("RECOGNITION_ONLY");
  const [sourceId, setSourceId] = useState("");
  const [recordedAt, setRecordedAt] = useState("");
  const [fps, setFps] = useState("");
  const [progress, setProgress] = useState<number | null>(null);
  const isVideo = !!file && file.type.startsWith("video/");
  const opSources = (sources.data ?? []).filter((s) => s.role !== "DIAGNOSTIC" && s.enabled);

  const up = useMutation({
    mutationFn: () => {
      const f = new FormData();
      f.append("file", file!);
      f.append("mode", mode);
      if (sourceId) f.append("source_id", sourceId);
      if (recordedAt) f.append("recorded_at", istToIso(recordedAt));
      if (fps) f.append("sample_fps", fps);
      return uploadWithProgress<Job>("/recognition/jobs", f, setProgress);
    },
    onSuccess: (j) => {
      qc.invalidateQueries({ queryKey: ["jobs"] });
      nav(`/recognition/jobs/${j.id}`);
    },
    onSettled: () => setProgress(null),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    up.mutate();
  };

  return (
    <Card title="Upload image or video">
      <form onSubmit={submit} className="flex flex-col gap-4">
        <label
          className="flex min-h-28 cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed border-[var(--border)] p-4 text-center text-sm hover:bg-[var(--panel-2)]"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            if (e.dataTransfer.files[0]) setFile(e.dataTransfer.files[0]);
          }}
        >
          {isVideo ? <FileVideo className="h-6 w-6" /> : <Upload className="h-6 w-6" />}
          {file ? (
            <span>
              <b>{file.name}</b> · {(file.size / 1048576).toFixed(1)} MB
            </span>
          ) : (
            <span className="muted">Drop a JPEG/PNG/WebP image or MP4/WebM/MOV/AVI/MKV video here, or click to choose</span>
          )}
          <input type="file" className="hidden" accept="image/jpeg,image/png,image/webp,video/*" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>

        <Tabs
          value={mode}
          onChange={setMode}
          tabs={[
            { id: "RECOGNITION_ONLY", label: "Recognition only" },
            { id: "OPERATIONAL", label: "Operational (affects visits)" },
          ]}
        />
        {mode === "OPERATIONAL" ? (
          <Notice tone="blue">The upload is processed as if seen by the selected detection point. Entry creates visits; bay points move vehicles through the wash — exactly like a live camera.</Notice>
        ) : (
          <p className="muted text-sm">Shows detections, plate readings and confidence. No visits or customers are changed.</p>
        )}
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label={mode === "OPERATIONAL" ? "Detection point (required)" : "Source (optional)"}>
            <Select value={sourceId} onChange={(e) => setSourceId(e.target.value)} required={mode === "OPERATIONAL"}>
              <option value="">{mode === "OPERATIONAL" ? "Choose…" : "None"}</option>
              {(mode === "OPERATIONAL" ? opSources : sources.data ?? []).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.code} – {s.name} ({label(s.role)})
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Captured at (IST)" hint="Defaults to upload time">
            <Input type="datetime-local" value={recordedAt} onChange={(e) => setRecordedAt(e.target.value)} />
          </Field>
          <Field label="Video frames / second" hint="Default from settings">
            <Input type="number" min={0.5} max={30} step={0.5} value={fps} onChange={(e) => setFps(e.target.value)} disabled={!isVideo} />
          </Field>
        </div>
        {progress != null && (
          <div className="h-2 overflow-hidden rounded bg-[var(--panel-2)]" aria-label="Upload progress">
            <div className="h-full bg-brand transition-all" style={{ width: `${progress}%` }} />
          </div>
        )}
        <ErrorBox error={up.error} />
        <div className="flex justify-end">
          <Button type="submit" variant="primary" size="lg" disabled={!file} loading={up.isPending}>
            Upload & process
          </Button>
        </div>
      </form>
    </Card>
  );
}

function ModelsCard() {
  const q = useQuery({ queryKey: ["models"], queryFn: () => api.get<ModelInfo>("/recognition/models") });
  return (
    <Card title={<span className="flex items-center gap-2"><Cpu className="h-4 w-4" /> Models</span>} actions={q.data && (q.data.recognition_enabled ? <Badge tone="green">AI enabled</Badge> : <Badge tone="red">AI switched off</Badge>)}>
      <ErrorBox error={q.error} />
      {q.isLoading && <Spinner />}
      <div className="flex flex-col gap-3">
        {q.data?.components.map((c) => (
          <div key={c.role} className="rounded-lg border border-[var(--border)] p-3 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium">{label(c.role)}</span>
              {c.loaded ? <Badge tone="green">loaded</Badge> : <Badge tone={c.error ? "red" : "gray"}>{c.error ? "failed" : "not loaded yet"}</Badge>}
            </div>
            <div className="muted mt-1 break-all text-xs">{c.name}</div>
            <div className="mt-1 text-xs">Licence: {c.licence}</div>
            <div className={`mt-1 flex items-center gap-1 text-xs ${c.commercial.startsWith("NOT") ? "font-semibold text-red-600" : "text-emerald-700 dark:text-emerald-400"}`}>
              {c.commercial.startsWith("NOT") && <ShieldAlert className="h-3 w-3" />} {c.commercial}
            </div>
            {c.error && <div className="mt-1 text-xs text-red-600">{c.error}</div>}
          </div>
        ))}
      </div>
    </Card>
  );
}

export function JobPage() {
  const { id } = useParams();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["job", Number(id)],
    queryFn: () => api.get<Job>(`/recognition/jobs/${id}`),
    refetchInterval: (query) => (query.state.data && ["QUEUED", "RUNNING"].includes(query.state.data.status) ? 2000 : false),
  });
  const cancel = useMutation({ mutationFn: () => api.post(`/recognition/jobs/${id}/cancel`), onSuccess: () => qc.invalidateQueries({ queryKey: ["job", Number(id)] }) });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const j = q.data!;
  const s = j.summary;
  const running = j.status === "QUEUED" || j.status === "RUNNING";
  return (
    <div className="flex flex-col gap-4">
      <Link to="/recognition" className="muted inline-flex items-center gap-1 text-sm hover:underline">
        <ArrowLeft className="h-4 w-4" /> AI recognition
      </Link>
      <PageHeader
        title={`Job #${j.id} – ${j.kind === "VIDEO_RECOGNITION" ? "video" : "image"}`}
        sub={`${j.mode === "OPERATIONAL" ? "Operational" : "Recognition only"} · created ${dateTime(j.created_at)}`}
        actions={
          <>
            <Badge tone={JOB_TONE[j.status]}>{j.status}</Badge>
            {running && (
              <Button variant="danger" onClick={() => cancel.mutate()} loading={cancel.isPending}>
                <Ban className="h-4 w-4" /> Cancel
              </Button>
            )}
          </>
        }
      />
      {running && (
        <Card>
          <div className="text-sm">
            {j.status === "QUEUED" ? "Waiting for a worker…" : `Processing… ${j.frames_processed}${j.frames_total ? ` / ${j.frames_total}` : ""} frame(s)`}
          </div>
          <div className="mt-2 h-2 overflow-hidden rounded bg-[var(--panel-2)]">
            <div className="h-full bg-brand transition-all" style={{ width: `${Math.round(j.progress * 100)}%` }} />
          </div>
        </Card>
      )}
      {j.error && <ErrorBox error={new Error(j.error)} />}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Original">
          <Media url={j.media_url} alt="original upload" video={j.kind === "VIDEO_RECOGNITION"} className="max-h-[28rem] w-full bg-black/5" />
        </Card>
        <Card title="Annotated by the models">
          {j.annotated_url ? (
            <Media url={j.annotated_url} alt="annotated result" video={j.kind === "VIDEO_RECOGNITION"} className="max-h-[28rem] w-full bg-black/5" />
          ) : (
            <Empty>{running ? "Available when processing finishes." : "Not available."}</Empty>
          )}
        </Card>
      </div>
      {s?.type === "image" && <ImageResults s={s} />}
      {s?.type === "video" && <VideoResults s={s} />}
      {!!j.events?.length && (
        <Card title="Recognition events produced" padded={false}>
          <Table head={["Track", "Plate read", "Confidence", "Support", "Result", "Visit"]}>
            {j.events.map((e) => (
              <tr key={e.id}>
                <td>{e.track_id ?? "—"}</td>
                <td>{e.plate_raw ? <CharConfidences text={e.plate_raw} probs={e.char_confidences} /> : <span className="muted">no plate</span>}</td>
                <td>
                  <Confidence value={e.ocr_confidence} />
                </td>
                <td>{e.support ?? "—"}</td>
                <td className="max-w-sm">
                  <EventStatusBadge status={e.processing_status} />
                  <div className="muted text-xs">{e.outcome}</div>
                </td>
                <td>{e.visit_id ? <Link className="underline" to={`/visits/${e.visit_id}`}>open</Link> : "—"}</td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
    </div>
  );
}

function Timings({ t }: { t: Record<string, number> }) {
  return (
    <div className="flex flex-wrap gap-2 text-xs">
      {Object.entries(t).map(([k, v]) => (
        <Badge key={k}>
          {label(k)}: {Math.round(v)} ms
        </Badge>
      ))}
    </div>
  );
}

function ImageResults({ s }: { s: any }) {
  const dets: Detection[] = s.detections ?? [];
  return (
    <Card title={`Detections (${s.vehicles} vehicle(s), ${s.plates} plate(s), ${s.plates_read} read, ${s.plates_accepted} auto-accepted)`} actions={s.timings_ms && <Timings t={s.timings_ms} />} padded={false}>
      {dets.length === 0 ? (
        <Empty>No vehicles or plates detected in this image.</Empty>
      ) : (
        <Table head={["#", "Vehicle", "Plate box", "Reading", "Engines", "Validation", "Decision", "Crop"]}>
          {dets.map((d, i) => (
            <tr key={i} className="align-top">
              <td>{i + 1}</td>
              <td className="whitespace-nowrap">
                {d.vehicle ? (
                  <>
                    {label(d.vehicle.type)} <span className="muted text-xs">({d.vehicle.class})</span>
                    <div className="text-xs">det {conf(d.vehicle.confidence)}</div>
                  </>
                ) : (
                  <span className="muted">—</span>
                )}
              </td>
              <td className="text-xs whitespace-nowrap">
                {d.plate ? (
                  <>
                    {d.plate.method === "full_frame" ? "whole image (no detector box)" : "detector"}
                    <div>conf {d.plate.confidence == null ? "n/a" : conf(d.plate.confidence)}</div>
                  </>
                ) : (
                  <span className="muted">no plate</span>
                )}
              </td>
              <td>
                {d.ocr ? (
                  <>
                    <CharConfidences text={d.ocr.raw} probs={d.ocr.char_confidences} />
                    <div className="text-xs">
                      <Confidence value={d.ocr.confidence} /> · {d.ocr.engine}
                      {d.ocr.lines > 1 ? ` · ${d.ocr.lines} lines` : ""}
                      {d.ocr.low_light_enhanced ? " · low-light enhanced" : ""}
                    </div>
                  </>
                ) : (
                  <span className="muted">not read</span>
                )}
              </td>
              <td className="text-xs">
                {d.ocr?.readings.map((r, k) => (
                  <div key={k} className="whitespace-nowrap">
                    {r.engine}: <span className="plate">{r.raw || "∅"}</span> ({conf(r.confidence)})
                  </div>
                ))}
              </td>
              <td className="text-xs">
                {d.plate_analysis ? (
                  <>
                    {d.plate_analysis.canonical ? <span className="plate">{d.plate_analysis.display}</span> : <span className="muted">no valid plate</span>}
                    <div>
                      {label(d.plate_analysis.format)}
                      {d.plate_analysis.is_ambiguous ? " · ambiguous" : ""}
                    </div>
                    {!!d.plate_analysis.issues.length && <div className="text-amber-700 dark:text-amber-400">{d.plate_analysis.issues.join("; ")}</div>}
                  </>
                ) : (
                  "—"
                )}
              </td>
              <td className="text-xs">
                {d.accepted ? <Badge tone="green">auto-accept</Badge> : <Badge tone="amber">needs staff</Badge>}
                {d.support != null && <div>support {d.support}</div>}
                {d.not_accepted_reason && <div className="muted">{d.not_accepted_reason}</div>}
                {d.event && (d.event.emitted ? <div>event: {d.event.status}</div> : <div className="muted">no event: {d.event.reason}</div>)}
              </td>
              <td>{d.plate_crop_media_id ? <Media url={`/api/v1/media/${d.plate_crop_media_id}`} alt="plate crop" className="h-10 w-28" /> : null}</td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}

function VideoResults({ s }: { s: any }) {
  const tracks: TrackEntry[] = s.tracks ?? [];
  const skipped: TrackEntry[] = s.tracks_skipped ?? [];
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <div className="panel p-3 text-sm">
          <div className="muted text-xs">Frames analysed</div>
          <div className="text-xl font-semibold">{s.frames_processed}</div>
          <div className="muted text-xs">at {s.sample_fps} fps of {s.duration_seconds?.toFixed?.(1) ?? "?"} s</div>
        </div>
        <div className="panel p-3 text-sm">
          <div className="muted text-xs">Vehicles tracked</div>
          <div className="text-xl font-semibold">{tracks.length}</div>
          <div className="muted text-xs">{skipped.length} ignored</div>
        </div>
        <div className="panel p-3 text-sm">
          <div className="muted text-xs">Processing speed</div>
          <div className="text-xl font-semibold">{s.stats?.processing_fps ?? "—"} fps</div>
          <div className="muted text-xs">{s.stats?.avg_ms_per_frame} ms / frame (CPU)</div>
        </div>
        <div className="panel p-3 text-sm">
          <div className="muted text-xs">OCR runs</div>
          <div className="text-xl font-semibold">{s.stats?.ocr_runs}</div>
          <div className="muted text-xs">{s.stats?.plate_detections} plate detections</div>
        </div>
      </div>
      <Card title="Tracked vehicles (one event per vehicle, not per frame)" padded={false}>
        <Table head={["Track", "Seen", "Type", "Chosen plate", "Confidence", "Agreement", "Support", "Alternatives", "Event"]} empty={!tracks.length}>
          {tracks.map((t) => (
            <tr key={t.track_id} className="align-top">
              <td>{t.track_id}</td>
              <td className="text-xs whitespace-nowrap">
                {t.first_t.toFixed(1)}–{t.last_t.toFixed(1)} s · {t.frames} fr
              </td>
              <td>{label(t.vehicle_type)}</td>
              <td>{t.plate ? <span className="plate">{t.plate}</span> : t.plate_raw ? <span className="muted">{t.plate_raw} (invalid)</span> : <span className="muted">none</span>}</td>
              <td>
                <Confidence value={t.ocr_confidence} />
              </td>
              <td>{t.agreement == null ? "—" : `${Math.round(t.agreement * 100)}%`}</td>
              <td>{t.support ?? "—"}</td>
              <td className="text-xs">
                {t.alternatives?.map((a) => (
                  <div key={a.plate}>
                    <span className="plate">{a.plate}</span> ×{a.votes}
                  </div>
                ))}
              </td>
              <td className="max-w-xs text-xs">
                {t.event ? (
                  <>
                    <EventStatusBadge status={t.event.status} /> <div className="muted">{t.event.outcome}</div>
                  </>
                ) : (
                  "—"
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      {!!skipped.length && (
        <Card title="Ignored tracks" padded={false}>
          <Table head={["Track", "Frames", "Type", "Plate read", "Why ignored"]}>
            {skipped.map((t) => (
              <tr key={t.track_id}>
                <td>{t.track_id}</td>
                <td>{t.frames}</td>
                <td>{label(t.vehicle_type)}</td>
                <td>{t.plate_raw ?? "—"}</td>
                <td className="muted text-xs">{t.reason}</td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
    </>
  );
}
