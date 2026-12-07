// Types mirror backend/app/schemas.py (PRD 9).
export type StepStatus = "ok" | "weak" | "failing" | "not_reached" | "insufficient";
export type CarStatus = "late" | "at_risk" | "on_track" | "sold" | "unknown";
export type ConfidenceLabel = "High" | "Medium" | "Low";

export interface Step {
  n: number;
  question: string;
  status: StepStatus;
  value?: number | null;
  peer?: number | null;
  unit?: string | null;
  ratio?: number | null;
  p_value?: number | null;
  data_sufficiency?: number | null;
  reason?: string | null;
  live?: boolean;
}

export interface SecondaryItem { step: number; text: string; status?: string; extra_days?: number; cost?: number }

export interface Diagnosis {
  stock_id: string;
  car: { year: number; make: string; model: string; trim?: string; mileage: number; price: number; vin?: string; body?: string; colour?: string; drivetrain?: string };
  status: CarStatus;
  age_days: number;
  expected_days: number | null;
  extra_days: number;
  cost_of_extra_days: number;
  timeline: {
    acquired_on: string; listed_on: string | null; sold_on: string | null; repair_days: number | null; photo_days: number | null;
    time_to_live: number | null; peer_time_to_live: number | null; peer_repair_days: number | null; peer_photo_days: number | null;
    live_days: number; days_in_prep: number | null; in_recon: boolean;
  };
  steps: Step[];
  verdict: { main_step: number | null; label: string | null; text: string; secondary: SecondaryItem[] };
  confidence: { label: ConfidenceLabel; score: number; parts: Record<string, number> };
  evidence: {
    listing_completeness: { status: string; score: number | null; words: number; peer_words: number | null; missing_features: string[]; features_listed: string[]; features_total: number; reason: string };
    photo_quality: { status: string; count: number; peer_count: number | null; missing_angles: string[]; blurry: number; dark: number; main_photo_ok: boolean; main_photo_note: string; reason: string };
    price_position: { status: string; pct_vs_peers: number | null; peer_n: number; note: string; reason: string; supply_n?: number; high_supply?: boolean };
    timing: { status: string; reason: string; repair_days: number | null; peer_repair_days: number | null; photo_days: number | null; peer_photo_days: number | null; time_to_live: number | null; peer_time_to_live: number | null };
  };
  peer_group: { level: number | null; n: number | null; market_level: number | null; market_n: number | null; words_n: number | null };
  simulated_fields: string[];
  pinned_fields: string[];
  computed_at: string;
}

export interface Photo { photo_id: string; position: number; angle: string; caption?: string; blur?: string; lighting?: string; is_active: boolean; path?: string | null; sim_flag: boolean }

export interface Followup { available: boolean; days: number; label: string; before?: Funnel; after?: Funnel; note?: string; faults_switched_off?: string[] }
export interface Funnel { srp: number; vdp: number; leads: number; test_drives: number }

export interface Fix {
  fix_id: string; stock_id: string; type: string; title: string; team: string; draft_text: string; original_text?: string;
  source: string; status: "proposed" | "approved" | "edited" | "dismissed"; decided_at?: string | null; created_at?: string;
  details: { tag?: string; step?: number; shots?: { angle: string; reason: string; tip: string }[]; missing_features?: string[]; features_used?: string[]; [k: string]: unknown };
  followup?: Followup | null;
}

export interface CarDetail {
  stock_id: string;
  is_hero: boolean;
  listing: {
    description: string | null; original_description: string | null; price: number; original_price: number;
    listed_on: string | null; original_listed_on: string | null; acquired_on: string; options: string[]; features: string[];
    feature_synonyms: Record<string, string[]>; photos: Photo[];
  };
  diagnosis: Diagnosis;
  fixes: Fix[];
  edited: boolean;
  edits: { field: string; old_value: string | null; new_value: string | null; created_at: string }[];
  vin_decode: { available?: boolean; source?: string; fields?: Record<string, string> };
  provenance: { real: string[]; simulated: string[]; source?: string; region?: string; dealer?: string };
  simulated_fields: string[];
}

export interface CarListItem {
  stock_id: string; year: number; make: string; model: string; trim?: string; body?: string; colour?: string; price: number;
  is_hero: boolean; status: CarStatus; age_days: number; expected_days: number | null; extra_days: number; cost_of_extra_days: number;
  main_step: number | null; main_step_question: string | null; verdict_label: string | null; confidence_label: ConfidenceLabel;
  confidence_score: number; secondary_steps: number[]; age_band: string; vin?: string | null; headline?: string | null;
}

export interface CarList { total: number; limit: number; offset: number; items: CarListItem[]; simulated_fields: string[] }

export interface Summary {
  as_of: string; cars_on_lot: number; late_count: number; at_risk_count: number; total_extra_days: number;
  total_cost_of_extra_days: number; holding_cost_per_day: number; caught_by_day_15: number; late_cars_checked: number;
  early_catch_rate: number | null; early_catch_rate_flat_rule: number | null; not_enough_evidence_count: number; simulated_fields: string[];
}

export interface LotItem { stock_id: string; status: CarStatus; body?: string; colour?: string; is_hero: boolean; main_step: number | null }

export interface DiffItem { kind: string; key: string; text: string }
export interface EditResponse { before: Diagnosis; after: Diagnosis; diff: DiffItem[]; changed_fields: string[] }
export interface EditBody { photos_active?: string[]; description?: string; price?: number; listed_on?: string }
export interface PeerPrices { stock_id: string; car_price: number; prices: number[]; n: number; median: number | null; level: number | null; pct_vs_peers: number | null; note: string }
export interface AskResponse { answer: string; cited_fields: string[]; source: string; refused_price?: boolean }
export interface Health { status: string; version: string; data_as_of: string; data_source?: string; llm_configured: boolean; llm_model: string; cars: number }
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Evaluation = Record<string, any>;
