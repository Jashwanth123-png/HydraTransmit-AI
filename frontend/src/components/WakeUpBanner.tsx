import { Loader2, Server } from "lucide-react";
import type { Language } from "../types/transit";
import { UI_LABELS } from "../i18n/labels";

interface WakeUpBannerProps {
  visible: boolean;
  lang: Language;
  attempt: number;
}

export function WakeUpBanner({ visible, lang, attempt }: WakeUpBannerProps) {
  if (!visible) return null;
  const t = UI_LABELS[lang];

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed inset-x-0 bottom-4 z-50 mx-auto max-w-md px-4"
    >
      <div className="flex items-start gap-3 rounded-2xl border border-indigo-200 bg-white/95 p-4 shadow-xl backdrop-blur">
        <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
          <Loader2 className="h-5 w-5 animate-spin" />
        </div>
        <div className="flex-1 text-sm">
          <div className="flex items-center gap-1.5 font-semibold text-slate-900">
            <Server className="h-4 w-4 text-indigo-600" />
            <span>{t.wakingUpTitle}</span>
          </div>
          <p className="mt-0.5 text-xs text-slate-600">{t.wakingUpDesc}</p>
          {attempt > 1 && (
            <p className="mt-1 text-[11px] font-medium text-indigo-600">
              Checking server health (attempt {attempt})...
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
