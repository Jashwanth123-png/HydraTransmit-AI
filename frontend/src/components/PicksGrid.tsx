import { Award, Clock, Coins, Repeat } from "lucide-react";
import { UI_LABELS } from "../i18n/labels";
import type { Language, PickSummary, RouteOption } from "../types/transit";

interface PicksGridProps {
  picks: Record<string, PickSummary>;
  options: RouteOption[];
  selectedOptionId: string;
  lang: Language;
  onSelectOption: (optionId: string) => void;
}

const PICK_ORDER: Array<{
  key: "fastest" | "cheapest" | "fewest_transfers" | "balanced";
  icon: typeof Clock;
  accent: string;
}> = [
  { key: "fastest", icon: Clock, accent: "border-blue-200 bg-blue-50/70 text-blue-700" },
  { key: "cheapest", icon: Coins, accent: "border-emerald-200 bg-emerald-50/70 text-emerald-700" },
  { key: "fewest_transfers", icon: Repeat, accent: "border-purple-200 bg-purple-50/70 text-purple-700" },
  { key: "balanced", icon: Award, accent: "border-amber-200 bg-amber-50/70 text-amber-800" },
];

export function PicksGrid({
  picks,
  options,
  selectedOptionId,
  lang,
  onSelectOption,
}: PicksGridProps) {
  const t = UI_LABELS[lang];
  const optionMap = new Map(options.map((o) => [o.option_id, o]));
  const pickList = PICK_ORDER.filter((p) => picks[p.key]);

  if (pickList.length === 0) return null;

  return (
    <div>
      <h2 className="mb-2 text-sm font-bold tracking-tight text-slate-900">{t.picksHeading}</h2>
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
        {pickList.map(({ key, icon: Icon, accent }) => {
          const pick = picks[key];
          const opt = optionMap.get(pick.option_id);
          if (!opt) return null;
          const isSelected = opt.option_id === selectedOptionId;
          const label = lang === "te" ? pick.label_te : lang === "hi" ? pick.label_hi : pick.label_en;
          const why = lang === "te" ? pick.why_te : lang === "hi" ? pick.why_hi : pick.why_en;

          return (
            <button
              key={key}
              type="button"
              onClick={() => onSelectOption(opt.option_id)}
              className={`rounded-2xl border p-3 text-left transition ${
                isSelected
                  ? "border-indigo-600 bg-white ring-2 ring-indigo-500/25 shadow-md"
                  : "border-slate-200 bg-white hover:border-indigo-300 shadow-xs"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${accent}`}>
                  <Icon className="h-3 w-3" />
                  {label}
                </span>
                <span className="text-xs font-bold text-slate-900">
                  {opt.total_time_mins} {t.mins} · ₹{Math.round(opt.total_fare_inr)}
                </span>
              </div>
              <p className="mt-2 text-xs leading-relaxed text-slate-600">{why}</p>
            </button>
          );
        })}
      </div>
    </div>
  );
}
