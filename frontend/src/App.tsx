import { Suspense, lazy, useEffect, useState } from "react";
import { AlertCircle, Globe, LayoutDashboard, LogIn, LogOut, Map, MessageSquare, Moon, ShieldCheck, Sun, Ticket, BookmarkCheck, User as UserIcon } from "lucide-react";
import {
  clearStoredUserSession,
  getStoredUserToken,
  transitApi,
} from "./api/client";
import { AuthPage, type AdminSessionProfile } from "./components/AuthPage";
import { ComparisonTable } from "./components/ComparisonTable";
import { ChatAssistant } from "./components/ChatAssistant";
import { Dashboard } from "./components/Dashboard";
import { DisruptionSimulator } from "./components/DisruptionSimulator";
import { FeedbackModal } from "./components/FeedbackModal";
import { LandingPage } from "./components/LandingPage";
import { PicksGrid } from "./components/PicksGrid";
import { PlannerForm } from "./components/PlannerForm";
import { RouteSteps } from "./components/RouteSteps";
import { SavedWorkspace } from "./components/SavedWorkspace";
import { TransitMap } from "./components/TransitMap";
import { UserProfileModal } from "./components/UserProfileModal";
import { WakeUpBanner } from "./components/WakeUpBanner";

const AdminPortal = lazy(() =>
  import("./components/AdminPortal").then((m) => ({ default: m.AdminPortal }))
);
const TouristModeModal = lazy(() =>
  import("./components/TouristModeModal").then((m) => ({ default: m.TouristModeModal }))
);
import { UI_LABELS } from "./i18n/labels";
import type {
  Language,
  PlanResult,
  PlannerPreferences,
  RouteMeta,
  SavedJourney,
  StopSummary,
  TicketingDoc,
  UserProfile,
} from "./types/transit";

type ActiveTab = "dashboard" | "planner" | "chat" | "ticketing" | "saved" | "admin";
type ViewMode = "landing" | "auth" | "app";

function resolveInitialTab(): ActiveTab {
  const params = new URLSearchParams(window.location.search);
  if (params.get("from") && params.get("to")) return "planner";
  return "dashboard";
}

function resolveInitialView(): ViewMode {
  const path = window.location.pathname;
  const params = new URLSearchParams(window.location.search);
  if (path === "/login" || path === "/signup") return "auth";
  if (
    (path === "/dashboard" || path === "/app") &&
    !getStoredUserToken() &&
    !sessionStorage.getItem("hydratransit_admin_token")
  ) {
    return "auth";
  }
  if (params.get("from") && params.get("to") && !getStoredUserToken()) return "auth";
  // Always open the Landing Page first on root link or any unauthenticated entry.
  return "landing";
}

interface SharedTripParams {
  from: string;
  to: string;
  opt: string | null;
  lang: Language | null;
}

function readInitialSharedTrip(): SharedTripParams | null {
  const params = new URLSearchParams(window.location.search);
  const from = params.get("from");
  const to = params.get("to");
  if (!from || !to) return null;
  const qLang = params.get("lang");
  return {
    from,
    to,
    opt: params.get("opt"),
    lang: qLang === "en" || qLang === "te" || qLang === "hi" ? qLang : null,
  };
}

