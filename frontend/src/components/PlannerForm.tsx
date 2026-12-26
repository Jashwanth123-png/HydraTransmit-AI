import { useEffect, useRef, useState } from "react";
import { ArrowUpDown, LocateFixed, MapPin, Search, SlidersHorizontal, Sparkles } from "lucide-react";
import { transitApi } from "../api/client";
import { UI_LABELS, stopNameByLang } from "../i18n/labels";
import type { Language, PlannerPreferences, StopSummary, TransitMode } from "../types/transit";
import { hasGoogleMapsKey, loadGoogleMapsApi } from "../utils/googleMaps";

interface StopAutocompleteProps {
  label: string;
  placeholder: string;
  value: string;
  stopsCatalog: StopSummary[];
  lang: Language;
  onChange: (val: string) => void;
  onLocateClick?: () => void;
  locateLabel?: string;
}

function StopAutocomplete({
  label,
  placeholder,
  value,
  stopsCatalog,
  lang,
  onChange,
  onLocateClick,
  locateLabel,
}: StopAutocompleteProps) {
  const [open, setOpen] = useState(false);
  const [remoteMatches, setRemoteMatches] = useState<StopSummary[]>([]);
  const [placeMatches, setPlaceMatches] = useState<Array<{ place_id: string; description: string; main_text: string }>>([]);
  const [snapNote, setSnapNote] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const placesServiceRef = useRef<google.maps.places.PlacesService | null>(null);
  const autoServiceRef = useRef<google.maps.places.AutocompleteService | null>(null);

  useEffect(() => {
    if (!hasGoogleMapsKey()) return;
    loadGoogleMapsApi()
      .then((g) => {
        if (!autoServiceRef.current) {
          autoServiceRef.current = new g.maps.places.AutocompleteService();
        }
        if (!placesServiceRef.current) {
          placesServiceRef.current = new g.maps.places.PlacesService(document.createElement("div"));
        }
      })
      .catch(() => {
        // Silently fall back to DB autocomplete
      });
  }, []);

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, []);

  useEffect(() => {
    if (!open) return;
    let active = true;
    const q = value.trim();
    if (!q) {
      setRemoteMatches(stopsCatalog.slice(0, 12));
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const res = await transitApi.searchStops(q, undefined, controller.signal);
        if (active) setRemoteMatches(res.stops.slice(0, 8));
      } catch {
        if (controller.signal.aborted) return;
        // Fallback to local catalog filter
        const lower = q.toLowerCase();
        if (active) {
          setRemoteMatches(
            stopsCatalog
              .filter(
                (s) =>
                  s.name.toLowerCase().includes(lower) ||
                  s.name_te.includes(q) ||
                  s.name_hi.includes(q) ||
                  s.landmark.toLowerCase().includes(lower)
              )
              .slice(0, 8)
          );
        }
      }

      if (q.length >= 3 && autoServiceRef.current) {
        autoServiceRef.current.getPlacePredictions(
          { input: q, componentRestrictions: { country: "in" } },
          (preds, status) => {
            if (!active) return;
            if (status === window.google?.maps?.places?.PlacesServiceStatus.OK && preds) {
              setPlaceMatches(
                preds.slice(0, 4).map((p) => ({
                  place_id: p.place_id,
                  description: p.description,
                  main_text: p.structured_formatting?.main_text || p.description,
                }))
              );
            } else {
              setPlaceMatches([]);
            }
          }
        );
      } else if (active) {
        setPlaceMatches([]);
      }
    }, 150);
    return () => {
      active = false;
      controller.abort();
      clearTimeout(timer);
    };
  }, [value, open, stopsCatalog]);

  return (
    <div ref={containerRef} className="relative">
      <div className="mb-1 flex items-center justify-between">
        <label className="text-xs font-semibold tracking-wide text-slate-700">{label}</label>
        {onLocateClick && (
          <button
            type="button"
            onClick={onLocateClick}
            className="inline-flex items-center gap-1 text-[11px] font-medium text-indigo-600 hover:text-indigo-800"
          >
            <LocateFixed className="h-3 w-3" />
            <span>{locateLabel}</span>
          </button>
        )}
      </div>
      <div className="relative">
        <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
        <input
          type="text"
          value={value}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            onChange(e.target.value);
            setOpen(true);
          }}
          placeholder={placeholder}
          className="w-full rounded-xl border border-slate-200 bg-white py-2.5 pr-3 pl-9 text-sm text-slate-900 shadow-xs transition outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
          autoComplete="off"
        />
      </div>

      {open && (remoteMatches.length > 0 || placeMatches.length > 0) && (
        <ul className="absolute z-30 mt-1 max-h-64 w-full overflow-auto rounded-xl border border-slate-200 bg-white py-1 shadow-xl">
          {remoteMatches.map((s) => (
            <li key={s.stop_id}>
              <button
                type="button"
                onClick={() => {
                  setSnapNote(null);
                  onChange(s.name);
                  setOpen(false);
                }}
                className="flex w-full items-start justify-between gap-2 px-3 py-2 text-left text-sm hover:bg-indigo-50"
              >
                <div>
                  <div className="font-medium text-slate-900">{stopNameByLang(s, lang)}</div>
                  {lang !== "en" && <div className="text-[11px] text-slate-500">{s.name}</div>}
                  <div className="text-[11px] text-slate-500">{s.landmark}</div>
                </div>
                <div className="flex shrink-0 flex-wrap gap-1 pt-0.5">
                  {s.modes.map((m) => (
                    <span
                      key={m}
                      className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-slate-700"
                    >
                      {m}
                    </span>
                  ))}
                </div>
              </button>
            </li>
          ))}
          {placeMatches.length > 0 && (
            <li className="border-t border-slate-100 bg-slate-50 px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">
              Google Places (snaps to nearest verified hub)
            </li>
          )}
          {placeMatches.map((p) => (
            <li key={p.place_id}>
              <button
                type="button"
                onClick={() => {
                  if (!placesServiceRef.current) {
                    onChange(p.main_text);
                    setOpen(false);
                    return;
                  }
                  placesServiceRef.current.getDetails(
                    { placeId: p.place_id, fields: ["geometry", "name"] },
                    async (place, status) => {
                      const loc = place?.geometry?.location;
                      if (status === window.google?.maps?.places?.PlacesServiceStatus.OK && loc) {
                        try {
                          const nearby = await transitApi.nearbyStops(loc.lat(), loc.lng(), 3000000);
                          if (nearby.stops.length > 0) {
                            const best = nearby.stops[0];
                            onChange(best.name);
                            setSnapNote(`Google Place "${p.main_text}" → nearest transit hub: ${best.name}`);
                            setOpen(false);
                            return;
                          }
                        } catch {
                          // fallback below
                        }
                      }
                      onChange(p.main_text);
                      setOpen(false);
                    }
                  );
                }}
                className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs hover:bg-indigo-50"
              >
                <MapPin className="h-3.5 w-3.5 shrink-0 text-indigo-500" />
                <div className="min-w-0">
                  <div className="truncate font-medium text-slate-900">{p.main_text}</div>
                  <div className="truncate text-[11px] text-slate-500">{p.description}</div>
                </div>
              </button>
            </li>
          ))}
        </ul>
      )}
      {snapNote && <p className="mt-1 text-[11px] font-medium text-indigo-600">{snapNote}</p>}
    </div>
  );
}

