export type Role = "ADMIN" | "OFFICER" | "OWNER";
export type FineStatus = "ISSUED" | "DISPUTED" | "PAID" | "CANCELLED";
export type PaymentStatus = "PENDING" | "SUCCESSFUL" | "FAILED" | "REFUNDED";
export type ReviewStatus = "PENDING" | "APPROVED" | "REJECTED";
export type Identification = "REGISTERED" | "UNREGISTERED" | "UNKNOWN" | "SUSPICIOUS";
export type AppealStatus = "OPEN" | "ACCEPTED" | "REJECTED";
export type JobStatus = "QUEUED" | "PROCESSING" | "COMPLETED" | "FAILED";
export type ClaimStatus = "PENDING" | "VERIFIED" | "REJECTED" | "ENDED";

export interface Page<T> {
  items: T[];
  total: number;
}

export interface User {
  id: number;
  email: string;
  full_name: string;
  phone: string | null;
  role: Role;
  is_active: boolean;
  created_at: string;
}

export interface Session {
  access_token: string;
  expires_in: number;
  user: User;
}

export interface Vehicle {
  id: number;
  registration_number: string;
  vehicle_type: string;
  registration_status: "REGISTERED" | "UNREGISTERED";
}

export interface Person {
  id: number;
  full_name: string;
  email: string;
}

export interface Claim {
  id: number;
  status: ClaimStatus;
  created_at: string;
  vehicle: Vehicle;
  user: Person;
}

export interface Zone {
  id: number;
  name: string;
  speed_limit_kmh: number;
}

export interface Camera {
  id: number;
  code: string;
  location: string;
  latitude: number | null;
  longitude: number | null;
  is_active: boolean;
  road_zone: Zone;
  scene: Record<string, unknown>;
}

export interface CameraBrief {
  id: number;
  code: string;
  location: string;
}

export interface Job {
  id: number;
  camera: CameraBrief;
  status: JobStatus;
  progress: number;
  recorded_at: string;
  created_at: string;
  finished_at: string | null;
  error: string | null;
  summary: {
    vehicles: Record<string, number>;
    violations: number;
    frames_processed: number;
    video_seconds: number;
    processing_seconds: number;
    modules: Record<string, string>;
    models: { detector: string };
  } | null;
}

export interface ViolationType {
  id: number;
  code: string;
  name: string;
  is_enabled: boolean;
}

export interface Violation {
  id: number;
  violation_type: ViolationType;
  camera: CameraBrief;
  vehicle: Vehicle | null;
  detected_at: string;
  location: string;
  detected_vehicle_type: string;
  confidence_score: number;
  plate_text: string | null;
  plate_confidence: number | null;
  identification_status: Identification;
  review_status: ReviewStatus;
}

export interface EvidenceItem {
  id: number;
  kind: "FRAME" | "ANNOTATED" | "VEHICLE" | "PLATE" | "CLIP";
  media_type: string;
  size_bytes: number;
  frame_seconds: number;
  file_hash: string;
  purged_at: string | null;
}

export interface ViolationDetail extends Violation {
  job_id: number;
  identification_note: string | null;
  measurements: Record<string, number>;
  model_info: { detector?: string; engine?: string };
  reviewed_at: string | null;
  review_note: string | null;
  evidence: EvidenceItem[];
}

export interface Payment {
  id: number;
  fine_id: number;
  transaction_reference: string;
  method: "ONLINE" | "OFFLINE";
  amount: string;
  status: PaymentStatus;
  created_at: string;
  completed_at: string | null;
}

export interface Fine {
  id: number;
  reference: string;
  amount: string;
  issued_at: string;
  due_date: string;
  status: FineStatus;
  owner: Person;
  violation: {
    id: number;
    violation_type: ViolationType;
    vehicle: Vehicle | null;
    detected_at: string;
    location: string;
  };
}

export interface AppealBrief {
  id: number;
  reason: string;
  status: AppealStatus;
  decision_note: string | null;
  created_at: string;
}

export interface Appeal extends AppealBrief {
  decided_at: string | null;
  fine: Fine;
}

export interface FineDetail extends Fine {
  payments: Payment[];
  appeal: AppealBrief | null;
}

export interface FineRule {
  id: number;
  violation_type: ViolationType;
  min_excess_kmh: number;
  amount: string;
  is_active: boolean;
}

export interface AppNotification {
  id: number;
  fine_id: number | null;
  title: string;
  body: string;
  read_at: string | null;
  created_at: string;
}

export interface AuditEntry {
  sequence: number;
  actor_id: number | null;
  action: string;
  entity: string;
  entity_id: number | null;
  details: string;
  created_at: string;
}

export interface Summary {
  violations_total: number;
  reviews: Partial<Record<ReviewStatus, number>>;
  identification: Partial<Record<Identification, number>>;
  fines: Partial<Record<FineStatus, number>>;
  amount_paid: string;
  amount_outstanding: string;
  open_appeals: number;
  active_jobs: number;
  by_type: { code: string; name: string; count: number }[];
  by_camera: { code: string; location: string; is_active: boolean; violations: number }[];
  by_day: { day: string; count: number }[];
}
