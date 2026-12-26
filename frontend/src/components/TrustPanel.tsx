import { useState } from "react";
import { ChevronDown, ChevronUp, Database, ShieldCheck } from "lucide-react";
import type { PlanResult, TrustTraceItem } from "../types/transit";

interface TrustPanelProps {
  plan: PlanResult | null;
  traces: TrustTraceItem[];
  sourceLabel?: string;
}

export function TrustPanel({ plan, traces, sourceLabel }: TrustPanelProps) {
  const [expanded, setExpanded] = useState(true);
  const stopRecords = plan?.source_record_ids?.stops ?? [];
  const routeRecords = plan?.source_record_ids?.routes ?? [];
  const allRecords = plan?.source_record_ids?.all_records ?? [];

  if (!plan && traces.length === 0) return null;

  return (
    <div className="rounded-2xl border border-emerald-200 bg-emerald-50/50 p-3.5 text-xs">
      <button
        type="button"
        onClick={() => setExpanded(!expanded)}
        className="flex w-full items-center justify-between gap-2 text-left"
      >
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-700" />
          <span className="font-bold text-emerald-950">
            Trust & Grounding Panel {sourceLabel ? `(${sourceLabel})` : ""}
          </span>
        </div>
        <div className="flex items-center gap-2 text-[11px] font-semibold text-emerald-800">
          <span>
            {traces.length > 0
              ? `${traces.length} tool${traces.length === 1 ? "" : "s"}`
              : `${allRecords.length} DB records`}
          </span>
          {expanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </div>
      </button>

      {expanded && (
        <div className="mt-2.5 space-y-2 border-t border-emerald-200/70 pt-2.5 text-[11px] text-slate-700">
          <p className="text-emerald-900">
            All stops, times, transfers, and INR fares come strictly from MongoDB records and the deterministic Dijkstra planner—never invented by AI.
          </p>

          {traces.length > 0 && (
            <div className="space-y-1.5">
              {traces.map((tr, idx) => (
                <div key={idx} className="rounded-xl bg-white p-2.5 ring-1 ring-emerald-200">
                  <div className="flex flex-wrap items-center justify-between gap-1 font-semibold text-slate-900">
                    <span>Tool: {tr.tool}</span>
                    <span className="text-[10px] text-emerald-700">
                      {tr.latency_ms} ms · {tr.status}
                    </span>
                  </div>
                  <div className="mt-0.5 text-[10px] text-slate-500">
                    Collections: {tr.collections.join(", ")}
                  </div>
                  <div className="mt-0.5 text-[10px] text-slate-600 break-words">
                    Record IDs ({tr.record_ids.length}): {tr.record_ids.slice(0, 10).join(", ")}
                    {tr.record_ids.length > 10 ? ` +${tr.record_ids.length - 10} more` : ""}
                  </div>
                </div>
              ))}
            </div>
          )}

          {plan && allRecords.length > 0 && (
            <div className="rounded-xl bg-white p-2.5 ring-1 ring-emerald-200">
              <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                <Database className="h-3.5 w-3.5 text-emerald-700" />
                <span>MongoDB Records Backing Current Plan ({allRecords.length})</span>
              </div>
              <div className="mt-1 text-[10px] text-slate-600">
                <span className="font-semibold">Collections:</span> cities, stops, routes, schedules, fares, transfers
              </div>
              <div className="mt-0.5 text-[10px] text-slate-600 break-words">
                <span className="font-semibold">Routes ({routeRecords.length}):</span>{" "}
                {routeRecords.join(", ") || "Walking link"}
              </div>
              <div className="mt-0.5 text-[10px] text-slate-600 break-words">
                <span className="font-semibold">Stops ({stopRecords.length}):</span>{" "}
                {stopRecords.slice(0, 10).join(", ")}
                {stopRecords.length > 10 ? ` +${stopRecords.length - 10} more` : ""}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
