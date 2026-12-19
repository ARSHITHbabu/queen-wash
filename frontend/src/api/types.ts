/** Response shapes of the Queen Wash API (see backend/app/api). */

export type Role = "OWNER" | "COUNTER" | "BAY";
export type VisitStatus = "ARRIVED" | "WASH_STARTED" | "WASH_COMPLETED" | "READY_FOR_PICKUP" | "DELIVERED" | "CANCELLED";
export type Location = "WAITING_AREA" | "BAY_1" | "BAY_2" | "PICKUP_AREA" | "EXITED" | "UNKNOWN";
export const VEHICLE_TYPES = ["CAR", "BIKE", "AUTO", "VAN", "LORRY", "BUS", "OTHER"] as const;
export type VehicleType = (typeof VEHICLE_TYPES)[number];

export interface User {
  id: number;
  name: string;
  email: string | null;
  phone: string | null;
  role: Role;
  active: boolean;
  locked_until: string | null;
  last_login_at: string | null;
  must_change_password: boolean;
  created_at: string;
}

export interface Page<T> {
  items: T[];
  total: number;
}

export interface Visit {
  id: number;
  visit_no: string;
  vehicle_id: number | null;
  customer_id: number | null;
  plate_canonical: string | null;
  plate_display: string | null;
  vehicle_type: string | null;
  vehicle_type_status: "CONFIRMED" | "SUGGESTED" | "UNKNOWN";
  vehicle_type_source: "VEHICLE_RECORD" | "STAFF" | "AI" | null;
  vehicle_type_confirmed_by: number | null;
  vehicle_type_confirmed_at: string | null;
  ai_vehicle_class: string | null;
  ai_vehicle_type: string | null;
  ai_vehicle_confidence: number | null;
  bay1_entered_at: string | null;
  bay1_completed_at: string | null;
  bay2_completed_at: string | null;
  status: VisitStatus;
  location: Location;
  status_changed_at: string;
  location_changed_at: string;
  arrived_at: string | null;
  wash_started_at: string | null;
  bay2_entered_at: string | null;
  wash_completed_at: string | null;
  ready_at: string | null;
  delivered_at: string | null;
  cancelled_at: string | null;
  exited_at: string | null;
  cancel_reason: string | null;
  ready_due_at: string | null;
  needs_review: boolean;
  flags: string[];
  created_via: string;
  origin: string;
  notes: string | null;
  version: number;
  merged_into_visit_id: number | null;
  customer: { id: number; name: string | null; phone: string | null; whatsapp_consent: boolean } | null;
  vehicle: { id: number; make: string | null; model: string | null; colour: string | null } | null;
  bill: { id: number; bill_no: string; status: string; total_paise: number } | null;
  entry_source_code: string | null;
  snapshot_url: string | null;
  plate_crop_url: string | null;
  created_at: string;
}

export interface TimelineItem {
  kind: "status" | "location" | "bill" | "notification";
  at: string;
  recorded_at?: string;
  from?: string | null;
  to: string;
  source?: string;
  origin?: string;
  is_override?: boolean;
  is_backfill?: boolean;
  user?: string | null;
  reason?: string | null;
}

export interface VisitDetail extends Visit {
  timeline: TimelineItem[];
}

export interface RecognitionEvent {
  id: number;
  event_uid: string;
  source_id: number | null;
  source_role: string;
  event_type: string;
  method: string;
  origin: string;
  mode: string;
  plate_raw: string | null;
  plate_canonical: string | null;
  plate_display: string | null;
  plate_valid: boolean | null;
  plate_ambiguous: boolean | null;
  plate_issues: string[] | null;
  vehicle_type: string | null;
  detection_confidence: number | null;
  plate_detection_confidence: number | null;
  ocr_confidence: number | null;
  char_confidences: number[] | null;
  observations: number;
  agreement: number | null;
  support: number | null;
  alternatives: { plate: string; votes: number; mean_confidence: number }[] | null;
  track_id: string | null;
  captured_at: string;
  received_at: string;
  processing_status: string;
  outcome: string | null;
  visit_id: number | null;
  job_id: number | null;
  engine: Record<string, unknown> | null;
  snapshot_url: string | null;
  plate_crop_url: string | null;
}

export interface Suggestion {
  type: "open_visit" | "registered" | "format_fix" | "merge";
  plate?: string;
  visit_id?: number;
  visit_no?: string;
  vehicle_id?: number;
  registered?: boolean;
  reason: string;
}

export interface ReviewItem {
  id: number;
  kind: string;
  status: string;
  priority: number;
  visit_id: number | null;
  recognition_event_id: number | null;
  related_visit_id: number | null;
  summary: string;
  suggestions: Suggestion[] | null;
  details: Record<string, any> | null;
  resolution: string | null;
  resolved_at: string | null;
  created_at: string;
  event: RecognitionEvent | null;
  visit: Visit | null;
  related_visit: Visit | null;
}

