import { useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { Check, Compass, Copy, MapPin, X } from "lucide-react";
import { stopNameByLang } from "../i18n/labels";
import { SpeakDirectionsButton } from "./VoiceControls";
import type { Language, PlanResult, RouteOption } from "../types/transit";

interface TouristModeModalProps {
  open: boolean;
  plan: PlanResult | null;
  option: RouteOption | null;
  lang: Language;
  onClose: () => void;
}

export function TouristModeModal({ open, plan, option, lang, onClose }: TouristModeModalProps) {
  const [copied, setCopied] = useState(false);

  if (!open || !plan || !option || !plan.origin || !plan.destination) return null;

  const shareUrl = `${window.location.origin}/?from=${encodeURIComponent(
    plan.origin.stop_id
  )}&to=${encodeURIComponent(plan.destination.stop_id)}&opt=${encodeURIComponent(
    option.option_id
  )}&lang=${lang}`;

  const stepsText = option.legs
    .map((lg, i) => {
      const instr =
        lang === "te"
          ? lg.instruction_te
          : lang === "hi"
          ? lg.instruction_hi
          : lg.instruction_en;
      return `Step ${i + 1}: ${instr}`;
    })
    .join(" ");

  const handleCopy = async () => {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(shareUrl);
      } else {
        const el = document.createElement("textarea");
        el.value = shareUrl;
        el.style.position = "fixed";
        el.style.opacity = "0";
        document.body.appendChild(el);
        el.focus();
        el.select();
        document.execCommand("copy");
        document.body.removeChild(el);
      }
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Fallback prompt if clipboard is completely blocked
      window.prompt("Copy this shareable trip link:", shareUrl);
    }
  };

  return (
    <div className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/75 p-4 backdrop-blur-xs">
      <div className="mx-auto max-w-3xl rounded-3xl border-2 border-indigo-300 bg-white p-6 shadow-2xl">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-4">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-indigo-600 text-white">
              <Compass className="h-6 w-6" />
            </div>
            <div>
              <div className="text-xs font-extrabold uppercase tracking-wider text-indigo-600">
                Tourist Mode · Simple & Large View
              </div>
              <h2 className="text-xl font-extrabold text-slate-950">
                {stopNameByLang(plan.origin, lang)} → {stopNameByLang(plan.destination, lang)}
              </h2>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <SpeakDirectionsButton text={stepsText} lang={lang} label="Read Aloud" />
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-slate-200 p-2 text-slate-700 hover:bg-slate-100"
              aria-label="Close Tourist Mode"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* High-Contrast Summary Bar */}
        <div className="mt-4 grid grid-cols-3 gap-3 rounded-2xl bg-slate-900 p-4 text-center text-white">
          <div>
            <div className="text-xs uppercase text-slate-300">Total Time</div>
            <div className="text-2xl font-extrabold">{option.total_time_mins} min</div>
          </div>
          <div>
            <div className="text-xs uppercase text-slate-300">Est. Fare</div>
            <div className="text-2xl font-extrabold text-emerald-400">
              ₹{Math.round(option.total_fare_inr)}
            </div>
          </div>
          <div>
            <div className="text-xs uppercase text-slate-300">Changes</div>
            <div className="text-2xl font-extrabold">{option.transfers}</div>
          </div>
        </div>

        <div className="mt-5 grid grid-cols-1 gap-6 md:grid-cols-12">
          {/* Large Simple Steps */}
          <div className="space-y-3 md:col-span-8">
            {option.legs.map((lg, idx) => {
              const instr =
                lang === "te"
                  ? lg.instruction_te
                  : lang === "hi"
                  ? lg.instruction_hi
                  : lg.instruction_en;
              return (
                <div
                  key={lg.leg_index}
                  className="rounded-2xl border-2 border-slate-200 bg-slate-50 p-4"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className="rounded-lg px-3 py-1 text-xs font-extrabold uppercase text-white"
                      style={{ backgroundColor: lg.color }}
                    >
                      Step {idx + 1} · {lg.mode}
                    </span>
                    <span className="text-base font-extrabold text-slate-900">
                      {lg.fare_inr > 0 ? `₹${Math.round(lg.fare_inr)}` : "₹0"}
                    </span>
                  </div>
                  <p className="mt-2.5 text-lg font-semibold leading-snug text-slate-900">{instr}</p>
                  {lg.from_stop.landmark && (
                    <p className="mt-1.5 inline-flex items-center gap-1 text-sm text-slate-600">
                      <MapPin className="h-4 w-4 text-indigo-600" />
                      <span>Landmark: {lg.from_stop.landmark}</span>
                    </p>
                  )}
                </div>
              );
            })}
          </div>

          {/* Shareable Trip Card + QR Code */}
          <div className="flex flex-col items-center justify-between rounded-2xl border-2 border-indigo-200 bg-indigo-50/50 p-4 text-center md:col-span-4">
            <div>
              <div className="text-xs font-extrabold uppercase tracking-wide text-indigo-900">
                Shareable Trip Card
              </div>
              <p className="mt-1 text-xs text-slate-600">
                Scan QR on another phone to open this exact route
              </p>
              <div className="mt-4 inline-block rounded-2xl bg-white p-3 shadow-sm ring-1 ring-indigo-100">
                <QRCodeSVG value={shareUrl} size={152} level="M" />
              </div>
            </div>

            <div className="mt-4 w-full space-y-2">
              <div className="rounded-xl bg-white p-2 text-[11px] font-medium text-slate-700 ring-1 ring-slate-200">
                {option.modes_used.map((m) => m.toUpperCase()).join(" → ")} · ₹
                {Math.round(option.total_fare_inr)}
              </div>
              <input
                type="text"
                readOnly
                value={shareUrl}
                onFocus={(e) => e.currentTarget.select()}
                aria-label="Shareable trip link"
                className="w-full rounded-lg border border-indigo-200 bg-white px-2 py-1 text-[10px] text-slate-600 outline-none"
              />
              <button
                type="button"
                onClick={handleCopy}
                className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-indigo-600 px-3 py-2 text-xs font-bold text-white hover:bg-indigo-700"
              >
                {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                <span>{copied ? "Link Copied!" : "Copy Share Link"}</span>
              </button>
              <a
                href={shareUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex w-full items-center justify-center rounded-xl border border-indigo-200 bg-white px-3 py-1.5 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-50"
              >
                Open Trip Link
              </a>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
