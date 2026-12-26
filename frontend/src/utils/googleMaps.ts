/** Google Maps JavaScript & Places API loader using VITE_GOOGLE_MAPS_API_KEY. */

let loadPromise: Promise<typeof google> | null = null;
let authFailed = false;

export function getGoogleMapsApiKey(): string {
  return (import.meta.env.VITE_GOOGLE_MAPS_API_KEY as string | undefined)?.trim() ?? "";
}

export function hasGoogleMapsKey(): boolean {
  const key = getGoogleMapsApiKey();
  return Boolean(key && !key.startsWith("your_"));
}

export function isGoogleMapsAuthFailed(): boolean {
  return authFailed;
}

export function loadGoogleMapsApi(): Promise<typeof google> {
  if (typeof window === "undefined") {
    return Promise.reject(new Error("Google Maps can only load in a browser."));
  }
  if (authFailed) {
    return Promise.reject(new Error("Google Maps API key authentication failed."));
  }
  if (window.google?.maps?.places) {
    return Promise.resolve(window.google);
  }
  const apiKey = getGoogleMapsApiKey();
  if (!apiKey || apiKey.startsWith("your_")) {
    return Promise.reject(new Error("VITE_GOOGLE_MAPS_API_KEY is not configured."));
  }
  if (loadPromise) {
    return loadPromise;
  }

  loadPromise = new Promise<typeof google>((resolve, reject) => {
    (window as unknown as { gm_authFailure?: () => void }).gm_authFailure = () => {
      authFailed = true;
      loadPromise = null;
      reject(new Error("Google Maps API key rejected (check API enablement, billing, or referrer restrictions)."));
    };

    const existing = document.querySelector<HTMLScriptElement>('script[data-hydratransit-gmaps="true"]');
    if (existing) {
      existing.addEventListener("load", () => {
        if (window.google?.maps) resolve(window.google);
        else reject(new Error("Google Maps loaded without window.google.maps."));
      });
      existing.addEventListener("error", () => {
        loadPromise = null;
        reject(new Error("Failed to load Google Maps JavaScript API."));
      });
      return;
    }

    const script = document.createElement("script");
    script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(apiKey)}&libraries=places&v=weekly`;
    script.async = true;
    script.defer = true;
    script.dataset.hydratransitGmaps = "true";
    script.onload = () => {
      if (window.google?.maps) {
        resolve(window.google);
      } else {
        loadPromise = null;
        reject(new Error("Google Maps script loaded but maps API is unavailable."));
      }
    };
    script.onerror = () => {
      loadPromise = null;
      reject(new Error("Network error loading Google Maps JavaScript API."));
    };
    document.head.appendChild(script);
  });

  return loadPromise;
}

export function buildGoogleMapsDirectionsUrl(
  fromLat: number,
  fromLng: number,
  toLat: number,
  toLng: number,
  travelMode: "transit" | "walking" | "driving" = "transit"
): string {
  const params = new URLSearchParams({
    api: "1",
    origin: `${fromLat},${fromLng}`,
    destination: `${toLat},${toLng}`,
    travelmode: travelMode,
  });
  return `https://www.google.com/maps/dir/?${params.toString()}`;
}
