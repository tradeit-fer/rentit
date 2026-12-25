/**
 * @file scripts/config.js
 * Shared configuration. This build uses local sample data and makes no API calls.
 * Load this file before every other application script.
 * Local, git-ignored values come from scripts/config.local.js (see config.local.example.js).
 */
"use strict";
const APP_CONFIG = Object.freeze({
  // Change when the persisted state schema changes.
  storageKey: "rentit.frontend.v1",
  // Keep enabled while reviewing the 35 screens; disable for the final customer UI.
  showScreenNavigator: true,
  locale: "en-GB",
  // Illustrative fee. A connected backend must return the authoritative quote.
  platformFeeRate: 0.1,

  // Google Maps browser key, read from scripts/config.local.js.
  // Restrict it in Google Cloud Console (website + Maps JavaScript API + Geocoding API).
  // Empty key = the listing editor keeps only the plain text location field.
  googleMapsApiKey: window.LOCAL_CONFIG?.googleMapsApiKey || "",
  // A Map ID is required for AdvancedMarkerElement. DEMO_MAP_ID is fine for development.
  googleMapsMapId: window.LOCAL_CONFIG?.googleMapsMapId || "DEMO_MAP_ID",
  // Where the map opens before a location is chosen (Zagreb).
  defaultMapCenter: Object.freeze({ lat: 45.815, lng: 15.982 }),
});
