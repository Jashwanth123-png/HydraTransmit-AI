import { useState } from "react";
import { AlertOctagon, RotateCcw, Zap } from "lucide-react";
import type { Language, RouteMeta } from "../types/transit";

interface DisruptionImpact {
  has_impact: boolean;
  time_diff_mins: number;
  fare_diff_inr: number;
  transfer_diff: number;
  closed_routes: string[];
  explanation_en: string;
  explanation_te: string;
  explanation_hi: string;
}

interface DisruptionSimulatorProps {
  routes: RouteMeta[];
  closedRouteIds: string[];
  lang: Language;
  impact: DisruptionImpact | null;
  loading: boolean;
  onToggleRoute: (routeId: string) => void;
  onReset: () => void;
}

export function DisruptionSimulator({
  routes,
  closedRouteIds,
  lang,
  impact,
  loading,
  onToggleRoute,
  onReset,
}: DisruptionSimulatorProps) {
  const [open, setOpen] = useState(false);

  const keyLines = routes.filter(
    (r) =>
      r.mode === "metro" ||
      r.mode === "mmts" ||
      r.line_code.startsWith("TRAIN-") ||
      r.line_code.startsWith("RAJDHANI-") ||
      ["218D", "10H", "216", "5K", "PUSHPAK-AJ", "BUS-HYD-BLR"].includes(r.line_code)
  );

  return (
    <div className="rounded-2xl border border-rose-200 bg-white p-3.5 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setOpen(!open)}
          className="inline-flex items-center gap-1.5 text-xs font-bold text-rose-900"
        >
          <AlertOctagon className="h-4 w-4 text-rose-600" />
          <span>
            Live Disruption Simulator{" "}
            {closedRouteIds.length > 0 && `(${closedRouteIds.length} closed)`}
          </span>
        </button>

        <div className="flex items-center gap-1.5">
          {closedRouteIds.length > 0 && (
            <button
              type="button"
              onClick={onReset}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-50"
            >
              <RotateCcw className="h-3 w-3" />
              Restore All
            </button>
          )}
          <button
            type="button"
            onClick={() => setOpen(!open)}
            className="rounded-lg bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
          >
            {open ? "Hide" : "Simulate Closure"}
          </button>
        </div>
      </div>

      {impact && closedRouteIds.length > 0 && (
        <div className="mt-2.5 rounded-xl border border-rose-200 bg-rose-50 p-2.5 text-xs text-rose-950">
          <div className="flex items-center gap-1.5 font-bold">
            <Zap className="h-3.5 w-3.5 text-rose-600" />
            <span>{loading ? "Re-planning live..." : "Live Detour Summary"}</span>
          </div>
          <p className="mt-1 leading-relaxed">
            {lang === "te"
              ? impact.explanation_te
              : lang === "hi"
              ? impact.explanation_hi
              : impact.explanation_en}
          </p>
        </div>
      )}

      {open && (
        <div className="mt-3 border-t border-slate-100 pt-3">
          <p className="mb-2 text-[11px] text-slate-600">
            Click any line below to close it and immediately re-route using remaining transit services:
          </p>
          <div className="flex flex-wrap gap-1.5">
            {keyLines.map((r) => {
              const closed = closedRouteIds.includes(r.route_id);
              return (
                <button
                  key={r.route_id}
                  type="button"
                  onClick={() => onToggleRoute(r.route_id)}
                  className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold transition ${
                    closed
                      ? "border-rose-500 bg-rose-600 text-white line-through shadow-xs"
                      : "border-slate-200 bg-slate-50 text-slate-800 hover:border-rose-300"
                  }`}
                >
                  {r.line_code} ({r.mode.toUpperCase()})
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