interface PlannerFormProps {
  fromStop: string;
  toStop: string;
  preferences: PlannerPreferences;
  stopsCatalog: StopSummary[];
  lang: Language;
  loading: boolean;
  onChangeFrom: (v: string) => void;
  onChangeTo: (v: string) => void;
  onSwap: () => void;
  onChangePrefs: (p: PlannerPreferences) => void;
  onSubmit: (overrideFrom?: string, overrideTo?: string) => void;
}

const MODE_META: { mode: TransitMode; badgeClass: string }[] = [
  { mode: "metro", badgeClass: "border-blue-300 bg-blue-50 text-blue-800" },
  { mode: "train", badgeClass: "border-teal-300 bg-teal-50 text-teal-800" },
  { mode: "bus", badgeClass: "border-orange-300 bg-orange-50 text-orange-800" },
  { mode: "mmts", badgeClass: "border-purple-300 bg-purple-50 text-purple-800" },
  { mode: "walk", badgeClass: "border-slate-300 bg-slate-100 text-slate-800" },
];

export function PlannerForm({
  fromStop,
  toStop,
  preferences,
  stopsCatalog,
  lang,
  loading,
  onChangeFrom,
  onChangeTo,
  onSwap,
  onChangePrefs,
  onSubmit,
}: PlannerFormProps) {
  const t = UI_LABELS[lang];
  const [showPrefs, setShowPrefs] = useState(true);
  const [geoMsgFrom, setGeoMsgFrom] = useState<string | null>(null);
  const [geoMsgTo, setGeoMsgTo] = useState<string | null>(null);

  const toggleMode = (mode: TransitMode) => {
    const exists = preferences.allowed_modes.includes(mode);
    const next = exists
      ? preferences.allowed_modes.filter((m) => m !== mode)
      : [...preferences.allowed_modes, mode];
    if (next.length === 0) return;
    onChangePrefs({ ...preferences, allowed_modes: next });
  };

  const handleLocate = (target: "from" | "to") => {
    const setMsg = target === "from" ? setGeoMsgFrom : setGeoMsgTo;
    const applyStop = target === "from" ? onChangeFrom : onChangeTo;
    setMsg(null);
    if (!navigator.geolocation) {
      setMsg("Geolocation not supported in this browser.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const res = await transitApi.nearbyStops(pos.coords.latitude, pos.coords.longitude, 2000000);
          if (res.stops.length > 0) {
            const nearest = res.stops[0];
            applyStop(nearest.name);
            const distLabel =
              nearest.distance_km != null && nearest.distance_km >= 0.5
                ? ` (${nearest.distance_km} km away)`
                : "";
            setMsg(`Nearest hub: ${nearest.name}${distLabel}`);
          } else {
            setMsg("Could not locate any transit hub in the database.");
          }
        } catch {
          setMsg("Could not resolve nearby stop.");
        }
      },
      () => setMsg("Location permission denied; type any stop or pin on the map.")
    );
  };

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
      className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm"
    >
      <div className="space-y-3">
        <div>
          <StopAutocomplete
            label={t.fromLabel}
            placeholder={t.fromPlaceholder}
            value={fromStop}
            stopsCatalog={stopsCatalog}
            lang={lang}
            onChange={onChangeFrom}
            onLocateClick={() => handleLocate("from")}
            locateLabel={t.nearbyBtn}
          />
          {geoMsgFrom && <p className="mt-1 text-[11px] text-indigo-700">{geoMsgFrom}</p>}
        </div>

        <div className="flex items-center justify-end">
          <button
            type="button"
            onClick={onSwap}
            title={t.swap}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            <ArrowUpDown className="h-3.5 w-3.5" />
            <span>{t.swap}</span>
          </button>
        </div>

        <div>
          <StopAutocomplete
            label={t.toLabel}
            placeholder={t.toPlaceholder}
            value={toStop}
            stopsCatalog={stopsCatalog}
            lang={lang}
            onChange={onChangeTo}
            onLocateClick={() => handleLocate("to")}
            locateLabel={t.nearbyBtn}
          />
          {geoMsgTo && <p className="mt-1 text-[11px] text-indigo-700">{geoMsgTo}</p>}
        </div>
      </div>

      {/* Mode Filters */}
      <div className="mt-4">
        <div className="mb-1.5 text-xs font-semibold text-slate-700">{t.modesLabel}</div>
        <div className="flex flex-wrap gap-2">
          {MODE_META.map(({ mode, badgeClass }) => {
            const active = preferences.allowed_modes.includes(mode);
            return (
              <button
                key={mode}
                type="button"
                onClick={() => toggleMode(mode)}
                className={`rounded-full border px-3 py-1 text-xs font-semibold transition ${
                  active
                    ? badgeClass
                    : "border-slate-200 bg-white text-slate-400 line-through hover:text-slate-600"
                }`}
              >
                {t[mode]}
              </button>
            );
          })}
        </div>
      </div>

      {/* Preferences */}
      <div className="mt-4 border-t border-slate-100 pt-3">
        <button
          type="button"
          onClick={() => setShowPrefs(!showPrefs)}
          className="flex w-full items-center justify-between text-xs font-semibold text-slate-700"
        >
          <span className="inline-flex items-center gap-1.5">
            <SlidersHorizontal className="h-3.5 w-3.5 text-indigo-600" />
            {t.preferences}
          </span>
          <span className="text-indigo-600">{showPrefs ? t.hide : t.show}</span>
        </button>

        {showPrefs && (
          <div className="mt-3 grid grid-cols-2 gap-3 text-xs">
            <div>
              <label className="mb-1 block font-medium text-slate-600">{t.maxBudget}</label>
              <input
                type="number"
                min={0}
                placeholder={t.budgetPlaceholder}
                value={preferences.max_budget ?? ""}
                onChange={(e) =>
                  onChangePrefs({
                    ...preferences,
                    max_budget: e.target.value ? Number(e.target.value) : null,
                  })
                }
                className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-slate-900 outline-none focus:border-indigo-500"
              />
            </div>

            <div>
              <label className="mb-1 block font-medium text-slate-600">{t.maxTransfers}</label>
              <select
                value={preferences.max_transfers ?? ""}
                onChange={(e) =>
                  onChangePrefs({
                    ...preferences,
                    max_transfers: e.target.value === "" ? null : Number(e.target.value),
                  })
                }
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-slate-900 outline-none focus:border-indigo-500"
              >
                <option value="">{t.any}</option>
                <option value="0">0 ({t.direct})</option>
                <option value="1">1</option>
                <option value="2">2</option>
              </select>
            </div>

            <label className="flex cursor-pointer items-center gap-2 text-slate-700">
              <input
                type="checkbox"
                checked={preferences.less_walking}
                onChange={(e) => onChangePrefs({ ...preferences, less_walking: e.target.checked })}
                className="h-4 w-4 rounded border-slate-300 text-indigo-600"
              />
              <span>{t.lessWalking}</span>
            </label>

            <label className="flex cursor-pointer items-center gap-2 text-slate-700">
              <input
                type="checkbox"
                checked={preferences.use_smart_card}
                onChange={(e) => onChangePrefs({ ...preferences, use_smart_card: e.target.checked })}
                className="h-4 w-4 rounded border-slate-300 text-indigo-600"
              />
              <span>{t.smartCard}</span>
            </label>
          </div>
        )}
      </div>

      <button
        type="submit"
        disabled={loading || !fromStop.trim() || !toStop.trim()}
        className="mt-4 flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
      >
        <Sparkles className="h-4 w-4" />
        <span>{loading ? t.planning : t.findRoutes}</span>
      </button>

      {/* Quick Demo Presets */}
      <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
        <span className="font-medium">{t.quickDemos}</span>
        {[
          ["Miyapur", "Secunderabad Railway Station"],
          ["Hyderabad", "Bengaluru (Majestic / KSR)"],
          ["New Delhi (NDLS)", "Mumbai CSMT"],
          ["HITEC City", "Charminar"],
        ].map(([orig, dest]) => (
          <button
            key={`${orig}-${dest}`}
            type="button"
            onClick={() => {
              onChangeFrom(orig);
              onChangeTo(dest);
              onSubmit(orig, dest);
            }}
            className="rounded-md bg-slate-100 px-2 py-0.5 font-medium text-slate-700 hover:bg-indigo-50 hover:text-indigo-700"
          >
            {orig.split(" ")[0]} → {dest.split(" ")[0]}
          </button>
        ))}
      </div>
    </form>
  );
}