export function App() {
  const [sharedTripParams, setSharedTripParams] = useState<SharedTripParams | null>(readInitialSharedTrip);
  const [viewMode, setViewMode] = useState<ViewMode>(resolveInitialView);
  const [authActor, setAuthActor] = useState<"commuter" | "admin">("commuter");
  const [authInitialMode, setAuthInitialMode] = useState<"login" | "register">(
    window.location.pathname === "/signup" ? "register" : "login"
  );
  const [authNotice, setAuthNotice] = useState<string | null>(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("from") && params.get("to")) {
      return "Please sign in to view the shared journey and open the planner.";
    }
    return null;
  });
  const [pendingTab, setPendingTab] = useState<ActiveTab>(resolveInitialTab);
  // Never trust cached localStorage profile before /api/auth/me verifies the token.
  const [user, setUser] = useState<UserProfile | null>(null);
  const [adminSession, setAdminSession] = useState<AdminSessionProfile | null>(null);
  const [authChecking, setAuthChecking] = useState<boolean>(() =>
    Boolean(getStoredUserToken() || sessionStorage.getItem("hydratransit_admin_token"))
  );
  const [lang, setLang] = useState<Language>("en");
  const [darkMode, setDarkMode] = useState<boolean>(() => {
    try {
      return localStorage.getItem("hydratransit_theme") === "dark";
    } catch {
      return false;
    }
  });

  useEffect(() => {
    document.documentElement.classList.toggle("dark", darkMode);
    try {
      localStorage.setItem("hydratransit_theme", darkMode ? "dark" : "light");
    } catch {
      // Ignore storage errors
    }
  }, [darkMode]);
  const [activeTab, setActiveTab] = useState<ActiveTab>(resolveInitialTab);
  const [serverReady, setServerReady] = useState(false);
  const [wakeAttempt, setWakeAttempt] = useState(1);

  const [stopsCatalog, setStopsCatalog] = useState<StopSummary[]>([]);
  const [routesMeta, setRoutesMeta] = useState<RouteMeta[]>([]);
  const [ticketingDocs, setTicketingDocs] = useState<TicketingDoc[]>([]);

  const [fromStop, setFromStop] = useState("Miyapur");
  const [toStop, setToStop] = useState("Secunderabad Railway Station");
  const [preferences, setPreferences] = useState<PlannerPreferences>({
    allowed_modes: ["metro", "bus", "mmts", "train", "walk"],
    max_budget: null,
    less_walking: false,
    max_transfers: null,
    closed_route_ids: [],
    closed_modes: [],
    use_smart_card: false,
  });

  const [loadingPlan, setLoadingPlan] = useState(false);
  const [planError, setPlanError] = useState<string | null>(null);
  const [planResult, setPlanResult] = useState<PlanResult | null>(null);
  const [selectedOptionId, setSelectedOptionId] = useState<string>("OPT_1");
  const [focusedLegIndex, setFocusedLegIndex] = useState<number | null>(null);
  const [pinFeedback, setPinFeedback] = useState<string | null>(null);
  const [savedJustNow, setSavedJustNow] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [touristOpen, setTouristOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [disruptionImpact, setDisruptionImpact] = useState<{
    has_impact: boolean;
    time_diff_mins: number;
    fare_diff_inr: number;
    transfer_diff: number;
    closed_routes: string[];
    explanation_en: string;
    explanation_te: string;
    explanation_hi: string;
  } | null>(null);
  const [disruptionLoading, setDisruptionLoading] = useState(false);

  const t = UI_LABELS[lang];

  // Poll /api/health until Render wakes up, then preload stops & ticketing
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;

    const checkHealth = async (attempt: number) => {
      try {
        await transitApi.health();
        if (cancelled) return;
        setServerReady(true);
        const [stopsRes, tktRes, metaRes] = await Promise.all([
          transitApi.searchStops(""),
          transitApi.ticketing(),
          transitApi.meta(),
        ]);
        if (!cancelled) {
          setStopsCatalog(stopsRes.stops);
          setTicketingDocs(tktRes.ticketing);
          setRoutesMeta(metaRes.routes);
        }
        const savedAdminToken = sessionStorage.getItem("hydratransit_admin_token");
        if (savedAdminToken) {
          try {
            const prof = await transitApi.adminGetProfile(savedAdminToken);
            if (!cancelled) {
              setAdminSession(prof.admin);
              if (window.location.pathname === "/dashboard" || window.location.pathname === "/app") {
                setActiveTab("admin");
                setViewMode("app");
              }
            }
          } catch {
            sessionStorage.removeItem("hydratransit_admin_token");
            if (!cancelled) setAdminSession(null);
          }
        }

        if (getStoredUserToken()) {
          try {
            const me = await transitApi.getCurrentUser();
            if (!cancelled) {
              setUser(me.user);
              setLang(me.user.preferred_language || "en");
              // Auto-enter app if user reloaded on /dashboard or opened a shared QR trip link while authenticated
              if (
                window.location.pathname === "/dashboard" ||
                window.location.pathname === "/app" ||
                sharedTripParams
              ) {
                if (sharedTripParams) setActiveTab("planner");
                setViewMode("app");
              }
            }
          } catch {
            clearStoredUserSession();
            if (!cancelled) {
              setUser(null);
              if (!savedAdminToken && (window.location.pathname === "/dashboard" || window.location.pathname === "/app")) {
                setAuthNotice("Your session expired. Please sign in to continue.");
                setAuthInitialMode("login");
                setViewMode("auth");
                window.history.replaceState({}, "", "/login");
              } else if (!savedAdminToken) {
                setViewMode("landing");
              }
            }
          } finally {
            if (!cancelled) setAuthChecking(false);
          }
        } else {
          if (!cancelled) {
            setAuthChecking(false);
            if (!savedAdminToken && (window.location.pathname === "/dashboard" || window.location.pathname === "/app")) {
              setAuthNotice("Please sign in to access the dashboard and planner.");
              setAuthInitialMode("login");
              setViewMode("auth");
              window.history.replaceState({}, "", "/login");
            }
          }
        }
      } catch {
        if (cancelled) return;
        setWakeAttempt(attempt + 1);
        timer = setTimeout(() => checkHealth(attempt + 1), 2500);
      }
    };

    checkHealth(1);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, []);

  const runPlan = async (overrideFrom?: string, overrideTo?: string) => {
    const src = (overrideFrom ?? fromStop).trim();
    const dst = (overrideTo ?? toStop).trim();
    if (!src || !dst) return;

    setLoadingPlan(true);
    setPlanError(null);
    setFocusedLegIndex(null);
    try {
      const res = await transitApi.plan(src, dst, preferences);
      setPlanResult(res);
      if (res.picks?.balanced?.option_id) {
        setSelectedOptionId(res.picks.balanced.option_id);
      } else if (res.options.length > 0) {
        setSelectedOptionId(res.options[0].option_id);
      }
    } catch (err) {
      setPlanError(err instanceof Error ? err.message : "Failed to compute route.");
    } finally {
      setLoadingPlan(false);
    }
  };

  // Initial route load once server is ready AND authenticated (supports QR ?from=&to=&opt=&lang= deep links!)
  useEffect(() => {
    if (!serverReady || (!user && !adminSession) || viewMode !== "app" || planResult) return;
    if (sharedTripParams) {
      if (sharedTripParams.lang) {
        setLang(sharedTripParams.lang);
      }
      setFromStop(sharedTripParams.from);
      setToStop(sharedTripParams.to);
      transitApi
        .plan(sharedTripParams.from, sharedTripParams.to, preferences)
        .then((res) => {
          setPlanResult(res);
          if (res.origin) setFromStop(res.origin.name);
          if (res.destination) setToStop(res.destination.name);
          if (sharedTripParams.opt && res.options.some((o) => o.option_id === sharedTripParams.opt)) {
            setSelectedOptionId(sharedTripParams.opt);
          } else if (res.picks?.balanced?.option_id) {
            setSelectedOptionId(res.picks.balanced.option_id);
          }
          setSharedTripParams(null);
        })
        .catch(() => {});
    } else {
      runPlan();
    }
  }, [serverReady, user, adminSession, viewMode]); // eslint-disable-line react-hooks/exhaustive-deps

  const selectedOption =
    planResult?.options.find((o) => o.option_id === selectedOptionId) ??
    planResult?.options[0] ??
    null;

  const handleMapPickLocation = async (target: "from" | "to", lat: number, lng: number) => {
    try {
      const res = await transitApi.nearbyStops(lat, lng, 2000000);
      if (res.stops.length === 0) {
        setPinFeedback("No transit hub found in database.");
        return;
      }
      const nearest = res.stops[0];
      const nextFrom = target === "from" ? nearest.name : fromStop;
      const nextTo = target === "to" ? nearest.name : toStop;
      if (target === "from") setFromStop(nearest.name);
      else setToStop(nearest.name);

      const label = target === "from" ? "Origin" : "Destination";
      const distText =
        nearest.distance_km != null && nearest.distance_km >= 0.5
          ? ` (${nearest.distance_km} km away)`
          : "";
      setPinFeedback(
        `Pinned ${label} at (${lat.toFixed(3)}, ${lng.toFixed(3)}) → snapped to nearest verified hub: ${nearest.name}${distText}.`
      );

      if (nextFrom.trim() && nextTo.trim() && nextFrom.trim() !== nextTo.trim()) {
        runPlan(nextFrom, nextTo);
      }
    } catch {
      setPinFeedback("Could not resolve nearest hub for pinned map point.");
    }
  };

  const handleSaveCurrentTrip = async (opts?: {
    departure_at?: string | null;
    auto_remind?: boolean;
    remind_10m_enabled?: boolean;
  }) => {
    if (!planResult?.origin || !planResult?.destination || !selectedOption) return;
    await transitApi.saveJourney({
      from_stop_id: planResult.origin.stop_id,
      from_name: planResult.origin.name,
      to_stop_id: planResult.destination.stop_id,
      to_name: planResult.destination.name,
      preferences,
      selected_route: selectedOption,
      departure_at: opts?.departure_at ?? null,
      auto_remind: opts?.auto_remind ?? false,
      remind_10m_enabled: opts?.remind_10m_enabled ?? true,
    });
    setSavedJustNow(true);
    setTimeout(() => setSavedJustNow(false), 2500);
  };

  const handleReopenJourney = async (journey: SavedJourney) => {
    setFromStop(journey.from_name);
    setToStop(journey.to_name);
    if (journey.preferences?.allowed_modes) {
      setPreferences(journey.preferences);
    }
    setActiveTab("planner");
    try {
      const res = await transitApi.plan(
        journey.from_name,
        journey.to_name,
        journey.preferences?.allowed_modes ? journey.preferences : preferences
      );
      setPlanResult(res);
      setSelectedOptionId(res.options[0]?.option_id ?? "OPT_1");
    } catch {
      // Fallback to direct planner run
    }
  };

  const handleToggleDisruptionRoute = async (routeId: string) => {
    const exists = preferences.closed_route_ids.includes(routeId);
    const nextClosed = exists
      ? preferences.closed_route_ids.filter((r) => r !== routeId)
      : [...preferences.closed_route_ids, routeId];
    const nextPrefs = { ...preferences, closed_route_ids: nextClosed };
    setPreferences(nextPrefs);

    setDisruptionLoading(true);
    try {
      const sim = await transitApi.simulateDisruption(fromStop, toStop, nextClosed, [], nextPrefs);
      setPlanResult(sim.disrupted);
      setDisruptionImpact(nextClosed.length > 0 ? sim.impact : null);
      if (sim.disrupted.picks?.balanced?.option_id) {
        setSelectedOptionId(sim.disrupted.picks.balanced.option_id);
      } else if (sim.disrupted.options.length > 0) {
        setSelectedOptionId(sim.disrupted.options[0].option_id);
      }
    } finally {
      setDisruptionLoading(false);
    }
  };

  const handleResetDisruptions = async () => {
    const nextPrefs = { ...preferences, closed_route_ids: [], closed_modes: [] };
    setPreferences(nextPrefs);
    setDisruptionImpact(null);
    const res = await transitApi.plan(fromStop, toStop, nextPrefs);
    setPlanResult(res);
    if (res.picks?.balanced?.option_id) {
      setSelectedOptionId(res.picks.balanced.option_id);
    }
  };

  const openAuthPage = (
    mode: "login" | "register",
    targetTab: ActiveTab = "dashboard",
    actor: "commuter" | "admin" = "commuter",
    notice?: string | null
  ) => {
    setPendingTab(targetTab);
    setAuthActor(actor);
    setAuthInitialMode(actor === "admin" ? "login" : mode);
    setAuthNotice(notice ?? null);
    setViewMode("auth");
    window.history.replaceState({}, "", mode === "register" && actor === "commuter" ? "/signup" : "/login");
  };

  const openAppForUser = (tab: ActiveTab = "dashboard") => {
    if (!user && !adminSession) {
      openAuthPage("login", tab, "commuter", "Please sign in or create an account to continue.");
      return;
    }
    setActiveTab(adminSession ? (tab === "dashboard" ? "admin" : tab) : tab);
    setViewMode("app");
    window.history.replaceState({}, "", "/dashboard");
  };

  const handleLogoutUser = () => {
    clearStoredUserSession();
    try {
      sessionStorage.removeItem("hydratransit_entered");
      sessionStorage.removeItem("hydratransit_admin_token");
    } catch {
      // Ignore
    }
    setUser(null);
    setAdminSession(null);
    setPlanResult(null);
    setSavedJustNow(false);
    setAuthNotice("You have signed out.");
    setAuthActor("commuter");
    setAuthInitialMode("login");
    setViewMode("auth");
    window.history.replaceState({}, "", "/login");
  };

  const handleCommuterAuthSuccess = (loggedInUser: UserProfile) => {
    try {
      sessionStorage.removeItem("hydratransit_admin_token");
    } catch {
      // Ignore
    }
    setAdminSession(null);
    setUser(loggedInUser);
    setLang(loggedInUser.preferred_language || lang);
    setAuthNotice(null);
    setActiveTab(pendingTab === "admin" ? "dashboard" : pendingTab);
    setViewMode("app");
    window.history.replaceState({}, "", "/dashboard");
  };

  const handleAdminAuthSuccess = (admin: AdminSessionProfile, token: string) => {
    clearStoredUserSession();
    setUser(null);
    try {
      sessionStorage.setItem("hydratransit_admin_token", token);
    } catch {
      // Ignore
    }
    setAdminSession(admin);
    setAuthNotice(null);
    setActiveTab("admin");
    setViewMode("app");
    window.history.replaceState({}, "", "/dashboard");
  };

  // Strict guard: never render dashboard or inner app views unless authenticated as Commuter or Admin
  if (viewMode === "app" && !user && !adminSession) {
    if (authChecking) {
      return (
        <div className="flex min-h-screen items-center justify-center bg-slate-950 text-sm font-semibold text-slate-200">
          Verifying your session...
        </div>
      );
    }
    return (
      <>
        <WakeUpBanner visible={!serverReady} lang={lang} attempt={wakeAttempt} />
        <AuthPage
          initialActor={authActor}
          initialMode={authInitialMode}
          lang={lang}
          notice={authNotice || "Please sign in to access HydraTransit AI."}
          onSuccess={handleCommuterAuthSuccess}
          onAdminSuccess={handleAdminAuthSuccess}
          onBackLanding={() => {
            setViewMode("landing");
            window.history.replaceState({}, "", "/");
          }}
        />
      </>
    );
  }

  if (viewMode === "landing") {
    return (
      <>
        <WakeUpBanner visible={!serverReady} lang={lang} attempt={wakeAttempt} />
        <LandingPage
          lang={lang}
          user={user}
          isAdmin={Boolean(adminSession)}
          onChangeLang={setLang}
          onOpenAuth={(mode, targetTab, actor) => openAuthPage(mode, targetTab || "dashboard", actor || "commuter")}
          onOpenApp={(tab) => openAppForUser(tab || (adminSession ? "admin" : "dashboard"))}
          onLogout={handleLogoutUser}
        />
      </>
    );
  }

  if (viewMode === "auth") {
    return (
      <>
        <WakeUpBanner visible={!serverReady} lang={lang} attempt={wakeAttempt} />
        <AuthPage
          initialActor={authActor}
          initialMode={authInitialMode}
          lang={lang}
          notice={authNotice}
          onSuccess={handleCommuterAuthSuccess}
          onAdminSuccess={handleAdminAuthSuccess}
          onBackLanding={() => {
            setViewMode("landing");
            window.history.replaceState({}, "", "/");
          }}
        />
      </>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 pb-12">
      <WakeUpBanner visible={!serverReady} lang={lang} attempt={wakeAttempt} />

      {/* Top App Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <button
            type="button"
            onClick={() => {
              setViewMode("landing");
              window.history.replaceState({}, "", "/");
            }}
            className="text-left transition hover:opacity-85"
            title="Back to Landing Overview"
          >
            <div className="flex items-center gap-2">
              <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-indigo-600 text-sm font-extrabold text-white">
                HT
              </span>
              <div>
                <h1 className="text-base font-extrabold tracking-tight text-slate-900">
                  {t.appName}
                </h1>
                <p className="text-[11px] text-slate-500">{t.subtitle}</p>
              </div>
            </div>
          </button>

          <div className="flex flex-wrap items-center gap-2">
            {/* Theme Switcher */}
            <button
              type="button"
              onClick={() => setDarkMode(!darkMode)}
              title={darkMode ? "Switch to Light Mode" : "Switch to Dark Mode"}
              aria-label="Toggle color theme"
              className="inline-flex h-8 w-8 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
            >
              {darkMode ? <Sun className="h-4 w-4 text-amber-500" /> : <Moon className="h-4 w-4" />}
            </button>

            {/* Language Switcher (EN / TE / HI) */}
            <div className="inline-flex items-center rounded-xl border border-slate-200 bg-slate-50 p-0.5 text-xs font-semibold">
              <Globe className="mx-1.5 h-3.5 w-3.5 text-slate-500" />
              {(
                [
                  ["en", "EN"],
                  ["te", "తెలుగు"],
                  ["hi", "हिंदी"],
                ] as Array<[Language, string]>
              ).map(([code, label]) => (
                <button
                  key={code}
                  type="button"
                  onClick={() => setLang(code)}
                  className={`rounded-lg px-2 py-1 transition ${
                    lang === code
                      ? "bg-indigo-600 text-white shadow-xs"
                      : "text-slate-700 hover:bg-white"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            {/* Actor Account Pill */}
            {adminSession ? (
              <div className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-slate-900 px-2.5 py-1 text-xs font-semibold text-white">
                <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
                <span className="max-w-[120px] truncate">{adminSession.name || "System Admin"}</span>
                <button
                  type="button"
                  onClick={handleLogoutUser}
                  title="Sign Out"
                  className="ml-1 inline-flex items-center gap-0.5 rounded-md bg-white/10 px-1.5 py-0.5 text-[11px] text-white hover:bg-rose-600"
                >
                  <LogOut className="h-3 w-3" />
                  <span>Logout</span>
                </button>
              </div>
            ) : user ? (
              <div className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-900">
                <button
                  type="button"
                  onClick={() => setProfileOpen(true)}
                  title="Edit profile, email, language, or password"
                  className="inline-flex items-center gap-1.5 rounded-md px-1 py-0.5 transition hover:bg-indigo-100"
                >
                  <UserIcon className="h-3.5 w-3.5 text-indigo-600" />
                  <span className="max-w-[110px] truncate">{user.name}</span>
                </button>
                <button
                  type="button"
                  onClick={handleLogoutUser}
                  title="Sign Out"
                  className="ml-1 inline-flex items-center gap-0.5 rounded-md bg-white px-1.5 py-0.5 text-[11px] text-slate-700 ring-1 ring-slate-200 hover:text-rose-700"
                >
                  <LogOut className="h-3 w-3" />
                  <span>Logout</span>
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => {
                  setAuthInitialMode("login");
                  setViewMode("auth");
                }}
                className="inline-flex items-center gap-1 rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
              >
                <LogIn className="h-3.5 w-3.5" />
                <span>Sign In</span>
              </button>
            )}
          </div>
        </div>

        {/* Navigation Tabs (Strictly Role-Separated: Commuter vs Single Admin) */}
        <nav className="no-scrollbar mx-auto flex max-w-7xl gap-1 overflow-x-auto px-4 py-1.5">
          {(adminSession
            ? ([
                ["admin", t.tabAdmin, ShieldCheck],
                ["dashboard", t.tabDashboard, LayoutDashboard],
                ["planner", t.tabPlanner, Map],
              ] as Array<[ActiveTab, string, typeof Map]>)
            : ([
                ["dashboard", t.tabDashboard, LayoutDashboard],
                ["planner", t.tabPlanner, Map],
                ["chat", t.tabChat, MessageSquare],
                ["ticketing", t.tabTicketing, Ticket],
                ["saved", t.tabSaved, BookmarkCheck],
              ] as Array<[ActiveTab, string, typeof Map]>)
          ).map(([tabId, label, Icon]) => (
            <button
              key={tabId}
              type="button"
              onClick={() => setActiveTab(tabId)}
              className={`inline-flex shrink-0 items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold transition ${
                activeTab === tabId
                  ? "bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200"
                  : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{label}</span>
            </button>
          ))}
        </nav>
      </header>

      <main className="mx-auto mt-4 max-w-7xl px-4">
        {activeTab === "dashboard" && (
          <Dashboard
            lang={lang}
            user={user}
            isAdmin={Boolean(adminSession)}
            onQuickPlan={(orig, dest) => {
              setFromStop(orig);
              setToStop(dest);
              setActiveTab("planner");
              runPlan(orig, dest);
            }}
            onNavigateTab={(tab) => setActiveTab(tab)}
            onReopenJourney={handleReopenJourney}
          />
        )}

        {activeTab === "planner" && (
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <div className="space-y-4 lg:col-span-5">
              <PlannerForm
                fromStop={fromStop}
                toStop={toStop}
                preferences={preferences}
                stopsCatalog={stopsCatalog}
                lang={lang}
                loading={loadingPlan}
                onChangeFrom={setFromStop}
                onChangeTo={setToStop}
                onSwap={() => {
                  const prev = fromStop;
                  setFromStop(toStop);
                  setToStop(prev);
                }}
                onChangePrefs={setPreferences}
                onSubmit={runPlan}
              />

              {planError && (
                <div className="flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>{planError}</span>
                </div>
              )}

              {planResult && (planResult.status === "same_stop" || planResult.status === "unknown_stop" || planResult.status === "no_route") && (
                <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-950">
                  <p className="font-semibold">{planResult.message[lang] || planResult.message.en}</p>
                  {planResult.suggestions && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {[...(planResult.suggestions.origin || []), ...(planResult.suggestions.destination || [])].map(
                        (s) => (
                          <button
                            key={s.stop_id}
                            type="button"
                            onClick={() => {
                              if (!planResult.origin) setFromStop(s.name);
                              else setToStop(s.name);
                            }}
                            className="rounded-lg bg-white px-2.5 py-1 font-semibold text-indigo-700 ring-1 ring-amber-300"
                          >
                            {s.name}
                          </button>
                        )
                      )}
                    </div>
                  )}
                </div>
              )}

              {planResult && planResult.options.length > 0 && (
                <>
                  <PicksGrid
                    picks={planResult.picks}
                    options={planResult.options}
                    selectedOptionId={selectedOption?.option_id ?? ""}
                    lang={lang}
                    onSelectOption={(id) => {
                      setSelectedOptionId(id);
                      setFocusedLegIndex(null);
                    }}
                  />
                  <ComparisonTable
                    options={planResult.options}
                    selectedOptionId={selectedOption?.option_id ?? ""}
                    lang={lang}
                    onSelectOption={(id) => {
                      setSelectedOptionId(id);
                      setFocusedLegIndex(null);
                    }}
                  />
                </>
              )}
            </div>

            <div className="space-y-4 lg:col-span-7">
              <TransitMap
                selectedOption={selectedOption}
                stopsCatalog={stopsCatalog}
                lang={lang}
                focusedLegIndex={focusedLegIndex}
                onPickLocation={handleMapPickLocation}
                pinFeedback={pinFeedback}
              />
              <DisruptionSimulator
                routes={routesMeta}
                closedRouteIds={preferences.closed_route_ids}
                lang={lang}
                impact={disruptionImpact}
                loading={disruptionLoading}
                onToggleRoute={handleToggleDisruptionRoute}
                onReset={handleResetDisruptions}
              />
              {planResult && (
                <RouteSteps
                  plan={planResult}
                  selectedOption={selectedOption}
                  lang={lang}
                  onFocusLeg={setFocusedLegIndex}
                  onSaveTrip={handleSaveCurrentTrip}
                  onOpenFeedback={() => setFeedbackOpen(true)}
                  onOpenTouristMode={() => setTouristOpen(true)}
                  savedJustNow={savedJustNow}
                />
              )}
            </div>
          </div>
        )}

        {activeTab === "ticketing" && (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {ticketingDocs.map((doc) => {
              const title = lang === "te" && doc.title_te ? doc.title_te : lang === "hi" && doc.title_hi ? doc.title_hi : doc.title;
              const summary = lang === "te" && doc.summary_te ? doc.summary_te : lang === "hi" && doc.summary_hi ? doc.summary_hi : doc.summary;
              const steps = lang === "te" && doc.steps_te?.length ? doc.steps_te : lang === "hi" && doc.steps_hi?.length ? doc.steps_hi : doc.steps;
              return (
                <div key={doc.ticket_info_id} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
                  <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[10px] font-bold uppercase text-indigo-700">
                    {doc.mode}
                  </span>
                  <h2 className="mt-2 text-sm font-bold text-slate-900">{title}</h2>
                  <p className="mt-1 text-xs text-slate-600">{summary}</p>
                  <ol className="mt-3 list-decimal space-y-1.5 pl-4 text-xs text-slate-700">
                    {steps.map((s, i) => (
                      <li key={i}>{s}</li>
                    ))}
                  </ol>
                  <div className="mt-3 border-t border-slate-100 pt-2 text-[11px] text-slate-500">
                    <span className="font-semibold text-slate-700">{t.channelsLabel}</span> {doc.channels.join(" · ")}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {activeTab === "chat" && (
          <ChatAssistant
            lang={lang}
            onOpenPlanInMap={(plan, focusOptionId) => {
              setPlanResult(plan);
              if (plan.origin) setFromStop(plan.origin.name);
              if (plan.destination) setToStop(plan.destination.name);
              if (focusOptionId && plan.options.some((o) => o.option_id === focusOptionId)) {
                setSelectedOptionId(focusOptionId);
              } else if (plan.picks?.balanced?.option_id) {
                setSelectedOptionId(plan.picks.balanced.option_id);
              } else if (plan.options.length > 0) {
                setSelectedOptionId(plan.options[0].option_id);
              }
              setActiveTab("planner");
            }}
          />
        )}

        {activeTab === "saved" && (
          <SavedWorkspace
            key={user?.user_id || "guest"}
            lang={lang}
            onReopenJourney={handleReopenJourney}
          />
        )}

        {activeTab === "admin" && adminSession && (
          <Suspense fallback={<div className="p-8 text-center text-xs text-slate-500">Loading Admin Console...</div>}>
            <AdminPortal onLogout={handleLogoutUser} />
          </Suspense>
        )}
      </main>

      <FeedbackModal
        open={feedbackOpen}
        defaultTargetId={selectedOption?.route_ids_used?.[0] || null}
        onClose={() => setFeedbackOpen(false)}
      />

      {touristOpen && (
        <Suspense fallback={null}>
          <TouristModeModal
            open={touristOpen}
            plan={planResult}
            option={selectedOption}
            lang={lang}
            onClose={() => setTouristOpen(false)}
          />
        </Suspense>
      )}

      {user && (
        <UserProfileModal
          open={profileOpen}
          user={user}
          onClose={() => setProfileOpen(false)}
          onUpdated={(updated) => {
            setUser(updated);
            if (updated.preferred_language) {
              setLang(updated.preferred_language);
            }
          }}
        />
      )}
    </div>
  );
}

export default App;
