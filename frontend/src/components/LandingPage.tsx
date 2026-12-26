import {
  AlertOctagon,
  ArrowRight,
  Bot,
  Compass,
  Globe,
  LogIn,
  LogOut,
  Map,
  QrCode,
  ShieldCheck,
  Sparkles,
  TrainFront,
  UserPlus,
} from "lucide-react";
import { UI_LABELS } from "../i18n/labels";
import type { Language, UserProfile } from "../types/transit";

interface LandingPageProps {
  lang: Language;
  user: UserProfile | null;
  isAdmin?: boolean;
  onChangeLang: (lang: Language) => void;
  onOpenAuth: (mode: "login" | "register", targetTab?: "dashboard" | "planner" | "chat" | "admin", actor?: "commuter" | "admin") => void;
  onOpenApp: (tab?: "dashboard" | "planner" | "chat" | "admin") => void;
  onLogout: () => void;
}

const HERO_COPY: Record<
  Language,
  {
    badge: string;
    title: string;
    highlight: string;
    desc: string;
    ctaPrimary: string;
    ctaRegister: string;
    ctaGuest: string;
    ctaOpenApp: string;
    featuresTitle: string;
    featuresSub: string;
  }
> = {
  en: {
    badge: "Zero-Hallucination Transit AI",
    title: "Your Intelligent Journey Starts Here.",
    highlight: "Metro, Train, Bus & MMTS",
    desc: "Plan city commutes and all-India intercity journeys across 121 connected hubs. Compare fastest, cheapest, and fewest-transfer routes backed by deterministic database routing and multilingual AI.",
    ctaPrimary: "Sign In",
    ctaRegister: "Start Planning",
    ctaGuest: "Explore Features",
    ctaOpenApp: "Open Dashboard",
    featuresTitle: "Everything commuters & tourists need",
    featuresSub: "No guesswork, no invented fares — every time and rupee comes from deterministic routing.",
  },
  te: {
    badge: "జీరో-హాలూసినేషన్ రవాణా AI",
    title: "మీ స్మార్ట్ ప్రయాణం ఇక్కడే ప్రారంభమవుతుంది.",
    highlight: "మెట్రో, రైలు & బస్సు",
    desc: "వేగవంతమైన, చౌకైన మరియు తక్కువ మార్పుల ప్రయాణాలను సెకన్లలో పోల్చండి. తెలుగు, हिंदी & English లో AI సహాయంతో పాటు QR టికెట్ కార్డ్ మరియు మ్యాప్.",
    ctaPrimary: "సైన్ ఇన్",
    ctaRegister: "ప్లానింగ్ ప్రారంభించండి",
    ctaGuest: "ఫీచర్లు చూడండి",
    ctaOpenApp: "డాష్‌బోర్డ్ తెరవండి",
    featuresTitle: "ప్రయాణికులు మరియు పర్యాటకులకు అవసరమైనవన్నీ ఒకే చోట",
    featuresSub: "ప్రతి సమయం మరియు ఛార్జీ డేటాబేస్ రూటింగ్ ద్వారా లెక్కించబడుతుంది.",
  },
  hi: {
    badge: "जीरो-हैल्यूसिनेशन ट्रांजिट AI",
    title: "आपकी स्मार्ट यात्रा यहीं से शुरू होती है।",
    highlight: "मेट्रो, ट्रेन, बस और MMTS",
    desc: "सबसे तेज़, सबसे सस्ते और कम बदलाव वाले मार्ग सेकंडों में तुलना करें। हिंदी, తెలుగు और English में AI सहायक, पूरे भारत के मैप और QR ट्रिप कार्ड के साथ।",
    ctaPrimary: "साइन इन",
    ctaRegister: "प्लानिंग शुरू करें",
    ctaGuest: "फीचर्स देखें",
    ctaOpenApp: "डैशबोर्ड खोलें",
    featuresTitle: "यात्रियों और पर्यटकों की हर जरूरत एक ही प्लेटफॉर्म पर",
    featuresSub: "कोई अनुमान नहीं — हर समय और किराया डेटाबेस व रूटिंग इंजन से सत्यापित है।",
  },
};

