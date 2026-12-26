import { UI_LABELS } from "../i18n/labels";
import type { Language, RouteOption } from "../types/transit";

interface ComparisonTableProps {
  options: RouteOption[];
  selectedOptionId: string;
  lang: Language;
  onSelectOption: (optionId: string) => void;
}

const MODE_BADGE: Record<string, string> = {
  metro: "bg-blue-100 text-blue-800",
  train: "bg-teal-100 text-teal-800",
  bus: "bg-orange-100 text-orange-800",
  mmts: "bg-purple-100 text-purple-800",
  walk: "bg-slate-100 text-slate-700",
};

export function ComparisonTable({
  options,
  selectedOptionId,
  lang,
  onSelectOption,
}: ComparisonTableProps) {
  const t = UI_LABELS[lang];
  if (options.length === 0) return null;

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-xs">
      <h2 className="mb-2.5 text-sm font-bold text-slate-900">{t.compareHeading}</h2>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-slate-100 text-[11px] uppercase tracking-wider text-slate-500">
              <th className="py-2 pr-2">{t.modes}</th>
              <th className="px-2 py-2">{t.totalTime}</th>
              <th className="px-2 py-2">{t.fare}</th>
              <th className="px-2 py-2">{t.transfers}</th>
              <th className="pl-2 py-2">{t.walkTime}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {options.map((opt) => {
              const selected = opt.option_id === selectedOptionId;
              return (
                <tr
                  key={opt.option_id}
                  onClick={() => onSelectOption(opt.option_id)}
                  className={`cursor-pointer transition ${
                    selected ? "bg-indigo-50/80 font-semibold" : "hover:bg-slate-50"
                  }`}
                >
                  <td className="py-2.5 pr-2">
                    <div className="flex flex-wrap items-center gap-1">
                      {opt.modes_used
                        .filter((m) => m !== "walk")
                        .map((m) => (
                          <span
                            key={m}
                            className={`rounded-md px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                              MODE_BADGE[m] || "bg-slate-100 text-slate-700"
                            }`}
                          >
                            {m}
                          </span>
                        ))}
                      {opt.modes_used.every((m) => m === "walk") && (
                        <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[10px] font-bold uppercase text-slate-700">
                          WALK
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="px-2 py-2.5 whitespace-nowrap text-slate-900">
                    {opt.total_time_mins} {t.mins}
                  </td>
                  <td className="px-2 py-2.5 whitespace-nowrap font-semibold text-emerald-700">
                    ₹{Math.round(opt.total_fare_inr)}
                  </td>
                  <td className="px-2 py-2.5 whitespace-nowrap text-slate-700">
                    {opt.transfers === 0 ? t.direct : opt.transfers}
                  </td>
                  <td className="pl-2 py-2.5 whitespace-nowrap text-slate-600">
                    {opt.total_walk_mins} {t.mins}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
