import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Compass, ExternalLink, Globe, Layers, Loader2, MapPin, Maximize2 } from "lucide-react";
import { UI_LABELS, stopNameByLang } from "../i18n/labels";
import type { Language, RouteOption, StopSummary } from "../types/transit";
import { buildGoogleMapsDirectionsUrl, hasGoogleMapsKey, loadGoogleMapsApi } from "../utils/googleMaps";

interface TransitMapProps {
  selectedOption: RouteOption | null;
  stopsCatalog?: StopSummary[];
  lang: Language;
  focusedLegIndex?: number | null;
  onPickLocation?: (target: "from" | "to", lat: number, lng: number) => void;
  pinFeedback?: string | null;
}

const INDIA_CENTER = { lat: 21.7679, lng: 78.8718 };
const MODE_COLORS: Record<string, string> = {
  metro: "#2563EB",
  bus: "#D97706",
  mmts: "#7C3AED",
  train: "#0D9488",
  walk: "#475569",
};

export function TransitMap({
  selectedOption,
  stopsCatalog = [],
  lang,
  focusedLegIndex,
  onPickLocation,
  pinFeedback,
}: TransitMapProps) {
  const t = UI_LABELS[lang];
  const mapElRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<google.maps.Map | null>(null);
  const polylinesRef = useRef<google.maps.Polyline[]>([]);
  const markersRef = useRef<google.maps.Marker[]>([]);
  const pinMarkerRef = useRef<google.maps.Marker | null>(null);
  const infoWindowRef = useRef<google.maps.InfoWindow | null>(null);
  const directionsRendererRef = useRef<google.maps.DirectionsRenderer | null>(null);

  const [mapStatus, setMapStatus] = useState<"loading" | "ready" | "missing_key" | "error">(
    hasGoogleMapsKey() ? "loading" : "missing_key"
  );
  const [mapError, setMapError] = useState<string | null>(null);
  const [indiaOverview, setIndiaOverview] = useState(false);
  const [showGoogleSupp, setShowGoogleSupp] = useState(false);
  const [suppStatus, setSuppStatus] = useState<string | null>(null);
  const [geometryStatus, setGeometryStatus] = useState<string | null>(null);
  const [pinMode, setPinMode] = useState<"none" | "from" | "to">("none");

  const pinModeRef = useRef<"none" | "from" | "to">("none");
  const onPickLocationRef = useRef(onPickLocation);
  const routeBoundsRef = useRef<google.maps.LatLngBounds | null>(null);
  const geometryCacheRef = useRef<Map<string, google.maps.LatLngLiteral[]>>(new Map());
  const renderGenRef = useRef(0);

  useEffect(() => {
    pinModeRef.current = pinMode;
  }, [pinMode]);

  useEffect(() => {
    onPickLocationRef.current = onPickLocation;
  }, [onPickLocation]);

  // Initialize Google Map
  useEffect(() => {
    if (!hasGoogleMapsKey()) {
      setMapStatus("missing_key");
      return;
    }

    let cancelled = false;
    setMapStatus("loading");
    loadGoogleMapsApi()
      .then((g) => {
        if (cancelled || !mapElRef.current || mapRef.current) return;
        const map = new g.maps.Map(mapElRef.current, {
          center: INDIA_CENTER,
          zoom: 5,
          mapTypeControl: true,
          streetViewControl: false,
          fullscreenControl: true,
          zoomControl: true,
          gestureHandling: "greedy",
        });

        infoWindowRef.current = new g.maps.InfoWindow();
        directionsRendererRef.current = new g.maps.DirectionsRenderer({
          suppressMarkers: true,
          preserveViewport: true,
          polylineOptions: {
            strokeColor: "#6366F1",
            strokeOpacity: 0.45,
            strokeWeight: 4,
          },
        });

        map.addListener("click", (e: google.maps.MapMouseEvent) => {
          const mode = pinModeRef.current;
          const cb = onPickLocationRef.current;
          if (mode === "none" || !cb || !e.latLng) return;
          const lat = e.latLng.lat();
          const lng = e.latLng.lng();

          if (pinMarkerRef.current) {
            pinMarkerRef.current.setMap(null);
          }
          const marker = new g.maps.Marker({
            position: { lat, lng },
            map,
            title: mode === "from" ? "Pinned Origin" : "Pinned Destination",
            icon: {
              path: g.maps.SymbolPath.CIRCLE,
              scale: 9,
              fillColor: mode === "from" ? "#10B981" : "#E11D48",
              fillOpacity: 0.9,
              strokeColor: "#FFFFFF",
              strokeWeight: 2.5,
            },
          });
          pinMarkerRef.current = marker;
          infoWindowRef.current?.setContent(
            `<div style="font-family:Inter,sans-serif;font-size:12px;"><b>${
              mode === "from" ? "Pinned Origin" : "Pinned Destination"
            }</b><br/>(${lat.toFixed(4)}, ${lng.toFixed(4)})</div>`
          );
          infoWindowRef.current?.open(map, marker);
          setPinMode("none");
          cb(mode, lat, lng);
        });

        mapRef.current = map;
        setMapStatus("ready");
      })
      .catch((err) => {
        if (cancelled) return;
        setMapStatus("error");
        setMapError(err instanceof Error ? err.message : "Failed to initialize Google Maps.");
      });

    return () => {
      cancelled = true;
    };
  }, []);

  // Render verified DB+Dijkstra route or Whole India overview
  useEffect(() => {
    const map = mapRef.current;
    if (!map || mapStatus !== "ready" || !window.google?.maps) return;
    const g = window.google;

    // Clear existing overlays
    polylinesRef.current.forEach((p) => p.setMap(null));
    polylinesRef.current = [];
    markersRef.current.forEach((m) => m.setMap(null));
    markersRef.current = [];
    routeBoundsRef.current = null;

    if (indiaOverview || !selectedOption || selectedOption.legs.length === 0) {
      if (stopsCatalog.length > 0) {
        const bounds = new g.maps.LatLngBounds();
        const hubs = stopsCatalog.filter(
          (s) => !s.stop_id.startsWith("HYD_") || s.is_interchange
        );
        const toPlot = (hubs.length > 0 ? hubs : stopsCatalog).slice(0, 120);
        toPlot.forEach((s) => {
          const pos = { lat: s.lat, lng: s.lng };
          bounds.extend(pos);
          const isHyd = s.stop_id.startsWith("HYD_");
          const color = isHyd ? "#4F46E5" : "#0D9488";
          const marker = new g.maps.Marker({
            position: pos,
            map,
            title: stopNameByLang(s, lang),
            icon: {
              path: g.maps.SymbolPath.CIRCLE,
              scale: isHyd ? 5 : 6.5,
              fillColor: color,
              fillOpacity: 0.9,
              strokeColor: "#FFFFFF",
              strokeWeight: 1.5,
            },
          });
          marker.addListener("click", () => {
            infoWindowRef.current?.setContent(
              `<div style="font-family:Inter,sans-serif;font-size:12px;max-width:220px;">
                <b>${stopNameByLang(s, lang)}</b><br/>
                <span style="color:#475569">${s.modes.join(" · ").toUpperCase()}</span><br/>
                ${s.landmark ? `<span style="color:#64748b">${s.landmark}</span>` : ""}
              </div>`
            );
            infoWindowRef.current?.open(map, marker);
          });
          markersRef.current.push(marker);
        });
        if (!indiaOverview && !selectedOption) {
          map.setCenter(INDIA_CENTER);
          map.setZoom(5);
        } else if (!bounds.isEmpty()) {
          map.fitBounds(bounds, 40);
        }
      }
      return;
    }

    const bounds = new g.maps.LatLngBounds();
    const myGen = ++renderGenRef.current;
    const directionsService = new g.maps.DirectionsService();
    let snappedAny = false;
    let deniedDirections = false;
    let pendingSnaps = 0;
    setGeometryStatus(null);

    const finalizeBounds = () => {
      if (renderGenRef.current !== myGen) return;
      if (!bounds.isEmpty()) {
        routeBoundsRef.current = bounds;
        map.fitBounds(bounds, 48);
      }
      if (deniedDirections) {
        setGeometryStatus(
          "Directions API not enabled for this Google Maps key — showing straight stop-to-stop corridor lines. Enable 'Directions API' in Google Cloud Console to follow real roads."
        );
      } else if (snappedAny) {
        setGeometryStatus(
          "Paths snapped to real roads/transit via Google Directions · Stops, times & INR fares strictly from DB + Dijkstra."
        );
      }
    };

    const requestLegGeometry = (
      leg: RouteOption["legs"][number],
      legStops: StopSummary[],
      polyline: google.maps.Polyline
    ) => {
      if (legStops.length < 2) return;
      const first = legStops[0];
      const last = legStops[legStops.length - 1];
      const cacheKey = `${leg.mode}:${legStops.map((s) => s.stop_id).join(",")}`;
      const cached = geometryCacheRef.current.get(cacheKey);
      if (cached && cached.length >= 2) {
        polyline.setPath(cached);
        polyline.setOptions({ geodesic: false });
        cached.forEach((pt) => bounds.extend(pt));
        snappedAny = true;
        return;
      }

      const isRoadMode = leg.mode === "bus" || leg.mode === "walk";
      const req: google.maps.DirectionsRequest = {
        origin: { lat: first.lat, lng: first.lng },
        destination: { lat: last.lat, lng: last.lng },
        travelMode:
          leg.mode === "walk"
            ? g.maps.TravelMode.WALKING
            : leg.mode === "bus"
            ? g.maps.TravelMode.DRIVING
            : g.maps.TravelMode.TRANSIT,
      };

      if (isRoadMode && legStops.length > 2) {
        const mids = legStops.slice(1, -1);
        const step = Math.max(1, Math.ceil(mids.length / 20));
        req.waypoints = mids
          .filter((_, i) => i % step === 0)
          .slice(0, 20)
          .map((s) => ({
            location: { lat: s.lat, lng: s.lng },
            stopover: true,
          }));
      } else if (!isRoadMode) {
        req.transitOptions = {
          modes:
            leg.mode === "metro"
              ? [g.maps.TransitMode.SUBWAY, g.maps.TransitMode.RAIL]
              : [g.maps.TransitMode.RAIL, g.maps.TransitMode.TRAIN],
        };
      }

      pendingSnaps += 1;
      directionsService.route(req, (result, status) => {
        pendingSnaps -= 1;
        if (renderGenRef.current !== myGen) return;

        if (status === g.maps.DirectionsStatus.OK && result?.routes?.[0]?.overview_path?.length) {
          const pts = result.routes[0].overview_path.map((p) => ({
            lat: p.lat(),
            lng: p.lng(),
          }));
          geometryCacheRef.current.set(cacheKey, pts);
          polyline.setPath(pts);
          polyline.setOptions({ geodesic: false });
          pts.forEach((pt) => bounds.extend(pt));
          snappedAny = true;
        } else if (status === g.maps.DirectionsStatus.REQUEST_DENIED) {
          deniedDirections = true;
        }

        if (pendingSnaps === 0) {
          finalizeBounds();
        }
      });
    };

    selectedOption.legs.forEach((leg, idx) => {
      const legStops = [leg.from_stop, ...(leg.intermediate_stops || []), leg.to_stop];
      const pathCoords = legStops.map((s) => ({ lat: s.lat, lng: s.lng }));
      pathCoords.forEach((pt) => bounds.extend(pt));

      const color = leg.color || MODE_COLORS[leg.mode] || "#2563EB";
      const isFocused = focusedLegIndex === leg.leg_index;
      const isWalk = leg.mode === "walk";

      const polyline = new g.maps.Polyline({
        path: pathCoords,
        map,
        geodesic: true,
        strokeColor: color,
        strokeOpacity: isWalk ? 0 : isFocused ? 1 : 0.88,
        strokeWeight: isFocused ? 7 : isWalk ? 3 : 5.5,
        icons: isWalk
          ? [
              {
                icon: { path: "M 0,-1 0,1", strokeOpacity: 0.9, scale: 3, strokeColor: color },
                offset: "0",
                repeat: "12px",
              },
            ]
          : undefined,
      });

      polyline.addListener("click", (e: google.maps.PolyMouseEvent) => {
        const label =
          lang === "te"
            ? leg.instruction_te
            : lang === "hi"
            ? leg.instruction_hi
            : leg.instruction_en;
        infoWindowRef.current?.setContent(
          `<div style="font-family:Inter,sans-serif;font-size:12px;max-width:240px;">
            <b>${leg.route_name}</b> (${leg.mode.toUpperCase()})<br/>
            <span>${label}</span>
          </div>`
        );
        if (e.latLng) {
          infoWindowRef.current?.setPosition(e.latLng);
          infoWindowRef.current?.open(map);
        }
      });

      polylinesRef.current.push(polyline);
      requestLegGeometry(leg, legStops, polyline);

      // Origin marker
      if (idx === 0) {
        const startMarker = new g.maps.Marker({
          position: { lat: leg.from_stop.lat, lng: leg.from_stop.lng },
          map,
          title: `Origin: ${stopNameByLang(leg.from_stop, lang)}`,
          label: { text: "A", color: "#FFFFFF", fontWeight: "700", fontSize: "11px" },
          icon: {
            path: g.maps.SymbolPath.CIRCLE,
            scale: 10,
            fillColor: "#059669",
            fillOpacity: 1,
            strokeColor: "#FFFFFF",
            strokeWeight: 2,
          },
        });
        startMarker.addListener("click", () => {
          infoWindowRef.current?.setContent(
            `<div style="font-family:Inter,sans-serif;font-size:12px;"><b>Origin:</b> ${stopNameByLang(
              leg.from_stop,
              lang
            )}</div>`
          );
          infoWindowRef.current?.open(map, startMarker);
        });
        markersRef.current.push(startMarker);
      } else {
        // Interchange marker
        const interchangeMarker = new g.maps.Marker({
          position: { lat: leg.from_stop.lat, lng: leg.from_stop.lng },
          map,
          title: `Interchange: ${stopNameByLang(leg.from_stop, lang)}`,
          icon: {
            path: g.maps.SymbolPath.CIRCLE,
            scale: 7,
            fillColor: "#FFFFFF",
            fillOpacity: 1,
            strokeColor: "#0F172A",
            strokeWeight: 2.5,
          },
        });
        interchangeMarker.addListener("click", () => {
          infoWindowRef.current?.setContent(
            `<div style="font-family:Inter,sans-serif;font-size:12px;"><b>Interchange:</b> ${stopNameByLang(
              leg.from_stop,
              lang
            )}<br/><span style="color:#475569">Switch to ${leg.route_name}</span></div>`
          );
          infoWindowRef.current?.open(map, interchangeMarker);
        });
        markersRef.current.push(interchangeMarker);
      }

      // Destination marker
      if (idx === selectedOption.legs.length - 1) {
        const endMarker = new g.maps.Marker({
          position: { lat: leg.to_stop.lat, lng: leg.to_stop.lng },
          map,
          title: `Destination: ${stopNameByLang(leg.to_stop, lang)}`,
          label: { text: "B", color: "#FFFFFF", fontWeight: "700", fontSize: "11px" },
          icon: {
            path: g.maps.SymbolPath.CIRCLE,
            scale: 10,
            fillColor: "#E11D48",
            fillOpacity: 1,
            strokeColor: "#FFFFFF",
            strokeWeight: 2,
          },
        });
        endMarker.addListener("click", () => {
          infoWindowRef.current?.setContent(
            `<div style="font-family:Inter,sans-serif;font-size:12px;"><b>Destination:</b> ${stopNameByLang(
              leg.to_stop,
              lang
            )}</div>`
          );
          infoWindowRef.current?.open(map, endMarker);
        });
        markersRef.current.push(endMarker);
      }
    });

    if (!bounds.isEmpty()) {
      routeBoundsRef.current = bounds;
      map.fitBounds(bounds, 48);
    }
    if (pendingSnaps === 0) {
      finalizeBounds();
    }
  }, [selectedOption, stopsCatalog, lang, focusedLegIndex, indiaOverview, mapStatus]);

  // Optional Supplementary Google Maps Directions Overlay (clearly distinct from DB+Dijkstra)
  useEffect(() => {
    const map = mapRef.current;
    const renderer = directionsRendererRef.current;
    if (!map || !renderer || mapStatus !== "ready" || !window.google?.maps) return;

    if (!showGoogleSupp || !selectedOption || selectedOption.legs.length === 0) {
      renderer.setMap(null);
      setSuppStatus(null);
      return;
    }

    const firstStop = selectedOption.legs[0].from_stop;
    const lastStop = selectedOption.legs[selectedOption.legs.length - 1].to_stop;
    const service = new window.google.maps.DirectionsService();
    setSuppStatus("Fetching Google Maps supplementary transit overlay...");

    service.route(
      {
        origin: { lat: firstStop.lat, lng: firstStop.lng },
        destination: { lat: lastStop.lat, lng: lastStop.lng },
        travelMode: window.google.maps.TravelMode.TRANSIT,
      },
      (result, status) => {
        if (status === window.google.maps.DirectionsStatus.OK && result) {
          renderer.setMap(map);
          renderer.setDirections(result);
          const legInfo = result.routes[0]?.legs[0];
          setSuppStatus(
            legInfo?.duration?.text
              ? `Google Maps supplementary transit estimate: ${legInfo.duration.text} (${legInfo.distance?.text ?? ""})`
              : "Google Maps supplementary overlay active."
          );
        } else {
          renderer.setMap(null);
          setSuppStatus("Google Maps transit directions unavailable for this pair; showing verified DB coordinates.");
        }
      }
    );
  }, [showGoogleSupp, selectedOption, mapStatus]);

  const handleFitRoute = () => {
    const map = mapRef.current;
    if (!map || !routeBoundsRef.current) return;
    setIndiaOverview(false);
    map.fitBounds(routeBoundsRef.current, 48);
  };

  const firstStop = selectedOption?.legs[0]?.from_stop;
  const lastStop = selectedOption?.legs[selectedOption.legs.length - 1]?.to_stop;
  const externalGmapsUrl =
    firstStop && lastStop
      ? buildGoogleMapsDirectionsUrl(firstStop.lat, firstStop.lng, lastStop.lat, lastStop.lng, "transit")
      : null;

  return (
    <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50 px-4 py-2.5">
        <div className="flex items-center gap-2">
          <h3 className="text-xs font-bold tracking-wide text-slate-700 uppercase">
            {indiaOverview ? "Whole India Network (Google Maps)" : t.mapTitle}
          </h3>
          <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-semibold text-emerald-800">
            Authoritative DB + Dijkstra
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px] font-semibold">
          {selectedOption && (
            <>
              <button
                type="button"
                onClick={handleFitRoute}
                className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white px-2.5 py-0.5 text-slate-700 hover:bg-slate-100"
              >
                <Maximize2 className="h-3 w-3" />
                Fit Route
              </button>
              <button
                type="button"
                onClick={() => setShowGoogleSupp((v) => !v)}
                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 transition ${
                  showGoogleSupp
                    ? "bg-indigo-600 text-white"
                    : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
                }`}
                title="Toggle supplementary Google Maps Directions overlay"
              >
                <Layers className="h-3 w-3" />
                Google Overlay
              </button>
            </>
          )}
          {externalGmapsUrl && (
            <a
              href={externalGmapsUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white px-2.5 py-0.5 text-indigo-700 hover:bg-indigo-50"
            >
              <ExternalLink className="h-3 w-3" />
              Open in Google Maps
            </a>
          )}
          {onPickLocation && mapStatus === "ready" && (
            <>
              <button
                type="button"
                onClick={() => setPinMode((m) => (m === "from" ? "none" : "from"))}
                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 transition ${
                  pinMode === "from"
                    ? "bg-emerald-600 text-white"
                    : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
                }`}
              >
                <MapPin className="h-3 w-3" />
                {pinMode === "from" ? "Click Map…" : "Pin Origin"}
              </button>
              <button
                type="button"
                onClick={() => setPinMode((m) => (m === "to" ? "none" : "to"))}
                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 transition ${
                  pinMode === "to"
                    ? "bg-rose-600 text-white"
                    : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
                }`}
              >
                <MapPin className="h-3 w-3" />
                {pinMode === "to" ? "Click Map…" : "Pin Dest"}
              </button>
            </>
          )}
          <button
            type="button"
            onClick={() => setIndiaOverview((v) => !v)}
            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 transition ${
              indiaOverview
                ? "bg-indigo-600 text-white"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
            }`}
          >
            <Globe className="h-3 w-3" />
            {indiaOverview ? "Selected Route" : "Whole India Map"}
          </button>
        </div>
      </div>

      {pinMode !== "none" && (
        <div className="border-b border-indigo-100 bg-indigo-50 px-4 py-1.5 text-xs font-medium text-indigo-800">
          Click anywhere on Google Maps to snap your{" "}
          <strong>{pinMode === "from" ? "Origin" : "Destination"}</strong> to the nearest verified transit hub.
        </div>
      )}
      {pinFeedback && pinMode === "none" && (
        <div className="border-b border-emerald-100 bg-emerald-50 px-4 py-1.5 text-xs font-medium text-emerald-800">
          {pinFeedback}
        </div>
      )}
      {geometryStatus && (
        <div
          className={`border-b px-4 py-1.5 text-[11px] font-medium ${
            geometryStatus.includes("not enabled")
              ? "border-amber-200 bg-amber-50 text-amber-900"
              : "border-emerald-100 bg-emerald-50/70 text-emerald-900"
          }`}
        >
          {geometryStatus}
        </div>
      )}
      {suppStatus && (
        <div className="border-b border-slate-100 bg-indigo-50/60 px-4 py-1.5 text-[11px] font-medium text-indigo-900">
          <Compass className="mr-1 inline h-3.5 w-3.5" />
          {suppStatus}
        </div>
      )}

      <div className="relative h-[320px] w-full sm:h-[380px]">
        <div
          ref={mapElRef}
          className={`h-full w-full ${pinMode !== "none" ? "cursor-crosshair" : ""}`}
        />

        {mapStatus === "loading" && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-slate-50/90 text-slate-600">
            <Loader2 className="h-6 w-6 animate-spin text-indigo-600" />
            <p className="text-xs font-medium">Loading Google Maps Platform...</p>
          </div>
        )}

        {(mapStatus === "missing_key" || mapStatus === "error") && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-slate-50 p-6 text-center">
            <AlertTriangle className="h-7 w-7 text-amber-500" />
            <p className="text-sm font-semibold text-slate-800">
              {mapStatus === "missing_key"
                ? "Google Maps API Key Not Configured"
                : "Google Maps Unavailable"}
            </p>
            <p className="max-w-md text-xs text-slate-600">
              {mapStatus === "missing_key"
                ? "Set VITE_GOOGLE_MAPS_API_KEY in .env (with Maps JavaScript API & Places API enabled) and rebuild the frontend to display interactive Google Maps."
                : mapError}
            </p>
            {selectedOption && (
              <div className="mt-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-left text-xs text-slate-700 shadow-xs">
                <p className="font-semibold text-slate-900">Verified Dijkstra Route Summary</p>
                <p className="mt-1">
                  {selectedOption.legs
                    .map((l) => `${stopNameByLang(l.from_stop, lang)} → ${stopNameByLang(l.to_stop, lang)} (${l.mode.toUpperCase()})`)
                    .join(" · ")}
                </p>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Mode legend */}
      <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 bg-slate-50 px-4 py-2 text-[11px] font-medium text-slate-600">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-blue-600" /> Metro
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-amber-600" /> Bus
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-violet-600" /> MMTS
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-teal-600" /> Express Train
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-slate-600" /> Walk
        </span>
      </div>
    </div>
  );
}