export function LandingPage({
  lang,
  user,
  isAdmin = false,
  onChangeLang,
  onOpenAuth,
  onOpenApp,
  onLogout,
}: LandingPageProps) {
  const t = UI_LABELS[lang];
  const copy = HERO_COPY[lang];

  return (
    <div className="min-h-screen bg-slate-950 text-white">
      {/* Top Floating Nav */}
      <header className="sticky top-0 z-30 border-b border-white/10 bg-slate-950/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3.5">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-cyan-400 text-sm font-extrabold text-slate-950 shadow-lg shadow-indigo-500/30">
              HT
            </span>
            <div>
              <div className="text-sm font-extrabold tracking-tight text-white">{t.appName}</div>
              <div className="text-[11px] text-slate-400">{t.subtitle}</div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Language Switch */}
            <div className="inline-flex items-center rounded-xl border border-white/15 bg-white/5 p-0.5 text-xs font-semibold">
              <Globe className="mx-1.5 h-3.5 w-3.5 text-slate-400" />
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
                  onClick={() => onChangeLang(code)}
                  className={`rounded-lg px-2 py-1 transition ${
                    lang === code
                      ? "bg-indigo-500 text-white"
                      : "text-slate-300 hover:bg-white/10"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            {user || isAdmin ? (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => onOpenApp(isAdmin ? "admin" : "dashboard")}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-500 px-3.5 py-2 text-xs font-bold text-white shadow-lg shadow-indigo-500/25 hover:bg-indigo-400"
                >
                  <span>{isAdmin ? "Open Admin Console" : copy.ctaOpenApp}</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={onLogout}
                  className="inline-flex items-center gap-1 rounded-xl border border-white/20 bg-white/5 px-3 py-2 text-xs font-semibold text-slate-200 hover:bg-white/10"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  <span>Logout</span>
                </button>
              </div>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => onOpenAuth("login", "dashboard", "commuter")}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-white/20 bg-white/5 px-3 py-2 text-xs font-semibold text-white hover:bg-white/10"
                >
                  <LogIn className="h-3.5 w-3.5" />
                  <span>{copy.ctaPrimary}</span>
                </button>
                <button
                  type="button"
                  onClick={() => onOpenAuth("login", "admin", "admin")}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-amber-400/30 bg-amber-500/10 px-3 py-2 text-xs font-semibold text-amber-200 hover:bg-amber-500/20"
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  <span>Admin Login</span>
                </button>
                <button
                  type="button"
                  onClick={() => onOpenAuth("register", "dashboard", "commuter")}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-500 px-3.5 py-2 text-xs font-bold text-white shadow-lg shadow-indigo-500/25 hover:bg-indigo-400"
                >
                  <UserPlus className="h-3.5 w-3.5" />
                  <span>{copy.ctaRegister}</span>
                </button>
              </>
            )}
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="relative overflow-hidden">
        {/* Ambient radial glows */}
        <div className="pointer-events-none absolute -top-28 left-1/4 h-96 w-96 rounded-full bg-indigo-600/25 blur-3xl" />
        <div className="pointer-events-none absolute top-24 right-1/5 h-80 w-80 rounded-full bg-cyan-500/20 blur-3xl" />

        <div className="relative mx-auto max-w-4xl px-4 py-16 text-center lg:py-24">
          <div className="mx-auto flex flex-col items-center space-y-6">
            <div className="inline-flex items-center gap-2 rounded-full border border-indigo-400/30 bg-indigo-500/15 px-3.5 py-1 text-xs font-semibold text-indigo-200">
              <Sparkles className="h-3.5 w-3.5 text-cyan-300" />
              <span>{copy.badge}</span>
            </div>

            <h1 className="text-4xl font-extrabold tracking-tight text-white sm:text-5xl lg:text-6xl">
              {copy.title}
              <span className="mt-1 block bg-gradient-to-r from-cyan-300 via-indigo-300 to-rose-300 bg-clip-text text-2xl text-transparent sm:text-3xl lg:text-4xl">
                {copy.highlight}
              </span>
            </h1>

            <p className="max-w-2xl text-base leading-relaxed text-slate-300 sm:text-lg">
              {copy.desc}
            </p>

            {/* Primary Actions */}
            <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
              {user || isAdmin ? (
                <button
                  type="button"
                  onClick={() => onOpenApp(isAdmin ? "admin" : "dashboard")}
                  className="inline-flex items-center gap-2 rounded-2xl bg-gradient-to-r from-indigo-500 to-cyan-500 px-6 py-3.5 text-sm font-extrabold text-slate-950 shadow-xl shadow-indigo-500/30 transition hover:brightness-110"
                >
                  <span>{isAdmin ? "Open Admin Console" : copy.ctaOpenApp}</span>
                  <ArrowRight className="h-4 w-4" />
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    onClick={() => onOpenAuth("register", "dashboard", "commuter")}
                    className="inline-flex items-center gap-2 rounded-2xl bg-gradient-to-r from-indigo-500 to-cyan-400 px-6 py-3.5 text-sm font-extrabold text-slate-950 shadow-xl shadow-indigo-500/30 transition hover:brightness-110"
                  >
                    <UserPlus className="h-4 w-4" />
                    <span>{copy.ctaRegister}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onOpenAuth("login", "dashboard", "commuter")}
                    className="inline-flex items-center gap-2 rounded-2xl border border-white/20 bg-white/10 px-5 py-3.5 text-sm font-bold text-white backdrop-blur transition hover:bg-white/15"
                  >
                    <LogIn className="h-4 w-4" />
                    <span>{copy.ctaPrimary}</span>
                  </button>
                </>
              )}

              <a
                href="#features"
                className="inline-flex items-center gap-1.5 rounded-2xl border border-white/15 px-5 py-3.5 text-sm font-semibold text-slate-200 transition hover:border-cyan-400/50 hover:text-white"
              >
                <Compass className="h-4 w-4 text-cyan-300" />
                <span>{copy.ctaGuest}</span>
              </a>

              <button
                type="button"
                onClick={() => (user ? onOpenApp("chat") : onOpenAuth("login", "chat"))}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-semibold text-indigo-300 hover:text-indigo-200"
              >
                <Bot className="h-4 w-4" />
                <span>{t.tabChat} →</span>
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* Feature Showcase Grid */}
      <section id="features" className="mx-auto max-w-7xl px-4 py-14">
        <div className="mx-auto max-w-2xl text-center">
          <h2 className="text-2xl font-extrabold tracking-tight text-white sm:text-3xl">
            {copy.featuresTitle}
          </h2>
          <p className="mt-2 text-sm text-slate-400">{copy.featuresSub}</p>
        </div>

        <div className="mt-10 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[
            {
              icon: TrainFront,
              color: "text-cyan-300 bg-cyan-500/15",
              title: "4 Curated Picks with 'Why'",
              desc: "Instantly compare Fastest, Cheapest, Fewest Transfers, and Balanced routes with clear reasoning and smart-card pricing.",
            },
            {
              icon: Map,
              color: "text-indigo-300 bg-indigo-500/15",
              title: "Interactive Google Maps",
              desc: "Explore Metro lines, TGSRTC buses, MMTS rail, Express Trains, and walking links on Google Maps with Places search.",
            },
            {
              icon: Bot,
              color: "text-emerald-300 bg-emerald-500/15",
              title: "Tool-Calling AI & Trust Panel",
              desc: "Gemini calls verified DB tools in English, Telugu, or Hindi, while the Trust Panel exposes every record ID used.",
            },
            {
              icon: AlertOctagon,
              color: "text-rose-300 bg-rose-500/15",
              title: "Live Disruption Simulator",
              desc: "Simulate closing any Metro line or bus corridor and watch routes, fares, and map polylines re-plan live.",
            },
            {
              icon: QrCode,
              color: "text-amber-300 bg-amber-500/15",
              title: "Tourist Mode & QR Trip Cards",
              desc: "Switch to high-contrast large directions with landmark cues, voice read-aloud, and scannable QR trip sharing.",
            },
            {
              icon: Compass,
              color: "text-purple-300 bg-purple-500/15",
              title: "Synced Trips, Checklists & Ticketing",
              desc: "Sign in to access the dashboard, saved journeys, travel checklists, and departure reminders protected by your personal account.",
            },
          ].map((feat) => {
            const Icon = feat.icon;
            return (
              <div
                key={feat.title}
                className="rounded-2xl border border-white/10 bg-white/[0.04] p-5 transition hover:border-indigo-400/40 hover:bg-white/[0.06]"
              >
                <div className={`inline-flex h-10 w-10 items-center justify-center rounded-xl ${feat.color}`}>
                  <Icon className="h-5 w-5" />
                </div>
                <h3 className="mt-3 text-base font-bold text-white">{feat.title}</h3>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-400">{feat.desc}</p>
              </div>
            );
          })}
        </div>
      </section>

      {/* How It Works & Trust Section */}
      <section id="how-it-works" className="border-t border-white/10 bg-white/[0.02]">
        <div className="mx-auto max-w-7xl px-4 py-14">
          <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
            <div className="space-y-4 lg:col-span-7">
              <div className="text-xs font-bold uppercase tracking-wider text-cyan-300">How HydraTransit Works</div>
              <h2 className="text-2xl font-extrabold text-white">Deterministic routing meets grounded AI</h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                {[
                  ["1. Pick Any Stops", "Search stations, landmarks, cities, use GPS nearby, or pin directly on the map."],
                  ["2. Compare Options", "Multi-objective Dijkstra computes Fastest, Cheapest, Fewest Transfers & Balanced routes."],
                  ["3. Ask & Travel", "Chat or speak in EN/TE/HI, open Tourist QR mode, or simulate line disruptions."],
                ].map(([title, body]) => (
                  <div key={title} className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
                    <div className="text-sm font-bold text-white">{title}</div>
                    <p className="mt-1 text-xs leading-relaxed text-slate-400">{body}</p>
                  </div>
                ))}
              </div>
            </div>

            <div id="trust" className="rounded-3xl border border-emerald-400/25 bg-emerald-500/10 p-6 lg:col-span-5">
              <div className="flex items-center gap-2 text-sm font-extrabold text-emerald-300">
                <ShieldCheck className="h-5 w-5" />
                <span>Trust &amp; Zero-Hallucination Architecture</span>
              </div>
              <p className="mt-2 text-xs leading-relaxed text-slate-300">
                Gemini only parses natural language and calls verified MongoDB tools (`find_routes`, `get_fare`, `get_stop_info`, `get_ticketing`). Every stop, duration, and INR fare is backed by database records and exposed in the Trust Panel.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Footer CTA */}
      <footer className="border-t border-white/10 bg-slate-900/70">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-8">
          <div>
            <div className="text-base font-bold text-white">Ready to plan your next journey?</div>
            <div className="text-xs text-slate-400">{t.subtitle}</div>
            <div className="mt-2 flex flex-wrap gap-4 text-[11px] text-slate-400">
              <a href="#features" className="hover:text-white">Features</a>
              <a href="#how-it-works" className="hover:text-white">How It Works</a>
              <a href="#trust" className="hover:text-white">Data Reliability</a>
            </div>
          </div>
          <div className="flex flex-wrap gap-2.5">
            {!user && (
              <button
                type="button"
                onClick={() => onOpenAuth("register", "dashboard")}
                className="rounded-xl bg-indigo-500 px-4 py-2.5 text-xs font-bold text-white hover:bg-indigo-400"
              >
                {copy.ctaRegister}
              </button>
            )}
            <button
              type="button"
              onClick={() => (user ? onOpenApp("dashboard") : onOpenAuth("login", "dashboard"))}
              className="rounded-xl border border-white/20 bg-white/5 px-4 py-2.5 text-xs font-semibold text-white hover:bg-white/10"
            >
              {user ? copy.ctaOpenApp : copy.ctaPrimary}
            </button>
          </div>
        </div>
      </footer>
    </div>
  );
}
