/**
 * @file scripts/services/maps.js
 * Google Maps integration: loads the Maps JavaScript API once and mounts the
 * location picker used by the listing editor.
 * Depends on APP_CONFIG (scripts/config.js). When no key is configured, callers
 * should fall back to the plain text location field.
 */
"use strict";

/**
 * @typedef {Object} LocationPick
 * @property {number} lat Exact latitude, 6 decimals (matches Numeric(9, 6) in the database). Private.
 * @property {number} lng Exact longitude, 6 decimals. Private.
 * @property {string} address Full address, shown only to the listing owner. Empty if none was found.
 * @property {string} area Approximate public location, e.g. "Trešnjevka, Zagreb".
 */

/** Shared promise, so the Google script is added to the page only once. */
let googleMapsLoadPromise = null;

// Google calls this when it rejects the key (wrong key, website not allowed, billing off...).
window.gm_authFailure = () => {
  console.error(
    "Google Maps rejected the API key. Check the key and its restrictions in Google Cloud Console.",
  );
};

/**
 * Load the Maps JavaScript API. Safe to call many times.
 * @returns {Promise<typeof google.maps>}
 */
function loadGoogleMaps() {
  if (window.google?.maps?.importLibrary) return Promise.resolve(window.google.maps);
  if (!APP_CONFIG.googleMapsApiKey) {
    return Promise.reject(new Error("Google Maps API key is not configured."));
  }
  if (googleMapsLoadPromise) return googleMapsLoadPromise;

  googleMapsLoadPromise = new Promise((resolve, reject) => {
    // Google calls this function when its script is ready (see "callback" below).
    window.__tradeitMapsReady = () => resolve(window.google.maps);

    const params = new URLSearchParams({
      key: APP_CONFIG.googleMapsApiKey,
      v: "weekly",
      loading: "async",
      callback: "__tradeitMapsReady",
    });
    const script = document.createElement("script");
    script.src = `https://maps.googleapis.com/maps/api/js?${params}`;
    script.async = true;
    script.onerror = () => {
      googleMapsLoadPromise = null; // allow another attempt later
      reject(new Error("Google Maps script could not be loaded."));
    };
    document.head.append(script);
  });
  return googleMapsLoadPromise;
}

/**
 * Build a public, approximate description ("Trešnjevka, Zagreb") from a geocoder result.
 * Street and house number are left out on purpose: the exact location stays private.
 * @param {google.maps.GeocoderResult} result
 * @returns {string}
 */
function getApproximateArea(result) {
  // Return the first address part that has one of the given types, in priority order.
  const part = (...types) => {
    for (const type of types) {
      const match = result.address_components.find((c) => c.types.includes(type));
      if (match) return match.long_name;
    }
    return "";
  };
  const area = part("neighborhood", "sublocality_level_1", "sublocality");
  const city = part("locality", "postal_town", "administrative_area_level_2");
  if (area && area !== city) return city ? `${area}, ${city}` : area;
  return city;
}

/**
 * Draw an interactive map inside `container`. Each click moves the marker and
 * reports the chosen point through onPick.
 * @param {HTMLElement} container Empty element with a fixed height (set in CSS).
 * @param {{ initial?: {lat: number, lng: number} | null, onPick: (pick: LocationPick) => void }} options
 * @returns {Promise<google.maps.Map>}
 */
async function mountLocationPicker(container, { initial = null, onPick }) {
  await loadGoogleMaps();
  const { Map: GoogleMap } = await google.maps.importLibrary("maps");
  const { AdvancedMarkerElement } = await google.maps.importLibrary("marker");
  const { Geocoder } = await google.maps.importLibrary("geocoding");

  const hasInitial = Number.isFinite(initial?.lat) && Number.isFinite(initial?.lng);
  const map = new GoogleMap(container, {
    center: hasInitial ? initial : APP_CONFIG.defaultMapCenter,
    zoom: hasInitial ? 15 : 12,
    mapId: APP_CONFIG.googleMapsMapId,
    streetViewControl: false,
    mapTypeControl: false,
    // Clicks on shops and other map icons count as normal map clicks.
    clickableIcons: false,
  });
  const marker = new AdvancedMarkerElement({ map, position: hasInitial ? initial : null });
  const geocoder = new Geocoder();

  // If the user clicks twice quickly, only the answer for the last click is used.
  let lastClick = 0;

  map.addListener("click", async (event) => {
    const clickId = ++lastClick;
    const lat = Number(event.latLng.lat().toFixed(6));
    const lng = Number(event.latLng.lng().toFixed(6));
    marker.position = { lat, lng };

    let address = "";
    let area = "";
    try {
      const { results } = await geocoder.geocode({ location: { lat, lng } });
      if (results.length > 0) {
        address = results[0].formatted_address;
        area = getApproximateArea(results[0]);
      }
    } catch (error) {
      // The coordinates are still valid without an address, so the pick is reported anyway.
      console.warn("Reverse geocoding failed:", error);
    }

    if (clickId !== lastClick) return; // a newer click is already being handled
    onPick({ lat, lng, address, area });
  });

  return map;
}
