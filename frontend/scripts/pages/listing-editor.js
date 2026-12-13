/**
 * @file scripts/pages/listing-editor.js
 * Page template: listing editor. Keep presentation here and data operations in the core/service layer.
 */
"use strict";

/**
 * Render the listing editor screen using the shared RentIt design system.
 * @param {*} edit See docs/ARCHITECTURE.md for data flow and page variants.
 * @returns {string} HTML for this view.
 */
function renderListingWizardPage(edit = false) {
  const n = appState.listingStep,
    d = appState.listing;
  // Default only new drafts to the user's local calendar date.
  const now = new Date();
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  const titles = [
    "First, tell us about your item.",
    "Photos that tell the story.",
    "Your terms. A clear agreement.",
    "Everything looks ready.",
  ];
  let content = "";
  if (n === 0)
    content = /* HTML */ `<div class="choice-cards mb20">
        <button
          type="button"
          data-action="listing-type"
          data-type="Item"
          class="choice ${d.type === "Item" ? "selected" : ""}"
        >
          ${renderIcon("box")}
          <h4>Item or equipment</h4>
          <p>Tools, cameras, sports equipment...</p>
        </button>
        <button
          type="button"
          data-action="listing-type"
          data-type="Service"
          class="choice ${d.type === "Service" ? "selected" : ""}"
        >
          ${renderIcon("users")}
          <h4>Service or space</h4>
          <p>Expert help or a space for your plans.</p>
        </button>
      </div>
      ${renderInputField("Listing title", "listing-title", d.title, "text", 'placeholder="e.g. Graphing calculator for exam season" required minlength="5" maxlength="80"')}
      <div class="field">
        <label for="listing-category">Category</label>
        <select id="listing-category" name="category">
          ${listingCategories
            .slice(1)
            .map(([c]) => /* HTML */ `<option ${c === d.category ? "selected" : ""}>${c}</option>`)
            .join("")}
        </select>
      </div>
      <div class="field">
        <label for="listing-description">Description & what is included</label>
        <textarea
          id="listing-description"
          name="description"
          placeholder="Explain what the item is for, its condition and what accessories are included."
          required
          minlength="20"
        >
${escapeHtml(d.description)}</textarea>
      </div>`;
  if (n === 1)
    content = `
        <label for="listing-images">Listing photos</label>

        <input
            id="listing-images"
            type="file"
            accept="image/jpeg,image/png,image/webp"
            multiple
            ${d.imagesLoading ? "disabled" : ""}
        />

        <p>Choose up to 3 photos.</p>

        <div class="flex gap8">
            ${(d.images || []).map((image, index) => `
        <div style="position:relative;">
          <img
              src="${escapeHtml(image)}"
              alt="Listing photo"
              style="width:120px;
                   height:120px;
                   object-fit:cover;"
            />

              <button
              type="button"
              data-action="remove-listing-image"
              data-index="${index}"
              ${d.imagesLoading ? "disabled" : ""}
              style="position:absolute;
                    top:5px;
                    right:5px;
                    background:white;
                    border-radius:50%;
                    width:28px;
                    height:28px;
                    cursor:pointer;"
                        >
                    ×
              </button>
              </div>
          `).join("")}
        </div>

        <div class="notice mt20">
            Photos will be automatically reviewed by AI
            when you submit your listing.
        </div>
    `;
  if (n === 2)
    content = /* HTML */ `<div class="form-grid">
        ${renderInputField("Daily price (€)", "listing-price", d.price, "number", 'min="1" max="9999" step="0.5" required')}${renderInputField("Refundable deposit (€)", "listing-deposit", d.deposit, "number", 'min="0" max="99999" step="1" required')}
      </div>
      <div class="field">
        <label for="listing-location">Pickup location</label>
        <input
          id="listing-location"
          name="location"
          value="${escapeHtml(d.location)}"
          placeholder="City or neighbourhood"
          required
        />
      </div>
      <a
        href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(d.location)}"
        target="_blank"
        rel="noopener"
        class="link small"
        >${renderIcon("map")}Check location on Google Maps ${renderIcon("external")}</a
      >
      <div class="notice mt20">
        ${renderIcon("pin")}
        <p>
          Only an approximate location is public. Share the exact address after the booking is
          confirmed.
        </p>
      </div>
      <hr />
      <h3>Availability</h3>
      <div class="form-grid mt20">
        <div class="field"><label for="listing-from">Available from</label><input id="listing-from" name="listing-from" type="text" value="${formatDateForInput(d.from || today)}" placeholder="DD/MM/YYYY" inputmode="numeric" autocomplete="off" required /></div><div class="field"><label for="listing-to">Available until</label><input id="listing-to" name="listing-to" type="text" value="${formatDateForInput(d.to || "2026-12-31")}" placeholder="DD/MM/YYYY" inputmode="numeric" autocomplete="off" required /></div>
      </div>
      <div class="field">
        <label for="listing-condition">Item condition</label>
        <select id="listing-condition" name="condition">
          <option>Excellent · minimal signs of use</option>
          <option>Good · visible signs of use</option>
          <option>New · unused</option>
        </select>
      </div>
      ${renderCheckbox("In-person pickup by arrangement", "personal-pickup", true)}`;
  if (n === 3)
    content = /* HTML */ `<div class="listing-preview">
        <img
          src="${escapeHtml(d.images?.[0] || "assets/images/camera.jpg")}"
          alt="Main listing photo"
        />
        <div>
          <span class="eyebrow">${escapeHtml(d.category)}</span>
          <h3 class="mt12">${escapeHtml(d.title || "Your new listing")}</h3>
          <p class="small mt12">${renderIcon("pin")} ${escapeHtml(d.location)}</p>
          <b>${formatCurrency(d.price)} <small class="muted">/ day</small> </b>
        </div>
      </div>
      <div class="detail-section">
        <h3>Description</h3>
        <p>${escapeHtml(d.description)}</p>
      </div>
      <div class="cost-row">
        <span>Refundable deposit</span>
        <strong>${formatCurrency(d.deposit)}</strong>
      </div>
      <div class="cost-row">
        <span>Available</span>
        <strong>${formatDate(d.from || today)} – ${formatDate(d.to || "2026-12-31")}</strong>
      </div>
      <div class="cost-row">
        <span>Photos</span>
        ${(d.images || []).length > 0
            ? renderBadge(`${d.images.length} uploaded`, "green")
            : renderBadge("Not uploaded", "gray")}
      </div>
      <hr />
      <div class="notice">
        ${renderIcon("info")}
        <p>
          The platform fee and estimated earnings appear with each booking.
        </p>
      </div>
      <div class="mt20">
        ${renderCheckbox("I confirm that I have permission to rent out this item and that the listing is accurate.", "listing-terms")}
      </div>`;
  return renderAccountLayout(
    /* HTML */ `<div class="wizard">
      ${renderPageHeading(edit ? "Edit your listing." : "Let your things go further.", "A clear listing is the first step to a great rental.")}
      <div class="wizard-steps">
        ${["Basic details", "Photos & review", "Price & availability", "Review & publish"]
          .map(
            (l, i) =>
              /* HTML */ `<div class="wizard-step ${i === n ? "active" : i < n ? "done" : ""}">
                <b>${i < n ? "✓" : i + 1}</b>${l}
              </div>`,
          )
          .join("")}
      </div>
      <form id="listing-form">
        <div class="card">
          <div class="eyebrow">STEP ${n + 1} OF 4</div>
          <h2 class="mt12 mb20" style="font-size:25px">${titles[n]}</h2>
          ${content}
        </div>
        <div class="between mt28">
          ${n === 0 ? renderLink("listings", "Cancel", "back", "link small") : renderButton("listing-back", "Previous step", "back", "link small", 'type="button"')}<button
            type="submit"
            class="btn"
          >
            ${n === 3 ? (edit ? "Save changes" : "List an item") : "Continue"}
            ${renderIcon(n === 3 ? "check" : "arrow")}
          </button>
        </div>
      </form>
    </div>`,
  );
}
