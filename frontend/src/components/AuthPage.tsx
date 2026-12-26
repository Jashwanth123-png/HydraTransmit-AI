import { useEffect, useState } from "react";
import { ArrowLeft, CheckCircle2, Eye, EyeOff, Lock, Mail, ShieldCheck, User } from "lucide-react";
import { setStoredUserSession, transitApi } from "../api/client";
import type { Language, UserProfile } from "../types/transit";
import { getAnonUserId } from "../utils/anonId";

export interface AdminSessionProfile {
  admin_id: string;
  name: string;
  username?: string;
  email: string;
  is_env_admin: boolean;
}

interface AuthPageProps {
  initialActor?: "commuter" | "admin";
  initialMode?: "login" | "register";
  lang: Language;
  notice?: string | null;
  onSuccess: (user: UserProfile) => void;
  onAdminSuccess: (admin: AdminSessionProfile, token: string) => void;
  onBackLanding: () => void;
}

export function AuthPage({
  initialActor = "commuter",
  initialMode = "login",
  lang,
  notice,
  onSuccess,
  onAdminSuccess,
  onBackLanding,
}: AuthPageProps) {
  const [actor, setActor] = useState<"commuter" | "admin">(initialActor);
  const [mode, setMode] = useState<"login" | "register">(initialMode);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [adminIdentifier, setAdminIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [prefLang, setPrefLang] = useState<Language>(lang);
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [otpStep, setOtpStep] = useState(false);
  const [otpEmail, setOtpEmail] = useState("");
  const [otpCode, setOtpCode] = useState("");
  const [otpMessage, setOtpMessage] = useState<string | null>(null);
  const [resendCooldown, setResendCooldown] = useState(0);

  useEffect(() => {
    setActor(initialActor);
    setMode(initialActor === "admin" ? "login" : initialMode);
    setConfirmPassword("");
    setOtpStep(false);
    setOtpCode("");
    setOtpMessage(null);
    setError(null);
  }, [initialActor, initialMode]);

  useEffect(() => {
    if (resendCooldown <= 0) return;
    const id = setInterval(() => {
      setResendCooldown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => clearInterval(id);
  }, [resendCooldown]);

  const handleCommuterSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setOtpMessage(null);

    const normalizedEmail = email.trim().toLowerCase();
    if (!normalizedEmail) {
      setError("Please enter your email address.");
      return;
    }

    if (mode === "register" && password !== confirmPassword) {
      setError("Passwords do not match. Please re-enter the same password.");
      return;
    }

    setLoading(true);
    try {
      if (mode === "register") {
        const res = await transitApi.registerUser({
          name: name.trim(),
          email: normalizedEmail,
          password,
          confirm_password: confirmPassword,
          preferred_language: prefLang,
          migrate_anon_id: getAnonUserId(),
        });
        setOtpEmail(res.email || normalizedEmail);
        setOtpCode("");
        setOtpStep(true);
        setResendCooldown(res.resend_cooldown_seconds ?? 60);
        setOtpMessage(res.message);
      } else {
        const res = await transitApi.loginUser({
          email: normalizedEmail,
          password,
        });
        setStoredUserSession(res.access_token, res.user);
        onSuccess(res.user);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Authentication failed.";
      if (msg.toLowerCase().includes("not verified")) {
        setOtpEmail(normalizedEmail);
        setOtpStep(true);
        setOtpMessage("Your email is not verified yet. Enter your 6-digit OTP or click Resend OTP.");
      }
      setError(msg);
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setOtpMessage(null);
    if (!/^\d{6}$/.test(otpCode.trim())) {
      setError("Please enter the 6-digit numeric OTP sent to your email.");
      return;
    }
    setLoading(true);
    try {
      const res = await transitApi.verifyOtp({
        email: otpEmail,
        otp: otpCode.trim(),
        migrate_anon_id: getAnonUserId(),
      });
      setStoredUserSession(res.access_token, res.user);
      onSuccess(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "OTP verification failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleResendOtp = async () => {
    if (resendCooldown > 0 || !otpEmail) return;
    setError(null);
    setOtpMessage(null);
    setLoading(true);
    try {
      const res = await transitApi.resendOtp(otpEmail);
      setResendCooldown(res.resend_cooldown_seconds ?? 60);
      setOtpMessage(res.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resend OTP.");
    } finally {
      setLoading(false);
    }
  };

  const handleAdminSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const id = adminIdentifier.trim().toLowerCase();
    if (!id) {
      setError("Please enter the admin username or email.");
      return;
    }

    setLoading(true);
    try {
      const res = await transitApi.adminLogin(password, id);
      const adminObj: AdminSessionProfile = res.admin || {
        admin_id: "ADM_DEFAULT",
        name: "System Admin",
        username: id.includes("@") ? "admin" : id,
        email: id.includes("@") ? id : "admin@hydratransit.local",
        is_env_admin: false,
      };
      onAdminSuccess(adminObj, res.access_token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid admin credentials.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-slate-950 via-indigo-950 to-slate-900 p-4">
      <div className="grid w-full max-w-4xl grid-cols-1 overflow-hidden rounded-3xl border border-white/15 bg-white shadow-2xl md:grid-cols-12">
        {/* Left Brand Showcase */}
        <div
          className={`flex flex-col justify-between p-7 text-white md:col-span-5 ${
            actor === "admin"
              ? "bg-gradient-to-br from-slate-900 via-slate-800 to-indigo-950"
              : "bg-gradient-to-br from-indigo-600 via-indigo-700 to-slate-900"
          }`}
        >
          <div>
            <button
              type="button"
              onClick={onBackLanding}
              className="inline-flex items-center gap-1.5 rounded-lg bg-white/10 px-2.5 py-1 text-xs font-semibold text-indigo-100 hover:bg-white/20"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              <span>Back to Overview</span>
            </button>

            <div className="mt-6 flex items-center gap-2.5">
              <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-white text-sm font-extrabold text-indigo-700 shadow">
                HT
              </span>
              <div>
                <h1 className="text-lg font-extrabold tracking-tight">HydraTransit AI</h1>
                <p className="text-xs text-indigo-200">
                  {actor === "admin" ? "Single Administrator Portal" : "Multi-Modal Journey Assistant"}
                </p>
              </div>
            </div>

            <p className="mt-5 text-sm leading-relaxed text-indigo-100">
              {actor === "admin"
                ? "Sign in with your administrator credentials to manage stops, routes, fares, feedback, and commuter accounts."
                : "Sign in to sync your saved journeys, travel checklists, and trip reminders securely across sessions."}
            </p>

            <ul className="mt-6 space-y-3 text-xs text-indigo-100">
              {(actor === "admin"
                ? [
                    "Manage transit stops, routes, schedules & fare slabs",
                    "Review commuter feedback & monitor AI evaluation",
                    "Edit administrator credentials & manage commuter accounts",
                  ]
                : [
                    "Plan routes across Metro, Train, Bus & MMTS",
                    "Auto-save checklists & departure reminders",
                    "Switch anytime between English, తెలుగు & हिंदी",
                  ]
              ).map((item) => (
                <li key={item} className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-cyan-300" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="mt-8 rounded-2xl bg-white/10 p-3 text-[11px] text-indigo-100 ring-1 ring-white/15">
            <div className="flex items-center gap-1.5 font-bold text-white">
              <ShieldCheck className="h-4 w-4 text-emerald-300" />
              <span>Scrypt Encrypted + Grounded AI</span>
            </div>
            <p className="mt-1 opacity-90">
              Role-separated access for Commuters and the single Admin.
            </p>
          </div>
        </div>

        {/* Right Form */}
        <div className="p-6 sm:p-8 md:col-span-7">
          {/* Actor Switcher: Commuter vs Admin */}
          <div className="mb-4 grid grid-cols-2 gap-2 rounded-2xl border border-slate-200 bg-slate-50 p-1.5 text-xs font-bold">
            <button
              type="button"
              onClick={() => {
                setActor("commuter");
                setError(null);
              }}
              className={`inline-flex items-center justify-center gap-1.5 rounded-xl py-2.5 transition ${
                actor === "commuter"
                  ? "bg-indigo-600 text-white shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <User className="h-3.5 w-3.5" />
              <span>Commuter Login</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setActor("admin");
                setMode("login");
                setConfirmPassword("");
                setError(null);
              }}
              className={`inline-flex items-center justify-center gap-1.5 rounded-xl py-2.5 transition ${
                actor === "admin"
                  ? "bg-slate-900 text-white shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              <span>Admin Login</span>
            </button>
          </div>

          {actor === "commuter" ? (
            otpStep ? (
              <div className="space-y-4">
                <div>
                  <h2 className="text-xl font-extrabold text-slate-900">Verify Your Email</h2>
                  <p className="mt-1 text-xs text-slate-500">
                    Enter the 6-digit OTP sent to <strong className="text-slate-800">{otpEmail}</strong>. Expires in 5 minutes.
                  </p>
                </div>

                {otpMessage && (
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-800">
                    {otpMessage}
                  </div>
                )}
                {error && (
                  <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800">
                    {error}
                  </div>
                )}

                <form onSubmit={handleVerifyOtp} className="space-y-3.5 text-xs">
                  <div>
                    <label className="mb-1 block font-semibold text-slate-700">6-Digit Verification OTP</label>
                    <input
                      type="text"
                      inputMode="numeric"
                      maxLength={6}
                      required
                      value={otpCode}
                      onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                      placeholder="123456"
                      className="w-full rounded-xl border border-slate-200 px-4 py-3 text-center text-lg font-extrabold tracking-[0.45em] text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
                    />
                  </div>

                  <button
                    type="submit"
                    disabled={loading || otpCode.length !== 6}
                    className="w-full rounded-xl bg-indigo-600 py-2.5 text-sm font-bold text-white shadow-sm transition hover:bg-indigo-700 disabled:opacity-50"
                  >
                    {loading ? "Verifying..." : "Verify & Activate Account"}
                  </button>
                </form>

                <div className="flex items-center justify-between pt-1 text-xs">
                  <button
                    type="button"
                    disabled={loading || resendCooldown > 0}
                    onClick={handleResendOtp}
                    className="font-semibold text-indigo-600 hover:text-indigo-800 disabled:text-slate-400"
                  >
                    {resendCooldown > 0 ? `Resend OTP in ${resendCooldown}s` : "Resend OTP"}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setOtpStep(false);
                      setError(null);
                      setOtpMessage(null);
                    }}
                    className="font-semibold text-slate-600 hover:text-slate-900"
                  >
                    Back to Sign In
                  </button>
                </div>
              </div>
            ) : (
            <>
              <div className="flex rounded-xl bg-slate-100 p-1 text-xs font-bold">
                <button
                  type="button"
                  onClick={() => {
                    setMode("login");
                    setConfirmPassword("");
                    setError(null);
                  }}
                  className={`flex-1 rounded-lg py-2 transition ${
                    mode === "login"
                      ? "bg-white text-slate-900 shadow-xs"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMode("register");
                    setConfirmPassword("");
                    setError(null);
                  }}
                  className={`flex-1 rounded-lg py-2 transition ${
                    mode === "register"
                      ? "bg-white text-slate-900 shadow-xs"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  Create Account
                </button>
              </div>

              <h2 className="mt-5 text-xl font-extrabold text-slate-900">
                {mode === "login" ? "Welcome back, commuter" : "Create your commuter account"}
              </h2>
              <p className="mt-1 text-xs text-slate-500">
                {mode === "login"
                  ? "Enter the email and password you used when creating your account."
                  : "Any saved trips in this browser will transfer automatically."}
              </p>

              {notice && (
                <div className="mt-4 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs font-medium text-indigo-800">
                  {notice}
                </div>
              )}

              <form key={`commuter-${mode}`} onSubmit={handleCommuterSubmit} className="mt-5 space-y-3.5 text-xs">
                {mode === "register" && (
                  <div>
                    <label className="mb-1 block font-semibold text-slate-700">Full Name</label>
                    <div className="relative">
                      <User className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
                      <input
                        type="text"
                        required
                        minLength={2}
                        autoComplete="name"
                        value={name}
                        onChange={(e) => setName(e.target.value)}
                        placeholder="e.g. Aarav Reddy"
                        className="w-full rounded-xl border border-slate-200 py-2.5 pr-3 pl-9 text-sm text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
                      />
                    </div>
                  </div>
                )}

                <div>
                  <label className="mb-1 block font-semibold text-slate-700">Email Address</label>
                  <div className="relative">
                    <Mail className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                      type="email"
                      required
                      autoComplete="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@example.com"
                      className="w-full rounded-xl border border-slate-200 py-2.5 pr-3 pl-9 text-sm text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
                    />
                  </div>
                </div>

                <div>
                  <label className="mb-1 block font-semibold text-slate-700">
                    Password {mode === "register" && <span className="text-slate-400">(min 6 chars)</span>}
                  </label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                      type={showPassword ? "text" : "password"}
                      required
                      minLength={mode === "register" ? 6 : 1}
                      autoComplete={mode === "register" ? "new-password" : "current-password"}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="••••••••"
                      className="w-full rounded-xl border border-slate-200 py-2.5 pr-10 pl-9 text-sm text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword(!showPassword)}
                      aria-label="Toggle password visibility"
                      className="absolute top-1/2 right-3 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                    >
                      {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                </div>

                {mode === "register" && (
                  <>
                    <div>
                      <label className="mb-1 block font-semibold text-slate-700">Confirm Password</label>
                      <div className="relative">
                        <Lock className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
                        <input
                          type={showPassword ? "text" : "password"}
                          required
                          minLength={6}
                          autoComplete="new-password"
                          value={confirmPassword}
                          onChange={(e) => setConfirmPassword(e.target.value)}
                          placeholder="••••••••"
                          className="w-full rounded-xl border border-slate-200 py-2.5 pr-3 pl-9 text-sm text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
                        />
                      </div>
                    </div>

                    <div>
                      <label className="mb-1 block font-semibold text-slate-700">Preferred Language</label>
                      <select
                        value={prefLang}
                        onChange={(e) => setPrefLang(e.target.value as Language)}
                        className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-900 outline-none focus:border-indigo-500"
                      >
                        <option value="en">English</option>
                        <option value="te">తెలుగు (Telugu)</option>
                        <option value="hi">हिंदी (Hindi)</option>
                      </select>
                    </div>
                  </>
                )}

                {error && (
                  <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 font-semibold text-rose-700">
                    {error}
                  </div>
                )}

                <button
                  type="submit"
                  disabled={loading}
                  className="w-full rounded-xl bg-indigo-600 py-3 text-sm font-bold text-white shadow-md shadow-indigo-600/20 transition hover:bg-indigo-700 disabled:opacity-50"
                >
                  {loading
                    ? mode === "login"
                      ? "Signing In..."
                      : "Sending OTP..."
                    : mode === "login"
                    ? "Sign In as Commuter"
                    : "Create Account & Send OTP"}
                </button>
              </form>
            </>
            )
          ) : (
            <>
              <h2 className="mt-2 text-xl font-extrabold text-slate-900">Administrator Sign In</h2>
              <p className="mt-1 text-xs text-slate-500">
                Enter your administrator username or email and password.
              </p>

              {notice && (
                <div className="mt-4 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs font-medium text-indigo-800">
                  {notice}
                </div>
              )}

              <form key="admin-login" onSubmit={handleAdminSubmit} className="mt-5 space-y-3.5 text-xs">
                <div>
                  <label className="mb-1 block font-semibold text-slate-700">Admin Username or Email</label>
                  <div className="relative">
                    <User className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                      type="text"
                      required
                      autoComplete="username"
                      value={adminIdentifier}
                      onChange={(e) => setAdminIdentifier(e.target.value)}
                      placeholder="admin or admin@hydratransit.local"
                      className="w-full rounded-xl border border-slate-200 py-2.5 pr-3 pl-9 text-sm text-slate-900 outline-none focus:border-slate-800 focus:ring-2 focus:ring-slate-800/15"
                    />
                  </div>
                </div>

                <div>
                  <label className="mb-1 block font-semibold text-slate-700">Admin Password</label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                      type={showPassword ? "text" : "password"}
                      required
                      autoComplete="current-password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Enter admin password"
                      className="w-full rounded-xl border border-slate-200 py-2.5 pr-10 pl-9 text-sm text-slate-900 outline-none focus:border-slate-800 focus:ring-2 focus:ring-slate-800/15"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword(!showPassword)}
                      aria-label="Toggle password visibility"
                      className="absolute top-1/2 right-3 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                    >
                      {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                </div>

                {error && (
                  <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 font-semibold text-rose-700">
                    {error}
                  </div>
                )}

                <button
                  type="submit"
                  disabled={loading}
                  className="w-full rounded-xl bg-slate-900 py-3 text-sm font-bold text-white shadow-md transition hover:bg-slate-800 disabled:opacity-50"
                >
                  {loading ? "Verifying Admin..." : "Sign In as Admin"}
                </button>
              </form>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
