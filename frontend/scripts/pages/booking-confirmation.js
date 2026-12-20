/**
 * @file scripts/pages/booking-confirmation.js
 * Page template: booking confirmation. Keep presentation here and data operations in the core/service layer.
 */
"use strict";

/**
 * Render the booking confirmation screen using the shared RentIt design system.
 * @returns {string} HTML for this view.
 */
function renderBookingConfirmationPage() {
  const apiListing = appState.booking?.apiListingId && appState.publicListings.find((item) => String(item.id) === String(appState.booking.apiListingId));
  const p = apiListing
    ? {
        name: apiListing.title || "Untitled listing",
        img: apiListing.images?.find((image) => image.startsWith("data:image/jpeg;base64,")) || "assets/images/calculator.svg",
        host: apiListing.owner?.name || "The owner",
        location: apiListing.location || "Location not specified",
      }
    : findListing(appState.booking?.product || "camera");
  const requestId = appState.booking?.requestId;
  return renderPublicLayout(
    /* HTML */ `<div class="wizard">
      <div class="empty success">
        <div class="empty-icon">${renderIcon("check")}</div>
        <div class="eyebrow">REQUEST SAVED</div>
        <h1 class="mt12">Your next great plan is one step closer.</h1>
        <p>
          ${p.host} will review your request${requestId ? ` (request #${requestId})` : ""}. Track its status in My rentals and arrange the details
          in Messages.
        </p>
      </div>
      <div class="card" style="max-width:580px;margin:0 auto">
        <div class="listing-preview">
          ${apiListing ? `<img src="${escapeHtml(p.img)}" alt="${escapeHtml(p.name)}" loading="lazy" />` : renderImage(p.img, p.name)}
          <div>
            <h3>${p.name}</h3>
            <p class="small mt12">
              ${formatDate(appState.booking?.start || "2026-10-16")} –
              ${formatDate(appState.booking?.end || "2026-10-19")}
            </p>
            <p class="small">${p.location}</p>
          </div>
        </div>
        <div class="between mt20">
          <span class="small muted">Request status</span
          >${renderBadge("Awaiting confirmation", "amber")}
        </div>
        <hr />
        <div class="grid2">
          ${renderLink("rentals", "My rentals", "calendar")}${renderLink("messages", "Open messages", "chat", "btn light")}
        </div>
      </div>
      <div class="center mt28">${renderLink("explore", "Keep exploring", "arrow", "link")}</div>
    </div>`,
  );
}