export interface Detection {
  track_id: string | null;
  vehicle: { type: string; class: string; confidence: number; box: number[] } | null;
  plate: { box: number[]; confidence: number | null; method: string } | null;
  in_roi: boolean;
  ocr: {
    raw: string;
    confidence: number;
    engine: string;
    char_confidences: number[];
    lines: number;
    low_light_enhanced: boolean;
    readings: { raw: string; confidence: number; engine: string }[];
  } | null;
  plate_analysis: { canonical: string | null; display: string | null; format: string; is_valid: boolean; is_ambiguous: boolean; issues: string[] } | null;
  plate_colour: string | null;
  support: number | null;
  accepted: boolean;
  not_accepted_reason: string | null;
  plate_crop_media_id?: number | null;
  event?: { emitted: boolean; reason?: string; status?: string; outcome?: string; visit_id?: number | null };
}

export interface TrackEntry {
  track_id: string;
  frames: number;
  first_t: number;
  last_t: number;
  vehicle_type: string | null;
  plate_raw: string | null;
  plate: string | null;
  ocr_confidence: number | null;
  agreement: number | null;
  support: number | null;
  observations: number;
  alternatives: { plate: string; votes: number; mean_confidence: number }[];
  crossed_line: boolean;
  direction: string | null;
  reason?: string;
  event?: { status: string; outcome: string; visit_id: number | null; plate: string | null };
}

export interface Job {
  id: number;
  kind: "IMAGE_RECOGNITION" | "VIDEO_RECOGNITION";
  mode: "RECOGNITION_ONLY" | "OPERATIONAL";
  status: "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED" | "CANCELLED";
  source_id: number | null;
  media_id: number | null;
  annotated_media_id: number | null;
  progress: number;
  frames_total: number | null;
  frames_processed: number;
  summary: any;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  media_url: string | null;
  annotated_url: string | null;
  events?: RecognitionEvent[];
  frame_read_count?: number;
}

export interface Source {
  id: number;
  code: string;
  name: string;
  role: string;
  kind: string;
  enabled: boolean;
  status: string;
  status_message: string | null;
  device_index: number | null;
  roi: number[][] | null;
  trigger_line: Record<string, any> | null;
  dedup_window_seconds: number | null;
  min_confidence: number | null;
  sample_fps: number | null;
  last_seen_at: string | null;
  last_event_at: string | null;
  notes: string | null;
  stream_url_masked: string | null;
  has_api_key: boolean;
  event_count: number;
  latest_event: RecognitionEvent | null;
  stream: { running: boolean; frames: number; events: number; last_error: string | null; uptime_seconds: number } | null;
  api_key?: string | null;
}

export interface Customer {
  id: number;
  name: string | null;
  phone: string | null;
  whatsapp_consent: boolean;
  consent_at: string | null;
  opted_out_at: string | null;
  notes: string | null;
  anonymised: boolean;
  created_at: string;
  visit_count?: number;
  last_visit_at?: string | null;
  vehicle_count?: number;
  plates?: string[];
}

export interface Vehicle {
  id: number;
  customer_id: number | null;
  plate_canonical: string;
  plate_display: string;
  plate_format: string;
  vehicle_type: string;
  make: string | null;
  model: string | null;
  colour: string | null;
  plate_colour: string | null;
  notes: string | null;
  customer?: { id: number; name: string | null; phone: string | null };
  created_at: string;
}

export interface BillLine {
  id?: number;
  kind: string;
  description: string;
  quantity: number;
  unit_paise: number;
  from_price_list?: boolean | null;
  amount_paise?: number;
  note?: string | null;
}

export interface Bill {
  id: number;
  visit_id: number;
  bill_no: string;
  financial_year: string;
  sequence: number;
  status: "UNPAID" | "PAID" | "CANCELLED";
  subtotal_paise: number;
  tax_rate_bp: number;
  tax_paise: number;
  total_paise: number;
  gst_enabled: boolean;
  gstin: string | null;
  sac_code: string | null;
  payment_mode: string | null;
  paid_at: string | null;
  plate_snapshot: string | null;
  vehicle_type_snapshot: string | null;
  customer_name_snapshot: string | null;
  customer_id: number | null;
  notes: string | null;
  cancelled_reason: string | null;
  cancelled_at?: string | null;
  created_at: string;
  lines?: BillLine[];
}

export interface Notification {
  id: number;
  visit_id: number | null;
  customer_id: number | null;
  bill_id: number | null;
  template_code: string;
  language: string;
  to_phone: string | null;
  rendered_body: string;
  provider: string;
  is_simulated: boolean;
  provider_message_id: string | null;
  status: string;
  delivery_label: string;
  error: string | null;
  attempts: number;
  max_attempts: number;
  next_attempt_at: string | null;
  queued_at: string;
  sent_at: string | null;
  delivered_at: string | null;
  read_at: string | null;
  failed_at: string | null;
  created_at: string;
}

export interface Alert {
  id: number;
  kind: string;
  severity: string;
  status: string;
  message: string;
  entity: string | null;
  entity_id: string | null;
  created_at: string;
}

export interface Stat {
  avg: number | null;
  median: number | null;
  n: number;
}
