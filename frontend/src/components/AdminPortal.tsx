import { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Edit3,
  Eye,
  EyeOff,
  Lock,
  LogOut,
  Play,
  Plus,
  RefreshCw,
  Save,
  Search,
  ShieldCheck,
  Trash2,
  User,
  Users,
} from "lucide-react";
import { transitApi, type DashboardData } from "../api/client";
import type { DisruptionDoc, FeedbackDoc, Language, TransitMode, UserProfile } from "../types/transit";

type AdminSubTab = "overview" | "routes" | "stops" | "fares" | "disruptions" | "feedback" | "users" | "gtfs" | "account";
const ADMIN_TOKEN_KEY = "hydratransit_admin_token";

interface AdminProfileInfo {
  admin_id: string;
  name: string;
  username?: string;
  email: string;
  is_env_admin: boolean;
}

interface FareSlab {
  min_units: number;
  max_units: number;
  fare: number;
}

export function AdminPortal({ onLogout }: { onLogout?: () => void } = {}) {
  const [token, setToken] = useState<string>(() => sessionStorage.getItem(ADMIN_TOKEN_KEY) || "");
  const [adminEmail, setAdminEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPass, setShowPass] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [authBusy, setAuthBusy] = useState(false);
  const [subTab, setSubTab] = useState<AdminSubTab>("overview");
  const [adminProfile, setAdminProfile] = useState<AdminProfileInfo | null>(null);

  const [counts, setCounts] = useState<Record<string, number>>({});
  const [activeRoutesCount, setActiveRoutesCount] = useState(0);
  const [closedRoutesCount, setClosedRoutesCount] = useState(0);
  const [modeCounts, setModeCounts] = useState<Record<string, number>>({});
  const [fbByStatus, setFbByStatus] = useState<Record<string, number>>({});
  const [dashSummary, setDashSummary] = useState<DashboardData | null>(null);

  const [stops, setStops] = useState<Record<string, unknown>[]>([]);
  const [routes, setRoutes] = useState<Record<string, unknown>[]>([]);
  const [fares, setFares] = useState<Record<string, unknown>[]>([]);
  const [feedback, setFeedback] = useState<FeedbackDoc[]>([]);
  const [usersList, setUsersList] = useState<UserProfile[]>([]);
  const [disruptions, setDisruptions] = useState<DisruptionDoc[]>([]);
  const [newDisruption, setNewDisruption] = useState({
    title: "",
    description: "",
    source_type: "admin_notice" as "admin_notice" | "verified_feed" | "simulated",
    severity: "medium" as "low" | "medium" | "high" | "critical",
    affected_modes: [] as TransitMode[],
    affected_route_ids: "",
    affected_stop_ids: "",
    expected_impact: "",
  });
  const [gtfsFeeds, setGtfsFeeds] = useState<
    Array<{
      id: string;
      name: string;
      state: string;
      modes: string[];
      routes: number | null;
      stops: number | null;
      has_realtime: boolean;
      local_zip_available: boolean;
    }>
  >([]);
  const [gtfsQuery, setGtfsQuery] = useState("");
  const [importingFeedId, setImportingFeedId] = useState<string | null>(null);

  // Admin own profile edit form
  const [profName, setProfName] = useState("");
  const [profUsername, setProfUsername] = useState("");
  const [profEmail, setProfEmail] = useState("");
  const [profCurrentPass, setProfCurrentPass] = useState("");
  const [profNewPass, setProfNewPass] = useState("");

  // Edit user modal/inline form
  const [editingUserId, setEditingUserId] = useState<string | null>(null);
  const [editUserDraft, setEditUserDraft] = useState<{
    name: string;
    email: string;
    preferred_language: Language;
    new_password: string;
  }>({ name: "", email: "", preferred_language: "en", new_password: "" });

  const [stopQuery, setStopQuery] = useState("");
  const [routeQuery, setRouteQuery] = useState("");
  const [fbFilter, setFbFilter] = useState<"all" | "open" | "reviewed" | "resolved">("all");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const [newStop, setNewStop] = useState({
    stop_id: "",
    stop_id_manual: false,
    city_id: "hyderabad",
    name: "",
    name_te: "",
    name_hi: "",
    aliases: "",
    zone: "Central",
    lat: "17.41",
    lng: "78.47",
    modes: ["bus"] as TransitMode[],
    landmark: "",
    is_interchange: false,
    accessible: true,
  });

  const [newRoute, setNewRoute] = useState({
    route_id: "",
    route_id_manual: false,
    city_id: "hyderabad",
    name: "",
    name_te: "",
    name_hi: "",
    mode: "bus" as TransitMode,
    line_code: "",
    operator: "HydraTransit Operator",
    color: "#EA580C",
    stop_ids: ["HYD_MIYAPUR", "HYD_AMEERPET"] as string[],
    headway_mins: "12",
    segment_times: "",
    bidirectional: true,
    active: true,
    notes: "",
  });
  const [routeStopPickerQuery, setRouteStopPickerQuery] = useState("");

  const [editingSlabs, setEditingSlabs] = useState<Record<string, FareSlab[]>>({});
  const [editingNotes, setEditingNotes] = useState<Record<string, string>>({});
  const [editingDiscounts, setEditingDiscounts] = useState<Record<string, number>>({});

  const loadAdminData = async (tok: string, silentOnFail = false) => {
    try {
      const [ov, st, rt, fr, fb, usr, prof, dash, gtfsRes, disRes] = await Promise.all([
        transitApi.adminOverview(tok),
        transitApi.adminListStops(tok),
        transitApi.adminListRoutes(tok),
        transitApi.adminListFares(tok),
        transitApi.adminListFeedback(tok),
        transitApi.adminListUsers(tok),
        transitApi.adminGetProfile(tok),
        transitApi.dashboard(),
        transitApi.gtfsFeeds({ local_only: false }).catch(() => ({ feeds: [] })),
        transitApi.adminListDisruptions(tok).catch(() => ({ disruptions: [], count: 0 })),
      ]);
      setCounts(ov.counts);
      setActiveRoutesCount(ov.active_routes);
      setClosedRoutesCount(ov.closed_routes);
      setModeCounts(ov.mode_counts);
      setFbByStatus(ov.feedback_by_status);
      setDashSummary(dash);
      setGtfsFeeds(gtfsRes.feeds || []);
      setDisruptions(disRes.disruptions || []);
      setStops(st.stops);
      setRoutes(rt.routes);
      setFares(fr.fares);
      setFeedback(fb.feedback);
      setUsersList(usr.users);
      setAdminProfile(prof.admin);
      setProfName(prof.admin.name || "");
      setProfUsername(prof.admin.username || "");
      setProfEmail(prof.admin.email || "");

      const slabInit: Record<string, FareSlab[]> = {};
      const notesInit: Record<string, string> = {};
      const discInit: Record<string, number> = {};
      fr.fares.forEach((f) => {
        const fid = String(f.fare_id);
        slabInit[fid] = (f.slabs as FareSlab[]).map((s) => ({ ...s }));
        notesInit[fid] = String(f.notes || "");
        discInit[fid] = Number(f.smart_card_discount_pct ?? 0);
      });
      setEditingSlabs(slabInit);
      setEditingNotes(notesInit);
      setEditingDiscounts(discInit);
    } catch (err) {
      setToken("");
      sessionStorage.removeItem(ADMIN_TOKEN_KEY);
      if (!silentOnFail) {
        setAuthError(err instanceof Error ? err.message : "Session expired.");
      }
    }
  };

  useEffect(() => {
    if (token) loadAdminData(token, true);
  }, [token]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    setAuthBusy(true);
    try {
      const res = await transitApi.adminLogin(password, adminEmail.trim().toLowerCase());
      sessionStorage.setItem(ADMIN_TOKEN_KEY, res.access_token);
      setToken(res.access_token);
      setPassword("");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Login failed.";
      setAuthError(
        msg.includes("ADMIN_PASSWORD")
          ? "Admin login requires ADMIN_PASSWORD in your server .env file."
          : msg
      );
    } finally {
      setAuthBusy(false);
    }
  };

  const handleLogout = () => {
    sessionStorage.removeItem(ADMIN_TOKEN_KEY);
    setToken("");
    setAdminProfile(null);
    onLogout?.();
  };

  const handleSaveAdminProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setStatusMsg(null);
    try {
      const payload: {
        name?: string;
        username?: string;
        email?: string;
        current_password?: string;
        new_password?: string;
      } = {
        name: profName.trim(),
        username: profUsername.trim().toLowerCase() || undefined,
        email: profEmail.trim().toLowerCase(),
      };
      if (profNewPass) {
        payload.current_password = profCurrentPass;
        payload.new_password = profNewPass;
      }
      const res = await transitApi.adminUpdateProfile(token, payload);
      sessionStorage.setItem(ADMIN_TOKEN_KEY, res.access_token);
      setToken(res.access_token);
      setAdminProfile(res.admin);
      setProfCurrentPass("");
      setProfNewPass("");
      setStatusMsg("Admin account details updated successfully.");
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Failed to update admin account.");
    }
  };

  const handleSaveUserEdit = async (userId: string) => {
    setStatusMsg(null);
    try {
      const payload: {
        name?: string;
        email?: string;
        preferred_language?: Language;
        new_password?: string;
      } = {
        name: editUserDraft.name.trim(),
        email: editUserDraft.email.trim().toLowerCase(),
        preferred_language: editUserDraft.preferred_language,
      };
      if (editUserDraft.new_password.trim()) {
        payload.new_password = editUserDraft.new_password.trim();
      }
      await transitApi.adminUpdateUser(token, userId, payload);
      setEditingUserId(null);
      setStatusMsg(`Updated user ${editUserDraft.name.trim()}.`);
      await loadAdminData(token, true);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Failed to update user.");
    }
  };

  const handleDeleteUser = async (userId: string, name: string) => {
    if (!confirm(`Delete user account "${name}"?`)) return;
    setStatusMsg(null);
    try {
      await transitApi.adminDeleteUser(token, userId);
      setStatusMsg(`Deleted user "${name}".`);
      await loadAdminData(token, true);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Failed to delete user.");
    }
  };

  const makeStopId = (city: string, name: string) => {
    const prefix = city === "hyderabad" ? "HYD" : "IND";
    const slug = name
      .trim()
      .toUpperCase()
      .replace(/[^A-Z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "")
      .slice(0, 28);
    return slug ? `${prefix}_${slug}` : "";
  };

  const makeRouteId = (city: string, mode: string, codeOrName: string) => {
    const prefix = city === "hyderabad" ? "R" : "R_IND";
    const slug = codeOrName
      .trim()
      .toUpperCase()
      .replace(/[^A-Z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "")
      .slice(0, 24);
    return slug ? `${prefix}_${mode.toUpperCase()}_${slug}` : "";
  };

  const handleSaveStop = async (e: React.FormEvent) => {
    e.preventDefault();
    const resolvedId = (newStop.stop_id.trim() || makeStopId(newStop.city_id, newStop.name)).toUpperCase();
    if (!resolvedId || !newStop.name.trim()) {
      setStatusMsg("Please enter a Stop Name and Stop ID.");
      return;
    }
    if (newStop.modes.length === 0) {
      setStatusMsg("Select at least one transport mode for the stop.");
      return;
    }
    try {
      await transitApi.adminSaveStop(token, {
        stop_id: resolvedId,
        city_id: newStop.city_id,
        name: newStop.name.trim(),
        name_te: newStop.name_te.trim(),
        name_hi: newStop.name_hi.trim(),
        aliases: newStop.aliases
          .split(",")
          .map((a) => a.trim())
          .filter(Boolean),
        zone: newStop.zone.trim() || "Central",
        modes: newStop.modes,
        lat: Number(newStop.lat),
        lng: Number(newStop.lng),
        landmark: newStop.landmark.trim(),
        is_interchange: newStop.is_interchange,
        accessible: newStop.accessible,
      });
      setNewStop({
        stop_id: "",
        stop_id_manual: false,
        city_id: "hyderabad",
        name: "",
        name_te: "",
        name_hi: "",
        aliases: "",
        zone: "Central",
        lat: "17.41",
        lng: "78.47",
        modes: ["bus"],
        landmark: "",
        is_interchange: false,
        accessible: true,
      });
      setStatusMsg(`Stop "${resolvedId}" saved & indexed.`);
      loadAdminData(token);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Failed to save stop.");
    }
  };

  const handleDeleteStop = async (stopId: string) => {
    await transitApi.adminDeleteStop(token, stopId);
    setStatusMsg(`Deleted stop ${stopId}.`);
    loadAdminData(token);
  };

  const handleSaveRoute = async (e: React.FormEvent) => {
    e.preventDefault();
    const resolvedId = (
      newRoute.route_id.trim() ||
      makeRouteId(newRoute.city_id, newRoute.mode, newRoute.line_code || newRoute.name)
    ).toUpperCase();
    if (!resolvedId || !newRoute.name.trim() || newRoute.stop_ids.length < 2) {
      setStatusMsg("Route ID, Route Name, and at least 2 stops in the sequence are required.");
      return;
    }

    let parsedSegments: number[] | undefined;
    if (newRoute.segment_times.trim()) {
      parsedSegments = newRoute.segment_times
        .split(",")
        .map((n) => Math.max(1, parseInt(n.trim(), 10) || 0))
        .filter((n) => n > 0);
      if (parsedSegments.length !== newRoute.stop_ids.length - 1) {
        setStatusMsg(
          `Segment times count (${parsedSegments.length}) must equal stops count - 1 (${newRoute.stop_ids.length - 1}).`
        );
        return;
      }
    }

    try {
      await transitApi.adminSaveRoute(token, {
        route_id: resolvedId,
        city_id: newRoute.city_id,
        name: newRoute.name.trim(),
        name_te: newRoute.name_te.trim(),
        name_hi: newRoute.name_hi.trim(),
        mode: newRoute.mode,
        line_code: newRoute.line_code.trim() || resolvedId,
        operator: newRoute.operator.trim() || "HydraTransit Operator",
        color: newRoute.color || "#EA580C",
        stop_ids: newRoute.stop_ids,
        bidirectional: newRoute.bidirectional,
        active: newRoute.active,
        notes: newRoute.notes.trim(),
        headway_mins: Number(newRoute.headway_mins) || 15,
        ...(parsedSegments ? { segment_times_mins: parsedSegments } : {}),
      });
      setNewRoute({
        route_id: "",
        route_id_manual: false,
        city_id: "hyderabad",
        name: "",
        name_te: "",
        name_hi: "",
        mode: "bus",
        line_code: "",
        operator: "HydraTransit Operator",
        color: "#EA580C",
        stop_ids: ["HYD_MIYAPUR", "HYD_AMEERPET"],
        headway_mins: "12",
        segment_times: "",
        bidirectional: true,
        active: true,
        notes: "",
      });
      setStatusMsg(`Route "${resolvedId}" & schedule saved.`);
      loadAdminData(token);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Failed to save route.");
    }
  };

  const handleToggleRoute = async (routeId: string) => {
    await transitApi.adminToggleRoute(token, routeId);
    setStatusMsg(`Toggled active state for ${routeId}.`);
    loadAdminData(token);
  };

  const handleDeleteRoute = async (routeId: string) => {
    await transitApi.adminDeleteRoute(token, routeId);
    setStatusMsg(`Deleted route ${routeId}.`);
    loadAdminData(token);
  };

  const handleSaveFare = async (fareId: string) => {
    await transitApi.adminUpdateFare(token, fareId, {
      slabs: editingSlabs[fareId] || [],
      smart_card_discount_pct: editingDiscounts[fareId] ?? 0,
      notes: editingNotes[fareId] || "",
    });
    setStatusMsg(`Saved fare slabs & notes for ${fareId}.`);
    loadAdminData(token);
  };

  const handleFeedbackStatus = async (id: string, status: "open" | "reviewed" | "resolved") => {
    await transitApi.adminUpdateFeedback(token, id, status);
    setStatusMsg(`Updated feedback ${id} -> ${status}.`);
    loadAdminData(token);
  };

  const handleReseed = async () => {
    await transitApi.adminReseed(token);
    setStatusMsg("Re-seeded Hyderabad & All-India CSV/JSON datasets idempotently.");
    loadAdminData(token);
  };

  if (!token) {
    return (
      <div className="mx-auto max-w-md rounded-3xl border border-slate-200 bg-white p-6 shadow-xl">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-gradient-to-br from-slate-900 to-indigo-900 text-white shadow">
            <Lock className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-extrabold text-slate-900">Administrator Sign In</h2>
            <p className="text-[11px] text-slate-500">
              HydraTransit Operations Console
            </p>
          </div>
        </div>

        <form onSubmit={handleLogin} className="mt-5 space-y-3 text-xs">
          <div>
            <label className="mb-1 block font-semibold text-slate-700">Admin Username or Email</label>
            <div className="relative">
              <User className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                required
                autoComplete="username"
                value={adminEmail}
                onChange={(e) => setAdminEmail(e.target.value)}
                placeholder="admin or admin@hydratransit.local"
                className="w-full rounded-xl border border-slate-200 py-2.5 pr-3 pl-9 text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
              />
            </div>
          </div>
          <div>
            <label className="mb-1 block font-semibold text-slate-700">Admin Password</label>
            <div className="relative">
              <input
                type={showPass ? "text" : "password"}
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter admin password"
                className="w-full rounded-xl border border-slate-200 py-2.5 pr-10 pl-3.5 text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
              />
              <button
                type="button"
                onClick={() => setShowPass(!showPass)}
                aria-label="Toggle admin password visibility"
                className="absolute top-1/2 right-3 -translate-y-1/2 text-slate-400 hover:text-slate-600"
              >
                {showPass ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>
          {authError && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 font-semibold text-rose-700">
              {authError}
            </div>
          )}
          <button
            type="submit"
            disabled={authBusy}
            className="w-full rounded-xl bg-slate-900 py-2.5 text-sm font-bold text-white shadow-sm hover:bg-slate-800 disabled:opacity-50"
          >
            {authBusy ? "Signing In..." : "Sign In as Admin"}
          </button>
        </form>
      </div>
    );
  }

  const filteredStops = stops.filter(
    (s) =>
      !stopQuery.trim() ||
      String(s.name).toLowerCase().includes(stopQuery.toLowerCase()) ||
      String(s.stop_id).toLowerCase().includes(stopQuery.toLowerCase())
  );

  const filteredRoutes = routes.filter(
    (r) =>
      !routeQuery.trim() ||
      String(r.name).toLowerCase().includes(routeQuery.toLowerCase()) ||
      String(r.route_id).toLowerCase().includes(routeQuery.toLowerCase()) ||
      String(r.mode).toLowerCase().includes(routeQuery.toLowerCase())
  );

  const filteredFeedback = feedback.filter(
    (fb) => fbFilter === "all" || fb.status === fbFilter
  );

  return (
    <div className="space-y-4">
      {/* Executive Admin Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 p-4 text-white shadow-md">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-400/30">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-sm font-extrabold">HydraTransit Admin Operations</h2>
            <p className="text-[11px] text-slate-300">
              Stops: {counts.stops ?? 0} · Routes: {activeRoutesCount} active / {closedRoutesCount} closed · Users: {counts.users ?? 0}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={handleReseed}
            className="inline-flex items-center gap-1 rounded-xl bg-indigo-500 px-3 py-1.5 text-xs font-bold text-white hover:bg-indigo-400"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Re-seed Data
          </button>
          <button
            type="button"
            onClick={handleLogout}
            className="inline-flex items-center gap-1 rounded-xl border border-white/20 bg-white/10 px-3 py-1.5 text-xs font-semibold text-white hover:bg-white/20"
          >
            <LogOut className="h-3.5 w-3.5" />
            Logout
          </button>
        </div>
      </div>

      {/* Admin KPI Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {[
          ["Stops", counts.stops ?? 0, "text-indigo-700"],
          ["Active Routes", activeRoutesCount, "text-emerald-700"],
          ["Fare Rules", counts.fares ?? 0, "text-blue-700"],
          ["Open Feedback", fbByStatus.open ?? 0, "text-amber-700"],
          ["Users", counts.users ?? 0, "text-purple-700"],
        ].map(([label, val, cls]) => (
          <div key={String(label)} className="rounded-2xl border border-slate-200 bg-white p-3 shadow-xs">
            <div className="text-[11px] font-semibold text-slate-500">{label}</div>
            <div className={`mt-1 text-xl font-extrabold ${cls}`}>{val}</div>
          </div>
        ))}
      </div>

      {statusMsg && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-800">
          {statusMsg}
        </div>
      )}

      {/* Sub-navigation */}
      <div className="flex flex-wrap gap-1.5">
        {(["overview", "routes", "stops", "fares", "disruptions", "feedback", "users", "gtfs", "account"] as AdminSubTab[]).map((tab) => (
          <button
            key={tab}
            type="button"
            onClick={() => setSubTab(tab)}
            className={`rounded-xl px-3.5 py-1.5 text-xs font-bold capitalize transition ${
              subTab === tab
                ? "bg-slate-900 text-white shadow-xs"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            {tab === "account" ? "Admin Account" : tab === "gtfs" ? "India GTFS" : tab}
          </button>
        ))}
      </div>

      {subTab === "overview" && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
            <div className="mb-3 flex items-center gap-1.5 font-bold text-slate-900">
              <Activity className="h-4 w-4 text-indigo-600" />
              <span>Routes by Mode</span>
            </div>
            <div className="space-y-2.5">
              {Object.entries(modeCounts).map(([m, cnt]) => (
                <div key={m} className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                  <span className="font-bold uppercase text-slate-700">{m}</span>
                  <span className="font-extrabold text-slate-900">{cnt}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
            <div className="mb-3 font-bold text-slate-900">Feedback Queue Summary</div>
            <div className="space-y-2.5">
              {["open", "reviewed", "resolved"].map((st) => (
                <div key={st} className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                  <span className="capitalize font-semibold text-slate-700">{st}</span>
                  <span className="font-extrabold text-slate-900">{fbByStatus[st] ?? 0}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
            <div className="mb-3 font-bold text-slate-900">System Health &amp; AI Status</div>
            <div className="space-y-2.5">
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <span className="font-semibold text-slate-700">Database (MongoDB)</span>
                <span className={`font-extrabold ${dashSummary?.system?.db_connected ? "text-emerald-700" : "text-rose-700"}`}>
                  {dashSummary?.system?.db_connected ? "Connected" : "Offline"}
                </span>
              </div>
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <span className="font-semibold text-slate-700">AI Service (Gemini)</span>
                <span className={`font-extrabold ${dashSummary?.system?.ai_configured ? "text-emerald-700" : "text-amber-700"}`}>
                  {dashSummary?.system?.ai_configured ? `Active (${dashSummary.system.gemini_model})` : "Deterministic Fallback"}
                </span>
              </div>
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <span className="font-semibold text-slate-700">Environment</span>
                <span className="font-extrabold uppercase text-slate-900">
                  {dashSummary?.system?.environment ?? "development"}
                </span>
              </div>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
            <div className="mb-3 font-bold text-slate-900">Multilingual Evaluation</div>
            <div className="space-y-2.5">
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <span className="font-semibold text-slate-700">Overall Accuracy</span>
                <span className="font-extrabold text-emerald-700">
                  {dashSummary?.eval_summary.overall_accuracy_pct ?? 0}%
                </span>
              </div>
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <span className="font-semibold text-slate-700">Zero-Hallucination Checks</span>
                <span className="font-extrabold text-slate-900">
                  {dashSummary?.eval_summary.zero_hallucination_passed ?? 0} / {dashSummary?.eval_summary.total_queries ?? 0}
                </span>
              </div>
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <span className="font-semibold text-slate-700">User Journeys / Checklists</span>
                <span className="font-extrabold text-slate-900">
                  {counts.journeys ?? 0} trips · {counts.checklists ?? 0} checklists
                </span>
              </div>
            </div>
          </div>
        </div>
      )}

      {subTab === "routes" && (
        <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
          <form onSubmit={handleSaveRoute} className="space-y-3 rounded-2xl border border-slate-200 bg-slate-50 p-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-extrabold text-slate-900">Add / Edit Route &amp; Schedule</h3>
                <p className="text-[11px] text-slate-500">
                  Fill route details and pick stops in order — Route ID auto-fills from Line Code/Name.
                </p>
              </div>
              <button
                type="button"
                onClick={() =>
                  setNewRoute({
                    route_id: "",
                    route_id_manual: false,
                    city_id: "hyderabad",
                    name: "",
                    name_te: "",
                    name_hi: "",
                    mode: "bus",
                    line_code: "",
                    operator: "HydraTransit Operator",
                    color: "#EA580C",
                    stop_ids: [],
                    headway_mins: "12",
                    segment_times: "",
                    bidirectional: true,
                    active: true,
                    notes: "",
                  })
                }
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-semibold text-slate-600 hover:bg-slate-100"
              >
                Clear Form
              </button>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Route Name (English) *</label>
                <input
                  required
                  placeholder="e.g. Metro Express 222"
                  value={newRoute.name}
                  onChange={(e) => {
                    const val = e.target.value;
                    setNewRoute((prev) => ({
                      ...prev,
                      name: val,
                      route_id: prev.route_id_manual
                        ? prev.route_id
                        : makeRouteId(prev.city_id, prev.mode, prev.line_code || val),
                    }));
                  }}
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 outline-none focus:border-indigo-500"
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Line Code *</label>
                <input
                  placeholder="e.g. 222L, RED, 12727"
                  value={newRoute.line_code}
                  onChange={(e) => {
                    const val = e.target.value;
                    setNewRoute((prev) => ({
                      ...prev,
                      line_code: val,
                      route_id: prev.route_id_manual
                        ? prev.route_id
                        : makeRouteId(prev.city_id, prev.mode, val || prev.name),
                    }));
                  }}
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 outline-none focus:border-indigo-500"
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Route ID (Auto / Custom) *</label>
                <input
                  required
                  placeholder="R_BUS_222L"
                  value={newRoute.route_id}
                  onChange={(e) =>
                    setNewRoute({ ...newRoute, route_id: e.target.value, route_id_manual: true })
                  }
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono outline-none focus:border-indigo-500"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block font-semibold text-slate-700">Mode</label>
                  <select
                    value={newRoute.mode}
                    onChange={(e) => {
                      const mode = e.target.value as TransitMode;
                      const defaultColor =
                        mode === "metro"
                          ? "#2563EB"
                          : mode === "train"
                            ? "#0F766E"
                            : mode === "mmts"
                              ? "#7C3AED"
                              : "#EA580C";
                      setNewRoute((prev) => ({
                        ...prev,
                        mode,
                        color: defaultColor,
                        route_id: prev.route_id_manual
                          ? prev.route_id
                          : makeRouteId(prev.city_id, mode, prev.line_code || prev.name),
                      }));
                    }}
                    className="w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5"
                  >
                    <option value="bus">Bus</option>
                    <option value="metro">Metro</option>
                    <option value="train">Train</option>
                    <option value="mmts">MMTS</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block font-semibold text-slate-700">Network</label>
                  <select
                    value={newRoute.city_id}
                    onChange={(e) => setNewRoute({ ...newRoute, city_id: e.target.value })}
                    className="w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5"
                  >
                    <option value="hyderabad">Hyderabad</option>
                    <option value="india">India</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="mb-1 block font-semibold text-slate-700">Route Name (Telugu)</label>
                <input
                  placeholder="తెలుగు పేరు (optional)"
                  value={newRoute.name_te}
                  onChange={(e) => setNewRoute({ ...newRoute, name_te: e.target.value })}
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 outline-none focus:border-indigo-500"
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Route Name (Hindi)</label>
                <input
                  placeholder="हिंदी नाम (optional)"
                  value={newRoute.name_hi}
                  onChange={(e) => setNewRoute({ ...newRoute, name_hi: e.target.value })}
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 outline-none focus:border-indigo-500"
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Operator</label>
                <input
                  placeholder="e.g. TGSRTC / L&T Metro / Indian Railways"
                  value={newRoute.operator}
                  onChange={(e) => setNewRoute({ ...newRoute, operator: e.target.value })}
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 outline-none focus:border-indigo-500"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block font-semibold text-slate-700">Headway (mins)</label>
                  <input
                    type="number"
                    min={1}
                    value={newRoute.headway_mins}
                    onChange={(e) => setNewRoute({ ...newRoute, headway_mins: e.target.value })}
                    className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-semibold text-slate-700">Map Color</label>
                  <input
                    type="color"
                    value={newRoute.color}
                    onChange={(e) => setNewRoute({ ...newRoute, color: e.target.value })}
                    className="h-8 w-full cursor-pointer rounded-lg border border-slate-200 bg-white p-0.5"
                  />
                </div>
              </div>
            </div>

            {/* Interactive Stop Sequence Picker */}
            <div className="rounded-xl border border-slate-200 bg-white p-3">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <label className="font-bold text-slate-800">
                  Ordered Stop Sequence ({newRoute.stop_ids.length} stops — min 2 required)
                </label>
                <div className="flex flex-wrap items-center gap-1.5">
                  <input
                    type="text"
                    value={routeStopPickerQuery}
                    onChange={(e) => setRouteStopPickerQuery(e.target.value)}
                    placeholder="Filter stops to add..."
                    className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs outline-none focus:border-indigo-500"
                  />
                  <select
                    aria-label="Select stop to append"
                    value=""
                    onChange={(e) => {
                      const sid = e.target.value;
                      if (sid && !newRoute.stop_ids.includes(sid)) {
                        setNewRoute({ ...newRoute, stop_ids: [...newRoute.stop_ids, sid] });
                      }
                    }}
                    className="max-w-[230px] rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 font-semibold text-indigo-800"
                  >
                    <option value="">+ Add Stop to Route...</option>
                    {stops
                      .filter(
                        (s) =>
                          !routeStopPickerQuery.trim() ||
                          String(s.name).toLowerCase().includes(routeStopPickerQuery.toLowerCase()) ||
                          String(s.stop_id).toLowerCase().includes(routeStopPickerQuery.toLowerCase())
                      )
                      .slice(0, 60)
                      .map((s) => (
                        <option key={String(s.stop_id)} value={String(s.stop_id)}>
                          {String(s.name)} ({String(s.stop_id)})
                        </option>
                      ))}
                  </select>
                </div>
              </div>

              {newRoute.stop_ids.length === 0 ? (
                <p className="text-[11px] text-slate-500">No stops selected yet. Choose stops from the dropdown above.</p>
              ) : (
                <div className="flex flex-wrap items-center gap-1.5">
                  {newRoute.stop_ids.map((sid, idx) => {
                    const stObj = stops.find((s) => String(s.stop_id) === sid);
                    return (
                      <span
                        key={`${sid}-${idx}`}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-semibold text-slate-800"
                      >
                        <span className="text-indigo-600">{idx + 1}.</span>
                        <span>{stObj ? String(stObj.name) : sid}</span>
                        {idx > 0 && (
                          <button
                            type="button"
                            onClick={() => {
                              const next = [...newRoute.stop_ids];
                              [next[idx - 1], next[idx]] = [next[idx], next[idx - 1]];
                              setNewRoute({ ...newRoute, stop_ids: next });
                            }}
                            title="Move left"
                            className="px-0.5 text-slate-500 hover:text-slate-900"
                          >
                            ←
                          </button>
                        )}
                        {idx < newRoute.stop_ids.length - 1 && (
                          <button
                            type="button"
                            onClick={() => {
                              const next = [...newRoute.stop_ids];
                              [next[idx + 1], next[idx]] = [next[idx], next[idx + 1]];
                              setNewRoute({ ...newRoute, stop_ids: next });
                            }}
                            title="Move right"
                            className="px-0.5 text-slate-500 hover:text-slate-900"
                          >
                            →
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() =>
                            setNewRoute({
                              ...newRoute,
                              stop_ids: newRoute.stop_ids.filter((_, i) => i !== idx),
                            })
                          }
                          title="Remove stop"
                          className="ml-0.5 text-rose-500 hover:text-rose-700"
                        >
                          ×
                        </button>
                      </span>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label className="mb-1 block font-semibold text-slate-700">
                  Segment Travel Times (optional, {Math.max(0, newRoute.stop_ids.length - 1)} values in mins)
                </label>
                <input
                  placeholder="e.g. 12, 15, 8 (defaults to 10m each)"
                  value={newRoute.segment_times}
                  onChange={(e) => setNewRoute({ ...newRoute, segment_times: e.target.value })}
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 outline-none focus:border-indigo-500"
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Route Notes</label>
                <input
                  placeholder="e.g. Express service via Outer Ring Road"
                  value={newRoute.notes}
                  onChange={(e) => setNewRoute({ ...newRoute, notes: e.target.value })}
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 outline-none focus:border-indigo-500"
                />
              </div>
              <div className="flex flex-wrap items-end justify-between gap-2">
                <div className="flex items-center gap-3 py-1.5">
                  <label className="inline-flex items-center gap-1.5 font-semibold text-slate-700">
                    <input
                      type="checkbox"
                      checked={newRoute.bidirectional}
                      onChange={(e) => setNewRoute({ ...newRoute, bidirectional: e.target.checked })}
                    />
                    Bidirectional
                  </label>
                  <label className="inline-flex items-center gap-1.5 font-semibold text-slate-700">
                    <input
                      type="checkbox"
                      checked={newRoute.active}
                      onChange={(e) => setNewRoute({ ...newRoute, active: e.target.checked })}
                    />
                    Active
                  </label>
                </div>
                <button
                  type="submit"
                  className="inline-flex items-center justify-center gap-1 rounded-xl bg-indigo-600 px-4 py-2 font-bold text-white shadow-xs hover:bg-indigo-700"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Save Route
                </button>
              </div>
            </div>
          </form>

          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <input
              placeholder="Search routes by name, ID, or mode..."
              value={routeQuery}
              onChange={(e) => setRouteQuery(e.target.value)}
              className="w-full rounded-xl border border-slate-200 py-2 pr-3 pl-8 text-xs outline-none focus:border-indigo-500"
            />
          </div>

          <div className="max-h-96 space-y-2 overflow-y-auto">
            {filteredRoutes.map((r) => (
              <div
                key={String(r.route_id)}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs"
              >
                <div>
                  <span className="font-bold text-slate-900">{String(r.name)}</span>
                  <span className="ml-2 rounded bg-white px-1.5 py-0.5 text-[10px] font-semibold uppercase ring-1 ring-slate-200">
                    {String(r.mode)}
                  </span>
                  <span className="ml-2 text-[11px] text-slate-500">
                    {String(r.route_id)} · {Array.isArray(r.stop_ids) ? r.stop_ids.length : 0} stops
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() =>
                      setNewRoute({
                        route_id: String(r.route_id),
                        route_id_manual: true,
                        city_id: String(r.city_id || "hyderabad"),
                        name: String(r.name || ""),
                        name_te: String(r.name_te || ""),
                        name_hi: String(r.name_hi || ""),
                        mode: (String(r.mode) as TransitMode) || "bus",
                        line_code: String(r.line_code || ""),
                        operator: String(r.operator || "HydraTransit Operator"),
                        color: String(r.color || "#EA580C"),
                        stop_ids: Array.isArray(r.stop_ids) ? r.stop_ids.map(String) : [],
                        headway_mins: "15",
                        segment_times: "",
                        bidirectional: r.bidirectional !== false,
                        active: r.active !== false,
                        notes: String(r.notes || ""),
                      })
                    }
                    className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-semibold text-slate-700 hover:bg-indigo-50"
                    title="Edit route"
                  >
                    <Edit3 className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleToggleRoute(String(r.route_id))}
                    className={`rounded-lg px-3 py-1 font-semibold ${
                      r.active
                        ? "bg-emerald-100 text-emerald-800 hover:bg-emerald-200"
                        : "bg-rose-100 text-rose-800 hover:bg-rose-200"
                    }`}
                  >
                    {r.active ? "Active (Click to Close)" : "Closed (Click to Enable)"}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDeleteRoute(String(r.route_id))}
                    className="rounded-lg border border-rose-200 bg-white p-1.5 text-rose-600 hover:bg-rose-50"
                    title="Delete route"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {subTab === "stops" && (
        <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
          <form onSubmit={handleSaveStop} className="space-y-3 rounded-2xl border border-slate-200 bg-slate-50 p-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-extrabold text-slate-900">Add / Edit Transit Stop</h3>
                <p className="text-[11px] text-slate-500">
                  Enter stop name, coordinates, modes, and aliases — Stop ID auto-fills automatically.
                </p>
              </div>
              <button
                type="button"
                onClick={() =>
                  setNewStop({
                    stop_id: "",
                    stop_id_manual: false,
                    city_id: "hyderabad",
                    name: "",
                    name_te: "",
                    name_hi: "",
                    aliases: "",
                    zone: "Central",
                    lat: "17.41",
                    lng: "78.47",
                    modes: ["bus"],
                    landmark: "",
                    is_interchange: false,
                    accessible: true,
                  })
                }
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-semibold text-slate-600 hover:bg-slate-100"
              >
                Clear Form
              </button>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Stop Name (English) *</label>
                <input
                  required
                  placeholder="e.g. Gachibowli Circle"
                  value={newStop.name}
                  onChange={(e) => {
                    const val = e.target.value;
                    setNewStop((prev) => ({
                      ...prev,
                      name: val,
                      stop_id: prev.stop_id_manual ? prev.stop_id : makeStopId(prev.city_id, val),
                    }));
                  }}
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 outline-none focus:border-indigo-500"
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Stop ID (Auto / Custom) *</label>
                <input
                  required
                  placeholder="HYD_GACHIBOWLI_CIRCLE"
                  value={newStop.stop_id}
                  onChange={(e) =>
                    setNewStop({ ...newStop, stop_id: e.target.value, stop_id_manual: true })
                  }
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono outline-none focus:border-indigo-500"
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Stop Name (Telugu)</label>
                <input
                  placeholder="తెలుగు పేరు (optional)"
                  value={newStop.name_te}
                  onChange={(e) => setNewStop({ ...newStop, name_te: e.target.value })}
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 outline-none focus:border-indigo-500"
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Stop Name (Hindi)</label>
                <input
                  placeholder="हिंदी नाम (optional)"
                  value={newStop.name_hi}
                  onChange={(e) => setNewStop({ ...newStop, name_hi: e.target.value })}
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 outline-none focus:border-indigo-500"
                />
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block font-semibold text-slate-700">Latitude *</label>
                  <input
                    required
                    type="number"
                    step="any"
                    value={newStop.lat}
                    onChange={(e) => setNewStop({ ...newStop, lat: e.target.value })}
                    className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-semibold text-slate-700">Longitude *</label>
                  <input
                    required
                    type="number"
                    step="any"
                    value={newStop.lng}
                    onChange={(e) => setNewStop({ ...newStop, lng: e.target.value })}
                    className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block font-semibold text-slate-700">Network</label>
                  <select
                    value={newStop.city_id}
                    onChange={(e) => {
                      const cid = e.target.value;
                      setNewStop((prev) => ({
                        ...prev,
                        city_id: cid,
                        stop_id: prev.stop_id_manual ? prev.stop_id : makeStopId(cid, prev.name),
                      }));
                    }}
                    className="w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5"
                  >
                    <option value="hyderabad">Hyderabad</option>
                    <option value="india">India</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block font-semibold text-slate-700">Zone</label>
                  <input
                    placeholder="Central / West"
                    value={newStop.zone}
                    onChange={(e) => setNewStop({ ...newStop, zone: e.target.value })}
                    className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5"
                  />
                </div>
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Landmark / Area</label>
                <input
                  placeholder="e.g. Near ORR Flyover"
                  value={newStop.landmark}
                  onChange={(e) => setNewStop({ ...newStop, landmark: e.target.value })}
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5"
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Search Aliases (comma-separated)</label>
                <input
                  placeholder="e.g. Gachibowli, Cyberabad"
                  value={newStop.aliases}
                  onChange={(e) => setNewStop({ ...newStop, aliases: e.target.value })}
                  className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold text-slate-700">Modes:</span>
                {(["metro", "bus", "train", "mmts"] as TransitMode[]).map((m) => {
                  const active = newStop.modes.includes(m);
                  return (
                    <button
                      key={m}
                      type="button"
                      onClick={() => {
                        const next = active
                          ? newStop.modes.filter((x) => x !== m)
                          : [...newStop.modes, m];
                        if (next.length > 0) setNewStop({ ...newStop, modes: next });
                      }}
                      className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold uppercase ${
                        active
                          ? "border-indigo-600 bg-indigo-600 text-white"
                          : "border-slate-200 bg-white text-slate-500"
                      }`}
                    >
                      {m}
                    </button>
                  );
                })}
                <label className="ml-2 inline-flex items-center gap-1.5 font-semibold text-slate-700">
                  <input
                    type="checkbox"
                    checked={newStop.is_interchange}
                    onChange={(e) => setNewStop({ ...newStop, is_interchange: e.target.checked })}
                  />
                  Interchange Hub
                </label>
                <label className="inline-flex items-center gap-1.5 font-semibold text-slate-700">
                  <input
                    type="checkbox"
                    checked={newStop.accessible}
                    onChange={(e) => setNewStop({ ...newStop, accessible: e.target.checked })}
                  />
                  Accessible
                </label>
              </div>
              <button
                type="submit"
                className="inline-flex items-center gap-1 rounded-xl bg-indigo-600 px-4 py-2 font-bold text-white shadow-xs hover:bg-indigo-700"
              >
                <Plus className="h-3.5 w-3.5" />
                Save Stop
              </button>
            </div>
          </form>

          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <input
              placeholder="Search stops by name or stop_id..."
              value={stopQuery}
              onChange={(e) => setStopQuery(e.target.value)}
              className="w-full rounded-xl border border-slate-200 py-2 pr-3 pl-8 text-xs outline-none focus:border-indigo-500"
            />
          </div>

          <div className="max-h-96 space-y-1.5 overflow-y-auto text-xs">
            {filteredStops.map((s) => {
              const coords = (s.location as { coordinates?: number[] })?.coordinates || [78.47, 17.41];
              return (
                <div key={String(s.stop_id)} className="flex items-center justify-between rounded-lg border border-slate-100 px-3 py-2">
                  <div>
                    <span className="font-bold text-slate-900">{String(s.name)}</span>{" "}
                    <span className="text-[11px] text-slate-500">
                      ({String(s.stop_id)} · {String(s.city_id)} ·{" "}
                      {Array.isArray(s.modes) ? s.modes.map((m) => String(m).toUpperCase()).join("/") : "BUS"})
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        setNewStop({
                          stop_id: String(s.stop_id),
                          stop_id_manual: true,
                          city_id: String(s.city_id || "hyderabad"),
                          name: String(s.name),
                          name_te: String(s.name_te || ""),
                          name_hi: String(s.name_hi || ""),
                          aliases: Array.isArray(s.aliases) ? s.aliases.join(", ") : "",
                          zone: String(s.zone || "Central"),
                          lat: String(coords[1] ?? 17.41),
                          lng: String(coords[0] ?? 78.47),
                          modes: Array.isArray(s.modes) && s.modes.length > 0 ? (s.modes as TransitMode[]) : ["bus"],
                          landmark: String(s.landmark || ""),
                          is_interchange: Boolean(s.is_interchange),
                          accessible: s.accessible !== false,
                        })
                      }
                      className="rounded border border-slate-200 px-2 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-50"
                      title="Load stop into form to edit"
                    >
                      <Edit3 className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteStop(String(s.stop_id))}
                      className="text-rose-600 hover:text-rose-800"
                      title="Delete stop"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {subTab === "fares" && (
        <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
          {fares.map((f) => {
            const fid = String(f.fare_id);
            const slabs = editingSlabs[fid] || [];
            return (
              <div key={fid} className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-bold text-slate-900">
                    {fid} ({String(f.mode).toUpperCase()} · {String(f.city_id)} · {String(f.pricing_model)})
                  </div>
                  <div className="flex items-center gap-2">
                    <label className="text-[11px] font-semibold text-slate-600">
                      Smart Card %:
                      <input
                        type="number"
                        min={0}
                        max={100}
                        value={editingDiscounts[fid] ?? 0}
                        onChange={(e) =>
                          setEditingDiscounts((prev) => ({ ...prev, [fid]: Number(e.target.value) }))
                        }
                        className="ml-1.5 w-14 rounded border border-slate-200 bg-white px-1.5 py-0.5 text-slate-900"
                      />
                    </label>
                  </div>
                </div>

                <div className="mt-2.5 space-y-1.5">
                  {slabs.map((slab, idx) => (
                    <div key={idx} className="flex flex-wrap items-center gap-2 text-[11px]">
                      <span>Units:</span>
                      <input
                        type="number"
                        value={slab.min_units}
                        onChange={(e) => {
                          const next = [...slabs];
                          next[idx] = { ...slab, min_units: Number(e.target.value) };
                          setEditingSlabs((prev) => ({ ...prev, [fid]: next }));
                        }}
                        className="w-14 rounded border border-slate-200 bg-white px-1.5 py-0.5"
                      />
                      <span>to</span>
                      <input
                        type="number"
                        value={slab.max_units}
                        onChange={(e) => {
                          const next = [...slabs];
                          next[idx] = { ...slab, max_units: Number(e.target.value) };
                          setEditingSlabs((prev) => ({ ...prev, [fid]: next }));
                        }}
                        className="w-14 rounded border border-slate-200 bg-white px-1.5 py-0.5"
                      />
                      <span>Fare ₹:</span>
                      <input
                        type="number"
                        value={slab.fare}
                        onChange={(e) => {
                          const next = [...slabs];
                          next[idx] = { ...slab, fare: Number(e.target.value) };
                          setEditingSlabs((prev) => ({ ...prev, [fid]: next }));
                        }}
                        className="w-20 rounded border border-slate-200 bg-white px-1.5 py-0.5 font-bold"
                      />
                    </div>
                  ))}
                </div>

                <div className="mt-2.5 flex flex-wrap gap-2">
                  <input
                    type="text"
                    value={editingNotes[fid] ?? ""}
                    onChange={(e) => setEditingNotes((prev) => ({ ...prev, [fid]: e.target.value }))}
                    className="flex-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5"
                  />
                  <button
                    type="button"
                    onClick={() => handleSaveFare(fid)}
                    className="rounded-lg bg-slate-900 px-3.5 py-1.5 font-bold text-white hover:bg-slate-800"
                  >
                    Save Fare Rule
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {subTab === "feedback" && (
        <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
          <div className="flex flex-wrap gap-1.5">
            {(["all", "open", "reviewed", "resolved"] as const).map((statusKey) => (
              <button
                key={statusKey}
                type="button"
                onClick={() => setFbFilter(statusKey)}
                className={`rounded-lg px-2.5 py-1 font-semibold capitalize ${
                  fbFilter === statusKey
                    ? "bg-indigo-600 text-white"
                    : "border border-slate-200 bg-slate-50 text-slate-700"
                }`}
              >
                {statusKey}
              </button>
            ))}
          </div>

          {filteredFeedback.length === 0 ? (
            <p className="text-slate-500">No feedback entries in this filter.</p>
          ) : (
            filteredFeedback.map((fb) => (
              <div key={fb.feedback_id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50 p-3">
                <div>
                  <div className="font-bold text-slate-900">
                    {fb.target_type.toUpperCase()} · {fb.rating}/5 ★
                  </div>
                  <p className="mt-0.5 text-slate-700">{fb.comment}</p>
                </div>
                <select
                  value={fb.status}
                  onChange={(e) => handleFeedbackStatus(fb.feedback_id, e.target.value as FeedbackDoc["status"])}
                  className="rounded-lg border border-slate-200 bg-white px-2 py-1 font-semibold"
                >
                  <option value="open">Open</option>
                  <option value="reviewed">Reviewed</option>
                  <option value="resolved">Resolved</option>
                </select>
              </div>
            ))
          )}
        </div>
      )}
      {subTab === "users" && (
        <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
          <div className="flex items-center gap-2 font-bold text-slate-900">
            <Users className="h-4 w-4 text-indigo-600" />
            <span>Registered Users ({usersList.length})</span>
          </div>
          {usersList.length === 0 ? (
            <p className="text-slate-500">No registered user accounts found.</p>
          ) : (
            <div className="space-y-2.5">
              {usersList.map((u) => {
                const isEditing = editingUserId === u.user_id;
                return (
                  <div key={u.user_id} className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                    {isEditing ? (
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-4">
                        <input
                          type="text"
                          value={editUserDraft.name}
                          onChange={(e) => setEditUserDraft({ ...editUserDraft, name: e.target.value })}
                          placeholder="Name"
                          className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 outline-none focus:border-indigo-500"
                        />
                        <input
                          type="email"
                          value={editUserDraft.email}
                          onChange={(e) => setEditUserDraft({ ...editUserDraft, email: e.target.value })}
                          placeholder="Email"
                          className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 outline-none focus:border-indigo-500"
                        />
                        <select
                          value={editUserDraft.preferred_language}
                          onChange={(e) =>
                            setEditUserDraft({ ...editUserDraft, preferred_language: e.target.value as Language })
                          }
                          className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 outline-none"
                        >
                          <option value="en">English</option>
                          <option value="te">తెలుగు</option>
                          <option value="hi">हिंदी</option>
                        </select>
                        <input
                          type="password"
                          value={editUserDraft.new_password}
                          onChange={(e) => setEditUserDraft({ ...editUserDraft, new_password: e.target.value })}
                          placeholder="New password (optional)"
                          className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 outline-none focus:border-indigo-500"
                        />
                        <div className="flex gap-2 sm:col-span-4">
                          <button
                            type="button"
                            onClick={() => handleSaveUserEdit(u.user_id)}
                            className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 font-bold text-white hover:bg-indigo-700"
                          >
                            <Save className="h-3.5 w-3.5" />
                            Save User
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingUserId(null)}
                            className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-100"
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <div className="font-bold text-slate-900">{u.name}</div>
                          <div className="text-[11px] text-slate-600">
                            {u.email} · Language: {u.preferred_language?.toUpperCase() || "EN"}
                          </div>
                        </div>
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => {
                              setEditingUserId(u.user_id);
                              setEditUserDraft({
                                name: u.name,
                                email: u.email,
                                preferred_language: u.preferred_language || "en",
                                new_password: "",
                              });
                            }}
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-semibold text-slate-700 hover:bg-indigo-50 hover:text-indigo-700"
                          >
                            <Edit3 className="h-3.5 w-3.5" />
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDeleteUser(u.user_id, u.name)}
                            className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2.5 py-1 font-semibold text-rose-700 hover:bg-rose-50"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                            Delete
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {subTab === "gtfs" && (
        <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-bold text-slate-900">
                India_GTFS Catalog ({gtfsFeeds.length} feeds integrated)
              </h3>
              <p className="text-[11px] text-slate-500">
                Import official GTFS ZIP archives from external/India_GTFS directly into MongoDB.
              </p>
            </div>
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                value={gtfsQuery}
                onChange={(e) => setGtfsQuery(e.target.value)}
                placeholder="Search state, city, or agency..."
                className="rounded-lg border border-slate-200 py-1.5 pr-3 pl-8 outline-none focus:border-indigo-500"
              />
            </div>
          </div>

          <div className="max-h-96 space-y-2 overflow-y-auto">
            {gtfsFeeds
              .filter(
                (f) =>
                  !gtfsQuery.trim() ||
                  f.name.toLowerCase().includes(gtfsQuery.toLowerCase()) ||
                  f.state.toLowerCase().includes(gtfsQuery.toLowerCase()) ||
                  f.id.toLowerCase().includes(gtfsQuery.toLowerCase())
              )
              .slice(0, 40)
              .map((feed) => (
                <div
                  key={feed.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50 p-3"
                >
                  <div>
                    <div className="font-bold text-slate-900">
                      {feed.name} <span className="text-[11px] font-normal text-slate-500">({feed.state})</span>
                    </div>
                    <div className="text-[11px] text-slate-600">
                      Modes: {feed.modes.join(", ").toUpperCase()} · Stops: {feed.stops ?? "-"} · Routes:{" "}
                      {feed.routes ?? "-"} {feed.has_realtime ? "· Live RT" : ""}
                    </div>
                  </div>
                  {feed.local_zip_available ? (
                    <button
                      type="button"
                      disabled={importingFeedId === feed.id}
                      onClick={async () => {
                        setImportingFeedId(feed.id);
                        setStatusMsg(null);
                        try {
                          const res = await transitApi.adminImportGtfsFeed(token, feed.id, "india", 20);
                          setStatusMsg(
                            `Imported ${res.feed_name}: ${res.counts.stops} stops, ${res.counts.routes} routes.`
                          );
                          await loadAdminData(token, true);
                        } catch (err) {
                          setStatusMsg(err instanceof Error ? err.message : "GTFS import failed.");
                        } finally {
                          setImportingFeedId(null);
                        }
                      }}
                      className="rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                    >
                      {importingFeedId === feed.id ? "Importing..." : "Import Feed"}
                    </button>
                  ) : (
                    <span className="rounded-lg bg-slate-200 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
                      Catalog Only
                    </span>
                  )}
                </div>
              ))}
          </div>
        </div>
      )}

      {subTab === "disruptions" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setStatusMsg(null);
              try {
                const res = await transitApi.adminCreateDisruption(token, {
                  title: newDisruption.title.trim(),
                  description: newDisruption.description.trim(),
                  source_type: newDisruption.source_type,
                  severity: newDisruption.severity,
                  affected_modes: newDisruption.affected_modes,
                  affected_route_ids: newDisruption.affected_route_ids
                    .split(",")
                    .map((s) => s.trim())
                    .filter(Boolean),
                  affected_stop_ids: newDisruption.affected_stop_ids
                    .split(",")
                    .map((s) => s.trim())
                    .filter(Boolean),
                  expected_impact: newDisruption.expected_impact.trim() || undefined,
                  active: true,
                });
                setStatusMsg(
                  `Disruption published. Alert scan created ${res.alert_scan.alerts_created ?? 0} commuter notification(s) (${res.alert_scan.emails_sent ?? 0} emailed).`
                );
                setNewDisruption({
                  title: "",
                  description: "",
                  source_type: "admin_notice",
                  severity: "medium",
                  affected_modes: ["metro"],
                  affected_route_ids: "",
                  affected_stop_ids: "",
                  expected_impact: "",
                });
                await loadAdminData(token, true);
              } catch (err) {
                setStatusMsg(err instanceof Error ? err.message : "Failed to publish disruption.");
              }
            }}
            className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 text-xs shadow-xs lg:col-span-5"
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5 font-bold text-slate-900">
                <AlertTriangle className="h-4 w-4 text-amber-600" />
                <span>Publish Disruption Notice</span>
              </div>
              <button
                type="button"
                onClick={async () => {
                  try {
                    const res = await transitApi.adminRunAutomations(token);
                    setStatusMsg(
                      `Automation scan complete — Reminders sent: ${res.reminders.processed ?? 0} (${res.reminders.expired ?? 0} expired), Disruption alerts: ${res.disruptions.alerts_created ?? 0}.`
                    );
                  } catch (err) {
                    setStatusMsg(err instanceof Error ? err.message : "Automation scan failed.");
                  }
                }}
                className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 font-semibold text-indigo-700 hover:bg-indigo-100"
              >
                <Play className="h-3 w-3" />
                Run Scan Now
              </button>
            </div>
            <div>
              <label className="mb-1 block font-semibold text-slate-700">Title</label>
              <input
                type="text"
                required
                minLength={3}
                value={newDisruption.title}
                onChange={(e) => setNewDisruption({ ...newDisruption, title: e.target.value })}
                placeholder="e.g. Red Line Maintenance Delay"
                className="w-full rounded-xl border border-slate-200 px-3 py-2 outline-none focus:border-indigo-500"
              />
            </div>
            <div>
              <label className="mb-1 block font-semibold text-slate-700">Description</label>
              <textarea
                required
                minLength={3}
                rows={2}
                value={newDisruption.description}
                onChange={(e) => setNewDisruption({ ...newDisruption, description: e.target.value })}
                placeholder="Describe affected stations or service delay honestly..."
                className="w-full rounded-xl border border-slate-200 px-3 py-2 outline-none focus:border-indigo-500"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Source Type</label>
                <select
                  value={newDisruption.source_type}
                  onChange={(e) =>
                    setNewDisruption({
                      ...newDisruption,
                      source_type: e.target.value as "admin_notice" | "verified_feed" | "simulated",
                    })
                  }
                  className="w-full rounded-xl border border-slate-200 bg-white px-2.5 py-2"
                >
                  <option value="admin_notice">Admin Notice</option>
                  <option value="verified_feed">Verified Feed</option>
                  <option value="simulated">Simulated</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Severity</label>
                <select
                  value={newDisruption.severity}
                  onChange={(e) =>
                    setNewDisruption({
                      ...newDisruption,
                      severity: e.target.value as "low" | "medium" | "high" | "critical",
                    })
                  }
                  className="w-full rounded-xl border border-slate-200 bg-white px-2.5 py-2"
                >
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                  <option value="critical">Critical</option>
                </select>
              </div>
            </div>
            <div>
              <label className="mb-1 block font-semibold text-slate-700">Affected Modes</label>
              <div className="flex flex-wrap gap-1.5">
                {(["metro", "bus", "mmts", "train"] as TransitMode[]).map((m) => {
                  const active = newDisruption.affected_modes.includes(m);
                  return (
                    <button
                      key={m}
                      type="button"
                      onClick={() =>
                        setNewDisruption({
                          ...newDisruption,
                          affected_modes: active
                            ? newDisruption.affected_modes.filter((x) => x !== m)
                            : [...newDisruption.affected_modes, m],
                        })
                      }
                      className={`rounded-lg px-2.5 py-1 text-[11px] font-bold uppercase ${
                        active ? "bg-amber-600 text-white" : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {m}
                    </button>
                  );
                })}
              </div>
            </div>
            <div>
              <label className="mb-1 block font-semibold text-slate-700">
                Affected Route IDs (comma-separated, optional)
              </label>
              <input
                type="text"
                value={newDisruption.affected_route_ids}
                onChange={(e) => setNewDisruption({ ...newDisruption, affected_route_ids: e.target.value })}
                placeholder="e.g. R_METRO_RED"
                className="w-full rounded-xl border border-slate-200 px-3 py-2 outline-none focus:border-indigo-500"
              />
            </div>
            <div>
              <label className="mb-1 block font-semibold text-slate-700">
                Affected Stop IDs (comma-separated, optional)
              </label>
              <input
                type="text"
                value={newDisruption.affected_stop_ids}
                onChange={(e) => setNewDisruption({ ...newDisruption, affected_stop_ids: e.target.value })}
                placeholder="e.g. HYD_AMEERPET"
                className="w-full rounded-xl border border-slate-200 px-3 py-2 outline-none focus:border-indigo-500"
              />
            </div>
            <div>
              <label className="mb-1 block font-semibold text-slate-700">Expected Impact (optional)</label>
              <input
                type="text"
                value={newDisruption.expected_impact}
                onChange={(e) => setNewDisruption({ ...newDisruption, expected_impact: e.target.value })}
                placeholder="e.g. 15-20 min delays between 08:00 and 11:00 IST"
                className="w-full rounded-xl border border-slate-200 px-3 py-2 outline-none focus:border-indigo-500"
              />
            </div>
            <button
              type="submit"
              className="w-full rounded-xl bg-amber-600 py-2 font-bold text-white hover:bg-amber-700"
            >
              Publish &amp; Alert Affected Commuters
            </button>
          </form>

          <div className="space-y-2.5 rounded-2xl border border-slate-200 bg-white p-4 text-xs shadow-xs lg:col-span-7">
            <h3 className="font-bold text-slate-900">Disruption Records ({disruptions.length})</h3>
            {disruptions.length === 0 ? (
              <p className="rounded-xl bg-slate-50 p-4 text-slate-500">
                No disruption notices recorded yet.
              </p>
            ) : (
              disruptions.map((d) => (
                <div
                  key={d.disruption_id}
                  className={`rounded-xl border p-3 ${
                    d.active ? "border-amber-200 bg-amber-50/50" : "border-slate-200 bg-slate-50 opacity-75"
                  }`}
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[10px] font-bold text-white">
                          {d.source_type === "verified_feed"
                            ? "Verified Feed"
                            : d.source_type === "simulated"
                            ? "Simulated"
                            : "Admin Notice"}
                        </span>
                        <span className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-bold uppercase text-rose-700">
                          {d.severity}
                        </span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                            d.active ? "bg-emerald-100 text-emerald-700" : "bg-slate-200 text-slate-600"
                          }`}
                        >
                          {d.active ? "Active" : "Resolved"}
                        </span>
                      </div>
                      <div className="mt-1 font-bold text-slate-900">{d.title}</div>
                      <p className="mt-0.5 text-slate-600">{d.description}</p>
                      {(d.affected_modes.length > 0 || d.affected_route_ids.length > 0 || d.affected_stop_ids.length > 0) && (
                        <p className="mt-1 text-[11px] text-slate-500">
                          Targets:{" "}
                          {[...d.affected_modes, ...d.affected_route_ids, ...d.affected_stop_ids].join(", ")}
                        </p>
                      )}
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      <button
                        type="button"
                        onClick={async () => {
                          await transitApi.adminUpdateDisruption(token, d.disruption_id, {
                            active: !d.active,
                          });
                          await loadAdminData(token, true);
                        }}
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                      >
                        {d.active ? "Resolve" : "Reopen"}
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          await transitApi.adminDeleteDisruption(token, d.disruption_id);
                          await loadAdminData(token, true);
                        }}
                        className="rounded-lg border border-rose-200 bg-white p-1.5 text-rose-600 hover:bg-rose-50"
                        title="Delete disruption"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {subTab === "account" && (
        <div className="max-w-lg rounded-2xl border border-slate-200 bg-white p-5 shadow-xs text-xs">
          <div className="mb-3 flex items-center gap-2 font-bold text-slate-900">
            <ShieldCheck className="h-4 w-4 text-indigo-600" />
            <span>Admin Account Details</span>
          </div>
          {adminProfile?.is_env_admin ? (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-amber-900">
              You are signed in using the master <code className="rounded bg-amber-100 px-1">ADMIN_PASSWORD</code> environment variable.
              Update <code className="rounded bg-amber-100 px-1">ADMIN_PASSWORD</code> in your server environment configuration to rotate the master administrator password.
            </div>
          ) : (
            <form onSubmit={handleSaveAdminProfile} className="space-y-3">
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Admin Name</label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={profName}
                  onChange={(e) => setProfName(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-indigo-500"
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Admin Username</label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={profUsername}
                  onChange={(e) => setProfUsername(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-indigo-500"
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-slate-700">Admin Email</label>
                <input
                  type="email"
                  required
                  value={profEmail}
                  onChange={(e) => setProfEmail(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-indigo-500"
                />
              </div>
              <div className="border-t border-slate-100 pt-3">
                <p className="mb-2 font-semibold text-slate-600">Change Admin Password (Optional)</p>
                <div className="space-y-2">
                  <input
                    type="password"
                    value={profCurrentPass}
                    onChange={(e) => setProfCurrentPass(e.target.value)}
                    placeholder="Current password"
                    autoComplete="current-password"
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-indigo-500"
                  />
                  <input
                    type="password"
                    value={profNewPass}
                    onChange={(e) => setProfNewPass(e.target.value)}
                    placeholder="New password (min 6 chars)"
                    autoComplete="new-password"
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-indigo-500"
                  />
                </div>
              </div>
              <button
                type="submit"
                className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2 text-xs font-bold text-white hover:bg-slate-800"
              >
                <Save className="h-3.5 w-3.5" />
                Save Admin Changes
              </button>
            </form>
          )}
        </div>
      )}
    </div>
  );
}
