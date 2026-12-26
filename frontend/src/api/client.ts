import type {
  ChecklistItem,
  DisruptionDoc,
  FeedbackDoc,
  HealthResponse,
  Language,
  NotificationDoc,
  PlanResult,
  PlannerPreferences,
  RouteMeta,
  SavedJourney,
  StopSummary,
  TicketingDoc,
  TravelChecklist,
  TravelReminder,
  TrustTraceItem,
  UserProfile,
} from "../types/transit";
import { getAnonUserId } from "../utils/anonId";

export const USER_TOKEN_KEY = "hydratransit_user_token";
export const USER_PROFILE_KEY = "hydratransit_user_profile";
const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim().replace(/\/+$/, "") ?? "";

export function getStoredUserToken(): string | null {
  try {
    return sessionStorage.getItem(USER_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setStoredUserSession(token: string, user: UserProfile): void {
  try {
    sessionStorage.setItem(USER_TOKEN_KEY, token);
    sessionStorage.setItem(USER_PROFILE_KEY, JSON.stringify(user));
  } catch {
    // Ignore storage errors
  }
}

export function clearStoredUserSession(): void {
  try {
    sessionStorage.removeItem(USER_TOKEN_KEY);
    sessionStorage.removeItem(USER_PROFILE_KEY);
    localStorage.removeItem(USER_TOKEN_KEY);
    localStorage.removeItem(USER_PROFILE_KEY);
  } catch {
    // Ignore storage errors
  }
}

export function getStoredUserProfile(): UserProfile | null {
  try {
    const raw = sessionStorage.getItem(USER_PROFILE_KEY);
    return raw ? (JSON.parse(raw) as UserProfile) : null;
  } catch {
    return null;
  }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers || {});
  if (!headers.has("Content-Type") && init?.body) {
    headers.set("Content-Type", "application/json");
  }
  headers.set("X-Anon-Id", getAnonUserId());

  if (!headers.has("Authorization") && !path.startsWith("/api/admin")) {
    const userToken = getStoredUserToken();
    if (userToken) {
      headers.set("Authorization", `Bearer ${userToken}`);
    }
  }

  const url = path.startsWith("http") ? path : `${API_BASE_URL}${path}`;
  const res = await fetch(url, { ...init, headers });
  if (!res.ok) {
    const errBody = await res.json().catch(() => ({}));
    throw new Error(errBody.detail || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export interface DashboardData {
  network: {
    stops_total: number;
    hyderabad_stops: number;
    india_stops: number;
    interchange_hubs: number;
    routes_total: number;
    active_routes: number;
    closed_routes: number;
    mode_counts: Record<string, number>;
    ticketing_guides: number;
    total_feedback: number;
  };
  user_stats: {
    journeys: number;
    checklists: number;
    reminders: number;
  };
  recent_journeys: SavedJourney[];
  upcoming_reminders: TravelReminder[];
  notifications?: NotificationDoc[];
  unread_notifications?: number;
  active_disruptions?: DisruptionDoc[];
  eval_summary: {
    overall_accuracy_pct: number;
    zero_hallucination_passed: number;
    total_queries: number;
    by_language?: Record<string, { total: number; passed: number; accuracy_pct: number }>;
  };
  system?: {
    db_connected: boolean;
    ai_configured: boolean;
    gemini_model: string;
    environment: string;
  };
  data_disclaimer: string;
}

export const transitApi = {
  health: () => apiFetch<HealthResponse>("/api/health"),
  dashboard: () => apiFetch<DashboardData>("/api/dashboard"),
  meta: () =>
    apiFetch<{
      city: Record<string, unknown>;
      stops_count: number;
      routes: RouteMeta[];
      data_disclaimer: string;
    }>("/api/meta"),
  registerUser: (payload: {
    name: string;
    email: string;
    password: string;
    confirm_password?: string;
    preferred_language: Language;
    migrate_anon_id?: string;
  }) =>
    apiFetch<{
      requires_verification: boolean;
      email: string;
      expires_in_seconds: number;
      resend_cooldown_seconds: number;
      message: string;
    }>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  verifyOtp: (payload: { email: string; otp: string; migrate_anon_id?: string }) =>
    apiFetch<{ verified: boolean; access_token: string; user: UserProfile }>("/api/auth/verify-otp", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  resendOtp: (email: string) =>
    apiFetch<{ sent: boolean; message: string; resend_cooldown_seconds: number }>("/api/auth/resend-otp", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  loginUser: (payload: { email: string; password: string }) =>
    apiFetch<{ access_token: string; user: UserProfile }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getCurrentUser: () => apiFetch<{ user: UserProfile }>("/api/auth/me"),
  updateProfile: (payload: {
    name?: string;
    email?: string;
    preferred_language?: Language;
    email_notifications_enabled?: boolean;
    current_password?: string;
    new_password?: string;
  }) =>
    apiFetch<{ access_token: string; user: UserProfile }>("/api/auth/me", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  searchStops: (q = "", mode?: string, signal?: AbortSignal) => {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (mode) params.set("mode", mode);
    params.set("limit", "150");
    return apiFetch<{ stops: StopSummary[]; count: number; data_disclaimer: string }>(
      `/api/stops?${params.toString()}`,
      { signal }
    );
  },
  nearbyStops: (lat: number, lng: number, radiusM = 2000000) =>
    apiFetch<{
      stops: Array<StopSummary & { distance_km?: number }>;
      count: number;
      snapped_fallback?: boolean;
    }>(
      `/api/stops/nearby?lat=${lat}&lng=${lng}&radius_m=${radiusM}&limit=5`
    ),
  plan: (fromStop: string, toStop: string, preferences: PlannerPreferences) =>
    apiFetch<PlanResult>("/api/plan", {
      method: "POST",
      body: JSON.stringify({ from_stop: fromStop, to_stop: toStop, preferences }),
    }),
  ticketing: (mode?: string) =>
    apiFetch<{ ticketing: TicketingDoc[]; count: number; data_disclaimer: string }>(
      mode ? `/api/ticketing?mode=${encodeURIComponent(mode)}` : "/api/ticketing"
    ),
  chat: (message: string, language: Language, sessionId: string) =>
    apiFetch<{
      reply: string;
      language: Language;
      plan: PlanResult | null;
      focus_option_id?: string | null;
      trust_trace: TrustTraceItem[];
      engine: string;
      session_context: Record<string, unknown>;
      data_disclaimer: string;
    }>("/api/chat", {
      method: "POST",
      body: JSON.stringify({ message, language, session_id: sessionId }),
    }),
  listJourneys: () => apiFetch<{ journeys: SavedJourney[]; count: number }>("/api/journeys"),
  saveJourney: (payload: {
    from_stop_id: string;
    from_name: string;
    to_stop_id: string;
    to_name: string;
    preferences: PlannerPreferences;
    selected_route: unknown;
    label?: string;
    departure_at?: string | null;
    auto_remind?: boolean;
    remind_10m_enabled?: boolean;
  }) =>
    apiFetch<{ journey: SavedJourney; scheduled_reminders?: TravelReminder[] }>("/api/journeys", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteJourney: (journeyId: string) =>
    apiFetch<{ deleted: boolean }>(`/api/journeys/${encodeURIComponent(journeyId)}`, {
      method: "DELETE",
    }),
  listChecklists: () => apiFetch<{ checklists: TravelChecklist[]; count: number }>("/api/checklists"),
  createChecklist: (title: string, items: Partial<ChecklistItem>[], journeyId?: string) =>
    apiFetch<{ checklist: TravelChecklist }>("/api/checklists", {
      method: "POST",
      body: JSON.stringify({ title, items, journey_id: journeyId ?? null }),
    }),
  updateChecklist: (checklistId: string, items: ChecklistItem[]) =>
    apiFetch<{ checklist: TravelChecklist }>(`/api/checklists/${encodeURIComponent(checklistId)}`, {
      method: "PATCH",
      body: JSON.stringify({ items }),
    }),
  deleteChecklist: (checklistId: string) =>
    apiFetch<{ deleted: boolean }>(`/api/checklists/${encodeURIComponent(checklistId)}`, {
      method: "DELETE",
    }),
  listReminders: () => apiFetch<{ reminders: TravelReminder[]; count: number }>("/api/reminders"),
  createReminder: (title: string, remindAt: string, notes = "") =>
    apiFetch<{ reminder: TravelReminder }>("/api/reminders", {
      method: "POST",
      body: JSON.stringify({ title, remind_at: remindAt, notes }),
    }),
  toggleReminder: (reminderId: string, completed: boolean) =>
    apiFetch<{ reminder: TravelReminder }>(`/api/reminders/${encodeURIComponent(reminderId)}`, {
      method: "PATCH",
      body: JSON.stringify({ completed }),
    }),
  updateReminder: (
    reminderId: string,
    payload: {
      completed?: boolean;
      title?: string;
      remind_at?: string;
      status?: "scheduled" | "sent" | "completed" | "cancelled" | "expired";
    }
  ) =>
    apiFetch<{ reminder: TravelReminder }>(`/api/reminders/${encodeURIComponent(reminderId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  listNotifications: () =>
    apiFetch<{ notifications: NotificationDoc[]; count: number; unread_count: number }>("/api/notifications"),
  markNotificationRead: (notificationId: string) =>
    apiFetch<{ notification: NotificationDoc }>(
      `/api/notifications/${encodeURIComponent(notificationId)}/read`,
      { method: "PATCH" }
    ),
  markAllNotificationsRead: () =>
    apiFetch<{ updated: number }>("/api/notifications/read-all", { method: "POST" }),
  deleteNotification: (notificationId: string) =>
    apiFetch<{ deleted: boolean }>(`/api/notifications/${encodeURIComponent(notificationId)}`, {
      method: "DELETE",
    }),
  listDisruptions: () => apiFetch<{ disruptions: DisruptionDoc[]; count: number }>("/api/disruptions"),
  deleteReminder: (reminderId: string) =>
    apiFetch<{ deleted: boolean }>(`/api/reminders/${encodeURIComponent(reminderId)}`, {
      method: "DELETE",
    }),
  submitFeedback: (payload: {
    target_type: "route" | "stop" | "ticketing" | "app" | "other";
    target_id?: string | null;
    rating: number;
    comment: string;
  }) =>
    apiFetch<{ feedback: FeedbackDoc }>("/api/feedback", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listMyFeedback: () => apiFetch<{ feedback: FeedbackDoc[]; count: number }>("/api/feedback/mine"),
  adminLogin: (password: string, identifier?: string) =>
    apiFetch<{
      access_token: string;
      expires_at: number;
      admin?: { admin_id: string; name: string; username?: string; email: string; is_env_admin: boolean };
    }>("/api/admin/login", {
      method: "POST",
      body: JSON.stringify(
        identifier
          ? identifier.includes("@")
            ? { email: identifier, password }
            : { username: identifier, password }
          : { password }
      ),
    }),
  adminGetProfile: (token: string) =>
    apiFetch<{ admin: { admin_id: string; name: string; username?: string; email: string; is_env_admin: boolean } }>(
      "/api/admin/profile",
      { headers: { Authorization: `Bearer ${token}` } }
    ),
  adminUpdateProfile: (
    token: string,
    payload: { name?: string; username?: string; email?: string; current_password?: string; new_password?: string }
  ) =>
    apiFetch<{
      access_token: string;
      expires_at: number;
      admin: { admin_id: string; name: string; username?: string; email: string; is_env_admin: boolean };
    }>("/api/admin/profile", {
      method: "PUT",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),
  adminListUsers: (token: string) =>
    apiFetch<{ users: UserProfile[]; count: number }>("/api/admin/users", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  adminUpdateUser: (
    token: string,
    userId: string,
    payload: {
      name?: string;
      email?: string;
      preferred_language?: Language;
      new_password?: string;
    }
  ) =>
    apiFetch<{ user: UserProfile }>(`/api/admin/users/${encodeURIComponent(userId)}`, {
      method: "PUT",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),
  adminDeleteUser: (token: string, userId: string) =>
    apiFetch<{ deleted: boolean }>(`/api/admin/users/${encodeURIComponent(userId)}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    }),
  adminOverview: (token: string) =>
    apiFetch<{
      counts: Record<string, number>;
      active_routes: number;
      closed_routes: number;
      mode_counts: Record<string, number>;
      feedback_by_status: Record<string, number>;
    }>("/api/admin/overview", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  adminSaveRoute: (token: string, route: Record<string, unknown>) =>
    apiFetch<{ route: Record<string, unknown> }>("/api/admin/routes", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(route),
    }),
  adminDeleteRoute: (token: string, routeId: string) =>
    apiFetch<{ deleted: boolean }>(`/api/admin/routes/${encodeURIComponent(routeId)}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    }),
  adminListStops: (token: string) =>
    apiFetch<{ stops: Record<string, unknown>[] }>("/api/admin/stops", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  adminSaveStop: (token: string, stop: Record<string, unknown>) =>
    apiFetch<{ stop: Record<string, unknown> }>("/api/admin/stops", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(stop),
    }),
  adminDeleteStop: (token: string, stopId: string) =>
    apiFetch<{ deleted: boolean }>(`/api/admin/stops/${encodeURIComponent(stopId)}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    }),
  adminListRoutes: (token: string) =>
    apiFetch<{ routes: Record<string, unknown>[] }>("/api/admin/routes", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  adminToggleRoute: (token: string, routeId: string) =>
    apiFetch<{ route: Record<string, unknown> }>(
      `/api/admin/routes/${encodeURIComponent(routeId)}/toggle`,
      { method: "PATCH", headers: { Authorization: `Bearer ${token}` } }
    ),
  adminListFares: (token: string) =>
    apiFetch<{ fares: Record<string, unknown>[] }>("/api/admin/fares", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  adminUpdateFare: (token: string, fareId: string, body: Record<string, unknown>) =>
    apiFetch<{ fare: Record<string, unknown> }>(`/api/admin/fares/${encodeURIComponent(fareId)}`, {
      method: "PUT",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(body),
    }),
  adminListFeedback: (token: string) =>
    apiFetch<{ feedback: FeedbackDoc[] }>("/api/admin/feedback", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  adminUpdateFeedback: (token: string, feedbackId: string, status: "open" | "reviewed" | "resolved") =>
    apiFetch<{ feedback: FeedbackDoc }>(
      `/api/admin/feedback/${encodeURIComponent(feedbackId)}`,
      {
        method: "PATCH",
        headers: { Authorization: `Bearer ${token}` },
        body: JSON.stringify({ status }),
      }
    ),
  adminReseed: (token: string) =>
    apiFetch<{ status: string }>("/api/admin/reseed", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    }),
  adminListDisruptions: (token: string) =>
    apiFetch<{ disruptions: DisruptionDoc[]; count: number }>("/api/admin/disruptions", {
      headers: { Authorization: `Bearer ${token}` },
    }),
  adminCreateDisruption: (
    token: string,
    payload: {
      title: string;
      description: string;
      source_type: "admin_notice" | "verified_feed" | "simulated";
      severity: "low" | "medium" | "high" | "critical";
      affected_modes: string[];
      affected_route_ids: string[];
      affected_stop_ids: string[];
      expected_impact?: string;
      active?: boolean;
    }
  ) =>
    apiFetch<{ disruption: DisruptionDoc; alert_scan: Record<string, number> }>("/api/admin/disruptions", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify(payload),
    }),
  adminUpdateDisruption: (token: string, disruptionId: string, payload: Record<string, unknown>) =>
    apiFetch<{ disruption: DisruptionDoc }>(
      `/api/admin/disruptions/${encodeURIComponent(disruptionId)}`,
      {
        method: "PATCH",
        headers: { Authorization: `Bearer ${token}` },
        body: JSON.stringify(payload),
      }
    ),
  adminDeleteDisruption: (token: string, disruptionId: string) =>
    apiFetch<{ deleted: boolean }>(`/api/admin/disruptions/${encodeURIComponent(disruptionId)}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    }),
  adminRunAutomations: (token: string) =>
    apiFetch<{ reminders: Record<string, number>; disruptions: Record<string, number> }>(
      "/api/admin/automations/run",
      {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      }
    ),
  gtfsFeeds: (params: { q?: string; state?: string; mode?: string; local_only?: boolean } = {}) => {
    const sp = new URLSearchParams();
    if (params.q) sp.set("q", params.q);
    if (params.state) sp.set("state", params.state);
    if (params.mode) sp.set("mode", params.mode);
    if (params.local_only) sp.set("local_only", "true");
    return apiFetch<{
      generated: string | null;
      total_catalog_feeds: number;
      count: number;
      states: string[];
      feeds: Array<{
        id: string;
        name: string;
        state: string;
        path: string;
        modes: string[];
        agencies: string[];
        routes: number | null;
        stops: number | null;
        trips: number | null;
        service_start: string | null;
        service_end: string | null;
        has_realtime: boolean;
        local_zip_available: boolean;
      }>;
    }>(`/api/gtfs/feeds?${sp.toString()}`);
  },
  adminImportGtfsFeed: (token: string, feedId: string, cityId = "india", maxRoutes = 25) =>
    apiFetch<{
      status: string;
      feed_id: string;
      feed_name: string;
      counts: Record<string, number>;
    }>("/api/admin/gtfs/import", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: JSON.stringify({ feed_id: feedId, city_id: cityId, max_routes: maxRoutes }),
    }),
  simulateDisruption: (
    fromStop: string,
    toStop: string,
    closedRouteIds: string[],
    closedModes: string[],
    preferences: PlannerPreferences
  ) =>
    apiFetch<{
      baseline: PlanResult;
      disrupted: PlanResult;
      impact: {
        has_impact: boolean;
        time_diff_mins: number;
        fare_diff_inr: number;
        transfer_diff: number;
        closed_routes: string[];
        explanation_en: string;
        explanation_te: string;
        explanation_hi: string;
      };
    }>("/api/disruptions/simulate", {
      method: "POST",
      body: JSON.stringify({
        from_stop: fromStop,
        to_stop: toStop,
        closed_route_ids: closedRouteIds,
        closed_modes: closedModes,
        preferences,
      }),
    }),
};
