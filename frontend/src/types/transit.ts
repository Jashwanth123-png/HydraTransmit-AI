export type Language = "en" | "te" | "hi";
export type TransitMode = "metro" | "bus" | "mmts" | "train" | "walk";

export interface StopSummary {
  stop_id: string;
  name: string;
  name_te: string;
  name_hi: string;
  lat: number;
  lng: number;
  modes: string[];
  landmark: string;
  is_interchange: boolean;
}

export interface PlannerPreferences {
  allowed_modes: TransitMode[];
  max_budget: number | null;
  less_walking: boolean;
  max_transfers: number | null;
  closed_route_ids: string[];
  closed_modes: TransitMode[];
  use_smart_card: boolean;
}

export interface LegSegment {
  leg_index: number;
  mode: TransitMode;
  route_id: string | null;
  route_name: string;
  route_name_te: string;
  route_name_hi: string;
  line_code: string;
  color: string;
  from_stop: StopSummary;
  to_stop: StopSummary;
  intermediate_stops: StopSummary[];
  stop_count: number;
  ride_mins: number;
  wait_mins: number;
  walk_mins: number;
  distance_m: number;
  fare_inr: number;
  fare_note: string;
  is_transfer_walk: boolean;
  is_paid_area_interchange: boolean;
  instruction_en: string;
  instruction_te: string;
  instruction_hi: string;
}

export interface PickSummary {
  pick_type: "fastest" | "cheapest" | "fewest_transfers" | "balanced";
  option_id: string;
  label_en: string;
  label_te: string;
  label_hi: string;
  why_en: string;
  why_te: string;
  why_hi: string;
}

export interface RouteOption {
  option_id: string;
  legs: LegSegment[];
  total_time_mins: number;
  total_ride_mins: number;
  total_wait_mins: number;
  total_walk_mins: number;
  total_fare_inr: number;
  transfers: number;
  modes_used: string[];
  route_ids_used: string[];
  stop_ids_used: string[];
  boarding_stop: StopSummary;
  interchange_stops: StopSummary[];
  destination_stop: StopSummary;
  picks: string[];
  matches_preferences: boolean;
  violated_constraints: string[];
  source_record_ids: string[];
}

export interface PlanResult {
  status: "ok" | "fallback_ok" | "same_stop" | "unknown_stop" | "no_route";
  city_id: string;
  data_disclaimer: string;
  origin: StopSummary | null;
  destination: StopSummary | null;
  options: RouteOption[];
  picks: Record<string, PickSummary>;
  preferred_unavailable: boolean;
  unavailable_reason: Record<string, string> | null;
  message: Record<string, string>;
  suggestions: Record<string, StopSummary[]>;
  source_record_ids: Record<string, string[]>;
}

export interface RouteMeta {
  route_id: string;
  name: string;
  name_te: string;
  name_hi: string;
  mode: TransitMode;
  line_code: string;
  color: string;
  active: boolean;
  stop_count: number;
}

export interface HealthResponse {
  status: string;
  service: string;
  db_connected: boolean;
  city: string;
  data_disclaimer: string;
  environment: string;
  timestamp: string;
}

export interface TicketingDoc {
  ticket_info_id: string;
  mode: string;
  title: string;
  title_te?: string;
  title_hi?: string;
  summary: string;
  summary_te?: string;
  summary_hi?: string;
  steps: string[];
  steps_te?: string[];
  steps_hi?: string[];
  channels: string[];
  tips: string[];
}

export interface TrustTraceItem {
  tool: string;
  args: Record<string, unknown>;
  latency_ms: number;
  record_ids: string[];
  collections: string[];
  status: string;
}

export interface SavedJourney {
  journey_id: string;
  from_stop_id: string;
  from_name: string;
  to_stop_id: string;
  to_name: string;
  preferences: PlannerPreferences;
  selected_route: RouteOption;
  label: string;
  departure_at?: string | null;
  auto_remind?: boolean;
  remind_10m_enabled?: boolean;
  created_at: string;
}

export interface ChecklistItem {
  item_id: string;
  text: string;
  done: boolean;
  category: string;
}

export interface TravelChecklist {
  checklist_id: string;
  title: string;
  journey_id?: string | null;
  items: ChecklistItem[];
  updated_at: string;
}

export interface TravelReminder {
  reminder_id: string;
  title: string;
  notes?: string;
  remind_at: string;
  departure_at?: string | null;
  offset_mins?: number | null;
  kind?: "manual" | "auto_30m" | "auto_10m";
  status?: "scheduled" | "sent" | "completed" | "cancelled" | "expired";
  sent_at?: string | null;
  completed: boolean;
  journey_id?: string | null;
  created_at: string;
}

export interface FeedbackDoc {
  feedback_id: string;
  target_type: "route" | "stop" | "ticketing" | "app" | "other";
  target_id?: string | null;
  rating: number;
  comment: string;
  status: "open" | "reviewed" | "resolved";
  created_at: string;
}

export interface UserProfile {
  user_id: string;
  name: string;
  email: string;
  preferred_language: Language;
  email_verified?: boolean;
  email_notifications_enabled?: boolean;
  created_at: string;
}

export interface NotificationDoc {
  notification_id: string;
  user_id: string;
  type: "reminder" | "disruption" | "system";
  title: string;
  message: string;
  read: boolean;
  journey_id?: string | null;
  disruption_id?: string | null;
  reminder_id?: string | null;
  alternative_route?: RouteOption | null;
  extra_time_mins?: number | null;
  extra_fare_inr?: number | null;
  email_sent?: boolean;
  created_at: string;
  read_at?: string | null;
}

export interface DisruptionDoc {
  disruption_id: string;
  title: string;
  description: string;
  source_type: "admin_notice" | "verified_feed" | "simulated";
  severity: "low" | "medium" | "high" | "critical";
  affected_modes: TransitMode[];
  affected_route_ids: string[];
  affected_stop_ids: string[];
  expected_impact?: string | null;
  active: boolean;
  created_at: string;
  updated_at?: string;
}


