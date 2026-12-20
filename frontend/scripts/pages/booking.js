/**
 * @file scripts/pages/booking.js
 * Page template: booking. Keep presentation here and data operations in the core/service layer.
 */
"use strict";

/**
 * Render the booking screen using the shared RentIt design system.
 * @param {*} id See docs/ARCHITECTURE.md for data flow and page variants.
 * @returns {string} HTML for this view.
 */
function renderBookingPage(id) {
  const apiListingId = id?.startsWith("api-") ? id.slice(4) : /^\d+$/.test(id || "") ? id : null;
  const apiListing = apiListingId && appState.publicListings.find((item) => String(item.id) === decodeURIComponent(apiListingId));
  if (apiListingId && !apiListing) {
    const message = appState.bookingListingError || "Loading your listing…";
    return renderPublicLayout(`<p role="${appState.bookingListingError ? "alert" : "status"}">${escapeHtml(message)}</p>`);
  }
  if (isOwnListing(apiListing)) {
    return renderPublicLayout(`<div class="booking-notice" role="status">This listing belongs to you, so you cannot book it. You can manage it in <a href="#/listings">My listings</a>.</div>`);
  }
  const p = apiListing
    ? {
        id,
        name: apiListing.title || "Untitled listing",
        category: apiListing.category || "",
        img: apiListing.images?.find((image) => image.startsWith("data:image/jpeg;base64,")) || "assets/images/calculator.svg",
        rating: "—",
        location: apiListing.location || "Location not specified",
        price: Number(apiListing.price_per_day || 0) / 100,
        deposit: Number(apiListing.deposit || 0) / 100,
        host: apiListing.owner?.name || "The owner",
      }
    : findListing(id),
    b = appState.booking?.product === p.id ? appState.booking : null;
  const days = b?.days || 1,
    setupResult = new URLSearchParams(location.search).get("payment_setup");
  return renderPublicLayout(
    /* HTML */ `<div class="breadcrumbs">
        <a href="#/product/${apiListing ? `api-${apiListing.id}` : p.id}">Listing</a>${renderIcon("chevron")}<span>Booking</span>
      </div>
      <div class="wizard">
        <div class="flow-strip">
          <span class="active">01 Dates & details</span>${renderIcon("chevron")}<span class="active"
            >02 Review booking</span
          >${renderIcon("chevron")}<span>03 Confirmation</span>
        </div>
        ${renderPageHeading("Your next plan is almost here.", "Check your rental details and send a request to the owner.")}
        <form id="checkout-form" data-id="${p.id}" ${apiListing ? `data-api-listing-id="${apiListing.id}"` : ""} class="two-col">
          <div class="stack">
            <div class="card">
              <h3>Your rental</h3>
              ${renderDateFields(b?.start, b?.end)}
              <div class="field">
                <label for="pickup">Pickup method</label>
                <select id="pickup" name="pickup">
                  <option>In-person pickup · ${p.location}</option>
                </select>
              </div>
              <div class="field" style="margin:0">
                <label for="booking-message"
                  >Message to the owner <span class="muted">(optional)</span>
                </label>
                <textarea
                  id="booking-message"
                  name="message"
                  placeholder="Hi! Would Friday around 5 pm work for pickup?"
                ></textarea>
              </div>
            </div>
            <div class="card">
              <div class="between mb20">
                <h3>Payment method</h3>
                ${renderIcon("lock")}
              </div>
              <p id="payment-card-status" class="small mt12" role="status" aria-live="polite">
                ${setupResult === "success"
                  ? "Stripe checkout completed. Confirming your saved card…"
                  : setupResult === "cancelled"
                    ? "Card setup was cancelled. You can try again when ready."
                    : "Save a test card with Stripe before the owner can authorize the refundable deposit."}
              </p>
              <button type="button" class="btn light mt12" id="save-payment-card" data-listing-id="${apiListing ? `api-${apiListing.id}` : p.id}">
                Save card securely with Stripe
              </button>
            </div>
            <div class="card">
              <h3>Clear expectations from the start.</h3>
              <p class="small mt12">
                The deposit is shown separately from the rental price. Pickup and return photos help
                record the actual condition of the item.
              </p>
              <hr />
              ${renderCheckbox("I understand the displayed rental terms and have reviewed my booking.", "terms")}
            </div>
          </div>
          <aside class="card">
            <div class="listing-preview" style="padding:0;background:none">
              ${apiListing ? `<img src="${escapeHtml(p.img)}" alt="${escapeHtml(p.name)}" loading="lazy" />` : renderImage(p.img, p.name)}
              <div>
                <h3>${p.name}</h3>
                <p class="small mt12">★ ${p.rating} · ${p.location}</p>
              </div>
            </div>
            <hr />
            <div id="costs">${renderPriceBreakdown(p, days)}</div>
            <button type="submit" class="btn wide mt20">Send request ${renderIcon("arrow")}</button>
            ${renderLink("product/" + p.id, "Back to listing", "back", "link small mt20")}
          </aside>
        </form>
      </div>`,
  );
}
