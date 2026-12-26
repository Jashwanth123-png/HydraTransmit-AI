import { useState } from "react";
import { AlertTriangle, Bell, Bookmark, ChevronDown, ChevronUp, Compass, Flag, MapPin, MessageSquarePlus, Repeat } from "lucide-react";
import { UI_LABELS, stopNameByLang } from "../i18n/labels";
import { SpeakDirectionsButton } from "./VoiceControls";
import type { Language, PlanResult, RouteOption } from "../types/transit";

interface RouteStepsProps {
  plan: PlanResult;
  selectedOption: RouteOption | null;
  lang: Language;
  onFocusLeg?: (legIndex: number) => void;
  onSaveTrip?: (opts?: {
    departure_at?: string | null;
    auto_remind?: boolean;
    remind_10m_enabled?: boolean;
  }) => void;
  onOpenFeedback?: () => void;
  onOpenTouristMode?: () => void;
  savedJustNow?: boolean;
}

function defaultDepartureInputValue(): string {
  const dt = new Date(Date.now() + 2 * 60 * 60 * 1000);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}T${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
}

export function RouteSteps({
  plan,
  selectedOption,
  lang,
  onFocusLeg,
  onSaveTrip,
  onOpenFeedback,
  onOpenTouristMode,
  savedJustNow,
}: RouteStepsProps) {
  const t = UI_LABELS[lang];
  const [expandedLeg, setExpandedLeg] = useState<number | null>(null);
  const [savePanelOpen, setSavePanelOpen] = useState(false);
  const [departureInput, setDepartureInput] = useState(defaultDepartureInputValue);
  const [autoRemind, setAutoRemind] = useState(true);
  const [remind10m, setRemind10m] = useState(true);

  return (
    <div className="space-y-3">
      {plan.preferred_unavailable && plan.unavailable_reason && (
        <div className="flex items-start gap-2.5 rounded-2xl border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-950">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <div>
            <div className="font-bold">{t.altRouteNotice}</div>
            <p className="mt-0.5 leading-relaxed">
              {plan.unavailable_reason[lang] || plan.unavailable_reason.en}
            </p>
          </div>
        </div>
      )}

      {selectedOption && (
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <h2 className="text-sm font-bold text-slate-900">{t.stepsHeading}</h2>
            <div className="flex flex-wrap items-center gap-2 text-xs font-semibold">
              <span className="rounded-lg bg-slate-100 px-2 py-1 text-slate-800">
                {selectedOption.total_time_mins} {t.mins}
              </span>
              <span className="rounded-lg bg-emerald-50 px-2 py-1 text-emerald-700">
                ₹{Math.round(selectedOption.total_fare_inr)}
              </span>
              <span className="rounded-lg bg-indigo-50 px-2 py-1 text-indigo-700">
                {selectedOption.transfers} {t.transfers}
              </span>
              {onOpenTouristMode && (
                <button
                  type="button"
                  onClick={onOpenTouristMode}
                  className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-indigo-700 hover:bg-indigo-100"
                >
                  <Compass className="h-3.5 w-3.5" />
                  <span>Tourist QR</span>
                </button>
              )}
              {selectedOption && (
                <SpeakDirectionsButton
                  lang={lang}
                  label="Speak"
                  text={selectedOption.legs
                    .map((lg) =>
                      lang === "te"
                        ? lg.instruction_te
                        : lang === "hi"
                        ? lg.instruction_hi
                        : lg.instruction_en
                    )
                    .join(" ")}
                />
              )}
              {onSaveTrip && (
                <button
                  type="button"
                  onClick={() => setSavePanelOpen((v) => !v)}
                  className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-2.5 py-1 text-white hover:bg-indigo-700"
                >
                  <Bookmark className="h-3.5 w-3.5" />
                  <span>{savedJustNow ? "Saved!" : "Save Trip"}</span>
                </button>
              )}
              {onOpenFeedback && (
                <button
                  type="button"
                  onClick={onOpenFeedback}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-slate-700 hover:bg-slate-50"
                >
                  <MessageSquarePlus className="h-3.5 w-3.5" />
                  <span>Feedback</span>
                </button>
              )}
            </div>
          </div>

          {onSaveTrip && savePanelOpen && (
            <div className="mb-4 rounded-xl border border-indigo-200 bg-indigo-50/70 p-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 font-bold text-indigo-900">
                  <Bell className="h-3.5 w-3.5 text-indigo-600" />
                  <span>Save Journey &amp; Schedule Smart Reminders (Asia/Kolkata)</span>
                </div>
                <button
                  type="button"
                  onClick={() => setSavePanelOpen(false)}
                  className="text-[11px] font-semibold text-indigo-700 hover:underline"
                >
                  Cancel
                </button>
              </div>
              <div className="mt-2.5 grid grid-cols-1 gap-2.5 sm:grid-cols-12 sm:items-end">
                <div className="sm:col-span-5">
                  <label className="mb-1 block text-[11px] font-semibold text-slate-700">
                    Intended Departure (IST)
                  </label>
                  <input
                    type="datetime-local"
                    value={departureInput}
                    onChange={(e) => setDepartureInput(e.target.value)}
                    className="w-full rounded-lg border border-indigo-200 bg-white px-2.5 py-1.5 text-xs outline-none focus:border-indigo-500"
                  />
                </div>
                <div className="flex flex-col gap-1 sm:col-span-4">
                  <label className="flex items-center gap-1.5 text-[11px] font-medium text-slate-800">
                    <input
                      type="checkbox"
                      checked={autoRemind}
                      onChange={(e) => setAutoRemind(e.target.checked)}
                      className="rounded border-slate-300 text-indigo-600"
                    />
                    Auto-remind 30 mins before
                  </label>
                  <label className="flex items-center gap-1.5 text-[11px] font-medium text-slate-800">
                    <input
                      type="checkbox"
                      disabled={!autoRemind}
                      checked={autoRemind && remind10m}
                      onChange={(e) => setRemind10m(e.target.checked)}
                      className="rounded border-slate-300 text-indigo-600 disabled:opacity-50"
                    />
                    Also remind 10 mins before
                  </label>
                </div>
                <div className="sm:col-span-3 sm:text-right">
                  <button
                    type="button"
                    onClick={() => {
                      const depIso = departureInput ? `${departureInput}:00+05:30` : null;
                      onSaveTrip({
                        departure_at: depIso,
                        auto_remind: autoRemind,
                        remind_10m_enabled: autoRemind && remind10m,
                      });
                      setSavePanelOpen(false);
                    }}
                    className="w-full rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-bold text-white shadow-xs hover:bg-indigo-700 sm:w-auto"
                  >
                    Confirm Save
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Highlighted Boarding, Interchange & Destination Summary */}
          <div className="mb-4 grid grid-cols-1 gap-2 rounded-xl bg-slate-50 p-3 text-xs sm:grid-cols-3">
            <div className="flex items-start gap-2">
              <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
              <div>
                <div className="text-[10px] font-bold uppercase text-slate-500">{t.boardingStop}</div>
                <div className="font-semibold text-slate-900">
                  {stopNameByLang(selectedOption.boarding_stop, lang)}
                </div>
              </div>
            </div>

            <div className="flex items-start gap-2">
              <Repeat className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
              <div>
                <div className="text-[10px] font-bold uppercase text-slate-500">{t.interchangeStops}</div>
                <div className="font-semibold text-slate-900">
                  {selectedOption.interchange_stops.length > 0
                    ? selectedOption.interchange_stops.map((s) => stopNameByLang(s, lang)).join(", ")
                    : t.direct}
                </div>
              </div>
            </div>

            <div className="flex items-start gap-2">
              <Flag className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <div>
                <div className="text-[10px] font-bold uppercase text-slate-500">{t.destinationStop}</div>
                <div className="font-semibold text-slate-900">
                  {stopNameByLang(selectedOption.destination_stop, lang)}
                </div>
              </div>
            </div>
          </div>

          {/* Vertical Leg Timeline */}
          <ol className="space-y-3">
            {selectedOption.legs.map((leg) => {
              const instruction =
                lang === "te"
                  ? leg.instruction_te
                  : lang === "hi"
                  ? leg.instruction_hi
                  : leg.instruction_en;
              const routeLabel =
                lang === "te" && leg.route_name_te
                  ? leg.route_name_te
                  : lang === "hi" && leg.route_name_hi
                  ? leg.route_name_hi
                  : leg.route_name;
              const isExpanded = expandedLeg === leg.leg_index;

              return (
                <li
                  key={leg.leg_index}
                  onClick={() => onFocusLeg?.(leg.leg_index)}
                  className="relative rounded-xl border border-slate-100 bg-slate-50/70 p-3 transition hover:border-indigo-200"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span
                        className="inline-block h-3 w-3 shrink-0 rounded-full"
                        style={{ backgroundColor: leg.color }}
                      />
                      <span className="text-xs font-bold text-slate-900">{routeLabel}</span>
                      <span className="rounded bg-white px-1.5 py-0.5 text-[10px] font-semibold uppercase text-slate-600 ring-1 ring-slate-200">
                        {leg.mode}
                      </span>
                    </div>
                    <div className="text-right text-xs font-semibold text-slate-700">
                      {leg.fare_inr > 0 ? `₹${Math.round(leg.fare_inr)}` : leg.fare_note || "₹0"}
                    </div>
                  </div>

                  <p className="mt-1.5 text-xs leading-relaxed text-slate-700">{instruction}</p>

                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                    <span>
                      {leg.mode === "walk"
                        ? `${leg.walk_mins} ${t.mins} · ${leg.distance_m}m`
                        : `${leg.stop_count} ${t.stops} · ${leg.ride_mins} ${t.mins} ${t.ride} · ~${leg.wait_mins} ${t.mins} ${t.wait}`}
                    </span>

                    {leg.intermediate_stops.length > 2 && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setExpandedLeg(isExpanded ? null : leg.leg_index);
                        }}
                        className="inline-flex items-center gap-1 font-medium text-indigo-600 hover:text-indigo-800"
                      >
                        <span>
                          {isExpanded ? t.hideStops : `${leg.intermediate_stops.length} ${t.stops}`}
                        </span>
                        {isExpanded ? (
                          <ChevronUp className="h-3.5 w-3.5" />
                        ) : (
                          <ChevronDown className="h-3.5 w-3.5" />
                        )}
                      </button>
                    )}
                  </div>

                  {isExpanded && (
                    <div className="mt-2 flex flex-wrap gap-1.5 border-t border-slate-200/70 pt-2">
                      {leg.intermediate_stops.map((st, idx) => (
                        <span
                          key={`${leg.leg_index}-${st.stop_id}-${idx}`}
                          className="rounded-md bg-white px-2 py-0.5 text-[11px] text-slate-700 ring-1 ring-slate-200"
                        >
                          {idx + 1}. {stopNameByLang(st, lang)}
                        </span>
                      ))}
                    </div>
                  )}
                </li>
              );
            })}
          </ol>
        </div>
      )}
    </div>
  );
}
