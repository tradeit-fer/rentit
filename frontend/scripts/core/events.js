/**
 * @file scripts/core/events.js
 * Delegated form, click, input, file and keyboard handlers. Browser-local actions are the integration points for backend calls.
 */
"use strict";

async function prepareListingImage(file) {
    if (file.size > 8 * 1024 * 1024) {
        throw new Error("Original photo exceeds 8 MB.");
    }

    const bitmap = await createImageBitmap(file);

    try {
        const scale = Math.min(
            1,
            1280 / bitmap.width,
            1280 / bitmap.height
        );

        const canvas = document.createElement("canvas");

        canvas.width = Math.max(
            1, Math.round(bitmap.width * scale)
        );

        canvas.height = Math.max(
            1, Math.round(bitmap.height * scale)
        );

        const ctx = canvas.getContext("2d");

        ctx.fillStyle = "white";
        ctx.fillRect(0, 0, canvas.width, canvas.height);

        ctx.drawImage(
            bitmap,
            0,
            0,
            canvas.width,
            canvas.height
        );

        const image = canvas.toDataURL("image/jpeg", 0.8);

        if (atob(image.split(",")[1]).length > 1024 * 1024) {
            throw new Error("Processed photo exceeds 1 MiB.");
        }

        return image;

    } finally {
        bitmap.close();
    }
}

document.addEventListener("click", async (event) => {
  const saveCardButton = event.target.closest("#save-payment-card");
  if (saveCardButton) {
    saveCardButton.disabled = true;
    try {
      const session = await paymentService.startCardSetup(saveCardButton.dataset.listingId);
      window.location.assign(session.url);
    } catch (error) {
      showToast(error instanceof TypeError ? "The backend could not be reached. Check that it is running and try again." : error.message, "error");
      saveCardButton.disabled = false;
    }
    return;
  }

  // The skip link moves focus without changing the hash route.
  if (event.target.closest(".skip-link")) {
    event.preventDefault();
    const main = selectElement("#main");
    main?.focus();
    main?.scrollIntoView({ block: "start" });
    return;
  }
  const category = event.target.closest("[data-category]");
  if (category) {
    appState.category = category.dataset.category;
    appState.query = "";
    if (currentRoute.startsWith("explore")) {
      event.preventDefault();
      renderCurrentRoute();
    }
    return;
  }
  const screen = event.target.closest("[data-screen-link]");
  if (screen) {
    const target = screen.getAttribute("href").replace("#/", "");
    if (target === "new-listing") {
      appState.listingStep = 0;
      appState.listing = {
        title: "",
        description: "",
        category: "Photo & video",
        price: 15,
        deposit: 50,
        location: "Zagreb",
        type: "Item",
        images: [],
        imagesLoading: false,
      };
    }
    if (target === "edit-listing") {
      appState.listingStep = 0;
    }
    closeModal();
    if (target === currentRoute) {
      event.preventDefault();
      renderCurrentRoute();
    }
    return;
  }
  if (event.target.matches("[data-overlay]")) {
    closeModal();
    return;
  }
  const el = event.target.closest("[data-action]");
  if (!el) return;
  event.preventDefault();
  const a = el.dataset.action;
  switch (a) {
    case "screens":
      openScreenNavigator();
      break;
    case "toggle-screen-navigator": {
      screenNavigatorCollapsed = !screenNavigatorCollapsed;
      const navigator = el.closest(".screen-navigator");
      navigator?.classList.toggle("is-collapsed", screenNavigatorCollapsed);
      el.setAttribute("aria-expanded", String(!screenNavigatorCollapsed));
      el.setAttribute("aria-label", screenNavigatorCollapsed ? "Show All screens button" : "Hide All screens button");
      const arrow = el.querySelector("span");
      if (arrow) arrow.textContent = screenNavigatorCollapsed ? "›" : "‹";
      break;
    }
    case "remove-listing-image": {
      if (appState.listing.imagesLoading) break;

      const index = Number(el.dataset.index);

      appState.listing.images = appState.listing.images.filter(
          (_, i) => i !== index
      );

      renderCurrentRoute();
      break;
    }
    case "close":
      closeModal();
      break;
    case "save": {
      const id = el.dataset.id;
      appState.saved = appState.saved.includes(id)
        ? appState.saved.filter((x) => x !== id)
        : [...appState.saved, id];
      saveLocalState();
      if (currentRoute === "saved") renderCurrentRoute();
      else {
        selectElements(`[data-action="save"][data-id="${id}"]`).forEach((b) => {
          b.classList.toggle("saved", appState.saved.includes(id));
          b.setAttribute("aria-pressed", String(appState.saved.includes(id)));
          b.setAttribute(
            "aria-label",
            appState.saved.includes(id) ? "Remove from saved" : "Save listing",
          );
        });
      }
      showToast(
        appState.saved.includes(id)
          ? "Listing saved for later."
          : "Listing removed from saved.",
      );
      break;
    }
    case "reset-filters":
      appState.category = "All";
      appState.query = "";
      appState.maxPrice = 100;
      appState.sort = "recommended";
      appState.location = "";
      appState.verifiedOnly = false;
      appState.availableOnly = true;
      appState.searchStart = "";
      renderCurrentRoute();
      break;
    case "filters":
      selectElement("#filters").classList.toggle("show");
      break;
    case "view-list":
      navigateTo("explore");
      break;
    case "view-map":
      navigateTo("explore-map");
      break;
    case "gallery": {
      const p = findListing(el.dataset.id);
      showModal(
        /* HTML */ `${renderDialogHeading(p.name)}<img
            src="assets/images/${p.img}"
            alt="${p.name}"
            style="width:100%;max-height:65vh;object-fit:contain;border-radius:12px;margin-top:20px"
          />`,
        true,
      );
      break;
    }
    case "share":
      try {
        await navigator.clipboard.writeText(location.href);
        showToast("Listing link copied.");
      } catch {
        showModal(
          /* HTML */ `${renderDialogHeading("Share listing")}
            <p>Copy this link.</p>
            <input
              value="${escapeHtml(location.href)}"
              readonly
              aria-label="Listing link"
            />`,
        );
      }
      break;
    case "rental-tab":
      appState.rentalsTab = el.dataset.tab;
      renderCurrentRoute();
      break;
    case "retry-rental-requests":
      loadRentalRequests();
      break;
    case "accept-rental": {
      const requestId = Number(el.dataset.requestId);
      if (!Number.isSafeInteger(requestId) || requestId < 1) {
        showToast("This rental request could not be identified. Refresh My rentals and try again.", "error");
        break;
      }

      el.disabled = true;
      el.textContent = "Accepting…";
      try {
        const result = await rentalService.acceptRequest(requestId);
        await loadRentalRequests();
        if (result.status === "confirmed" && ["authorized", "not_required"].includes(result.deposit_authorization_status)) {
          showToast("Request accepted and deposit authorization confirmed.");
        } else {
          showToast("The deposit could not be authorized. The rental request has been marked as payment failed; ask the renter to check their saved card.", "error");
        }
      } catch (error) {
        showToast(error instanceof TypeError ? "The backend could not be reached. Check that it is running and try again." : error.message || "Could not accept this rental request.", "error");
        el.disabled = false;
        el.textContent = "Accept request";
      }
      break;
    }
    case "cancel-rental":
      showModal(
        /* HTML */ `${renderDialogHeading("Request cancellation")}
          <p>
            This rental has already started. Describe your reason so the owner
            and support team can consider a change to the agreement.
          </p>
          <form id="cancel-form">
            <label for="cancel-reason">Cancellation reason</label>
            <textarea
              id="cancel-reason"
              name="reason"
              required
              minlength="10"
              placeholder="Describe what has changed..."
            ></textarea>
            <button type="submit" class="btn wide mt20">Send request</button>
          </form>`,
      );
      break;
    case "rental-document":
      showModal(
        /* HTML */ `${renderDialogHeading("Rental summary TI-0284")}
          <p>Sony Alpha · camera & lenses</p>
          <div class="cost-row">
            <span>Owner</span>
            <strong>Marko Kovač</strong>
          </div>
          <div class="cost-row">
            <span>Dates</span>
            <strong>10–13 October</strong>
          </div>
          ${renderPriceBreakdown(sampleListings[0])}
          <hr />
          <p class="small">
            In-person pickup. Condition reports and photos at pickup and return.
          </p>
          ${renderLink(
            "handover",
            "View condition report",
            "camera",
            "btn wide mt20",
          )}`,
      );
      break;
    case "sample-photos": {
      const mode = el.dataset.mode;
      for (let i = 0; i < 3; i++)
        appState.uploads[mode + "-" + i] = "assets/images/camera.jpg";
      if (mode === "listing") captureListingDraft();
      renderCurrentRoute();
      showToast("Photos added.");
      break;
    }
    case "rate":
      appState.rating = Number(el.dataset.rating);
      selectElements('[data-action="rate"]').forEach((b) => {
        b.classList.toggle(
          "selected",
          Number(b.dataset.rating) <= appState.rating,
        );
        b.setAttribute(
          "aria-pressed",
          String(Number(b.dataset.rating) === appState.rating),
        );
      });
      selectElement("#rating-label").textContent = [
        "",
        "Poor",
        "Could be better",
        "Good",
        "Very good",
        "Excellent, everything as agreed!",
      ][appState.rating];
      break;
    case "archive-listing": {
      const listing = appState.ownListings.find(
          p => String(p.id) === el.dataset.id
      );

      if (!listing || !isSignedIn()) break;

      showModal(`
        ${renderDialogHeading("Archive listing?")}

        <p>
          <strong>${escapeHtml(listing.title || "Untitled listing")}</strong>
          will disappear from Explore and stop accepting new requests.
          Existing rentals and agreed prices will stay the same.
        </p>

        <p>
          You can still see this listing in My listings,
          but you won't be able to edit it.
        </p>

        <div class="flex gap8">
          ${renderButton(
              "close",
              "Cancel",
              "",
              "btn light"
          )}

          ${renderButton(
              "confirm-archive",
              "Archive listing",
              "",
              "btn",
              `data-id="${escapeHtml(listing.id)}"`
          )}
        </div>
      `);

      break;
    }
    case "confirm-archive": {
      const id = el.dataset.id;
      const ownerId = appState.auth.user?.id;

      if (!ownerId || el.disabled) break;

      el.disabled = true;
      el.textContent = "Archiving…";

      try {
        await listingService.archiveListing(id);
      } catch (error) {
        if (el.isConnected) closeModal();

        showToast(
            error.message || "Could not archive listing."
        );

        break;
      }

      if (el.isConnected) closeModal();

      publicListingsRequestId++;

      appState.publicListings = [];
      appState.publicListingsStatus = "idle";
      appState.categoryCounts = null;

      if (appState.auth.user?.id !== ownerId) break;

      if (String(appState.editId) === id) {
        appState.editId = null;
      }

      appState.ownListingsStatus = "idle";

      if (
        currentRoute === "listings" ||
        currentRoute.startsWith("explore") ||
        currentRoute.startsWith("product/api-")
      ) {
        renderCurrentRoute();
      }

      showToast("Listing archived.");

      break;
    }

    case "edit-listing": {
      const listing = appState.ownListings.find(
          p => String(p.id) === el.dataset.id
      );

      if (!listing) {
          showToast("Listing not found.");
          break;
      }

      prefillListingDraft(listing);

      appState.listingStep = 0;

      navigateTo("edit-listing");
      break;
    }
    case "pause-listing": {
      const id = el.dataset.id;
      appState.paused = appState.paused.includes(id)
        ? appState.paused.filter((x) => x !== id)
        : [...appState.paused, id];
      renderCurrentRoute();
      showToast(
        appState.paused.includes(id)
          ? "Listing paused."
          : "Listing is active again.",
      );
      break;
    }
    case "listing-type":
      captureListingDraft();
      appState.listing.type = el.dataset.type;
      if (el.dataset.type === "Service") appState.listing.category = "Services";
      renderCurrentRoute();
      break;
    case "listing-back":
      captureListingDraft();
      appState.listingStep = Math.max(0, appState.listingStep - 1);
      renderCurrentRoute();
      window.scrollTo(0, 0);
      break;
    case "ai-check":
      if (!appState.uploads["listing-0"]) {
        showToast("Add a photo first or use the example photos.");
        break;
      }
      appState.listing.aiChecked = true;
      renderCurrentRoute();
      showToast("Photo review completed.");
      break;
    case "chat-select":
      appState.chat = el.dataset.chat;
      renderCurrentRoute();
      break;
    case "host-reviews":
      selectElement("#profile-reviews").innerHTML = renderSampleReviews();
      el.parentElement
        .querySelectorAll(".tab")
        .forEach((b) => b.classList.remove("active"));
      el.classList.add("active");
      break;
    case "renter-reviews":
      selectElement("#profile-reviews").innerHTML = /* HTML */ `<div
        class="review-block"
      >
        <div class="host-mini">
          ${renderAvatar("ana")}
          <div>
            <h4>Ana Horvat</h4>
            <p>Tent rental · ★★★★★</p>
          </div>
        </div>
        <p>
          Pickup and return exactly as agreed. The equipment came back clean and
          tidy. A great experience!
        </p>
      </div>`;
      el.parentElement
        .querySelectorAll(".tab")
        .forEach((b) => b.classList.remove("active"));
      el.classList.add("active");
      break;
    case "settings-tab":
      appState.settingsTab = el.dataset.tab;
      renderCurrentRoute();
      break;
    case "toggle":
      el.classList.toggle("on");
      el.setAttribute("aria-checked", String(el.classList.contains("on")));
      showToast("Preference updated.");
      break;
    case "delete-account":
      showModal(
        /* HTML */ `${renderDialogHeading("Account deletion")}
          <p>
            Deleting your account permanently removes your profile, listings and
            saved items. Make sure you have no active rentals first.
          </p>
          ${renderButton(
            "reset-demo",
            "Delete my account",
            "",
            "btn danger wide",
          )}`,
      );
      break;
    case "reset-demo":
      try {
        localStorage.removeItem(APP_CONFIG.storageKey);
      } catch {}
      closeModal();
      location.reload();
      break;
    case "verify-identity":
      showModal(
        /* HTML */ `${renderDialogHeading("Identity verification")}
          <p>Verification takes a few simple steps.</p>
          <div class="stack">
            <div class="notice">
              ${renderIcon("user")}1. Choose an account type and check the basic
              details.
            </div>
            <div class="notice">
              ${renderIcon("shield")}2. Redirect securely to your verification
              provider.
            </div>
            <div class="notice">
              ${renderIcon("check")}3. Return to RentIt with the verification
              result.
            </div>
          </div>
          ${renderButton("close", "Got it", "", "btn wide mt20")}`,
      );
      break;
    case "tax-summary":
      showModal(
        /* HTML */ `${renderDialogHeading("Tax & documents")}
          <p>Monthly overview · October 2026</p>
          <div class="cost-row">
            <span>Rental income</span>
            <strong>148.00 €</strong>
          </div>
          <div class="cost-row">
            <span>Tax calculation status</span>${renderBadge(
              "Awaiting calculation",
              "amber",
            )}
          </div>
          <div class="cost-row">
            <span>Documents</span>
            <strong>In preparation</strong>
          </div>
          ${renderButton("close", "Close", "", "btn wide mt20")}`,
      );
      break;
    case "payout-account":
      showModal(
        /* HTML */ `${renderDialogHeading("Payout account")}
          <p>Add the account where you would like to receive your payouts.</p>
          <label>Account holder</label>
          <input readonly value="${escapeHtml(getFullName())}" />
          <label class="mt20">IBAN</label>
          <input readonly value="HR •••• •••• •••• 1234" />
          ${renderButton("close", "Close", "", "btn wide mt20")}`,
      );
      break;
    case "receipt": {
      const idx = Number(el.dataset.id),
        data = [
          ["TI-0284", "Camera rental", 82.5],
          ["TI-0261", "Calculator rental payout", 24],
          ["TI-0251", "Speaker rental", 19.8],
          ["TI-0245", "Tent rental payout", 36],
        ][idx];
      showModal(
        /* HTML */ `${renderDialogHeading("Transaction details")}
          <p>${data[1]} · ${data[0]}</p>
          <div class="cost-row">
            <span>Status</span>${renderBadge(idx % 2 ? "Paid out" : "Recorded")}
          </div>
          <div class="cost-row total">
            <span>Amount</span>
            <strong>${formatCurrency(data[2])}</strong>
          </div>
          ${renderButton("close", "Close", "", "btn wide mt20")}`,
      );
      break;
    }
    case "read-notifications":
      appState.notificationsRead = true;
      renderCurrentRoute();
      showToast("All notifications marked as read.");
      break;
    case "assistant":
      showModal(
        /* HTML */ `${renderDialogHeading("Your RentIt assistant")}
          <p>Answers to common questions about renting, listing and support.</p>
          <div id="assistant-conversation" class="stack">
            <div class="notice">
              Hi! I can help with bookings, deposits, creating listings or
              reporting a problem. What would you like to know?
            </div>
          </div>
          <form id="assistant-form" class="chat-input" style="padding:18px 0 0">
            <input
              name="question"
              required
              placeholder="For example: How do I create a listing?"
              aria-label="Ask the assistant"
            />
            <button class="btn" type="submit" aria-label="Send question">
              ${renderIcon("send")}
            </button>
          </form>`,
      );
      break;
    case "google-login":
      window.location.href = `${API_URL}/api/v1/auth/google`;
      break;
    case "logout":
      try {
        await authService.logout();
        setSignedOut();
        navigateTo("login");
        showToast("Successfully logged out.");
      } catch (error) {
        console.error(error);
        showToast("Logout failed. Please try again.");
      }
      break;
    case "password": {
      const p = selectElement("#auth-password");
      p.type = p.type === "password" ? "text" : "password";
      el.setAttribute(
        "aria-label",
        p.type === "password" ? "Show password" : "Hide password",
      );
      break;
    }
    case "admin-filter":
      appState.adminFilter = el.dataset.filter;
      renderCurrentRoute();
      break;
    case "moderate-approve": {
      try {
          el.disabled = true;
          await listingService.reviewListing(
              Number(el.dataset.id),
              "approved",
              null,
              Number(el.dataset.version)
          );
          showToast("Listing approved.");
          await loadPendingListings();
      } catch (error) {
          showToast(error.message);
          await loadPendingListings();
      }
      break;
    }
    case "moderate-reject":
      showModal(
        /* HTML */ `${renderDialogHeading("Request listing changes")}
          <p>Clearly explain what the owner needs to change.</p>
          <form id="moderation-form" data-id="${escapeHtml(el.dataset.id)}" data-version="${escapeHtml(el.dataset.version)}">
            <label for="moderation-reason">Reason & instructions</label>
            <textarea
              id="moderation-reason"
              name="reason"
              required
              minlength="10"
              placeholder="For example: Add a photo showing all accessories listed in the description."
            ></textarea>
            <button type="submit" class="btn wide mt20">
              Record change request
            </button>
          </form>`,
      );
      break;
    case "user-details":
      showModal(
        /* HTML */ `${renderDialogHeading(el.dataset.name)}
          <p>${escapeHtml(el.dataset.email)}</p>
          <div class="cost-row">
            <span>Account type</span>
            <strong>Registered member</strong>
          </div>
          <div class="cost-row">
            <span>Status</span>${renderBadge("Active")}
          </div>
          <div class="cost-row">
            <span>Identity</span>${renderBadge("Confirmed", "", "shield")}
          </div>
          <hr />
          ${renderLink(
            "host/marko",
            "View public profile",
            "user",
            "btn light wide",
          )}${renderButton(
            "user-warning",
            "Add admin note",
            "file",
            "link small mt20",
            `data-name="${escapeHtml(el.dataset.name)}"`,
          )}`,
      );
      break;
    case "user-warning":
      showModal(
        /* HTML */ `${renderDialogHeading("Admin note")}
          <p>
            Member: ${escapeHtml(el.dataset.name)}. This note is not publicly
            visible.
          </p>
          <form id="user-note-form">
            <label for="user-note">Note</label>
            <textarea
              id="user-note"
              name="note"
              required
              minlength="10"
            ></textarea>
            <button type="submit" class="btn wide mt20">Save note</button>
          </form>`,
      );
      break;
  }
});

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement)) return;
  event.preventDefault();
  const f = new FormData(form);
  switch (form.id) {
    case "search-form":
      appState.query = String(f.get("query") || "").trim();
      appState.location = String(f.get("location") || "").trim();
      navigateTo("explore");
      break;
    case "product-booking-form": {
      const b = updateBookingPrice({ notify: true });
      if (!b) break;
      if (b.apiListingId && !isSignedIn()) {
        showToast("Sign in to request this rental.", "error");
        navigateTo("login");
        break;
      }
      appState.booking = b;
      saveLocalState();
      navigateTo("booking/" + form.dataset.id);
      break;
    }
    case "checkout-form": {
      const b = updateBookingPrice({ notify: true });
      if (!b) break;
      if (!f.has("terms")) {
        showToast("Review the rental terms and tick the confirmation box before sending your request.", "error");
        break;
      }
      const message = String(f.get("message") || "");
      if (b.apiListingId) {
        if (!isSignedIn()) {
          showToast("Sign in to request this rental.", "error");
          navigateTo("login");
          break;
        }
        try {
          const card = await paymentService.getCardStatus();
          appState.hasSavedPaymentCard = card.has_saved_card === true;
          if (!appState.hasSavedPaymentCard) {
            showToast("Save a card with Stripe before sending your rental request.", "error");
            break;
          }
          const request = await rentalService.createBooking({
            listingId: b.apiListingId,
            startDate: b.start,
            endDate: b.end,
            message,
          });
          appState.booking = { ...b, message, requestId: request.id, requestStatus: request.status };
          appState.rentalsTab = "requests";
          appState.rentalRequestsStatus = "idle";
        } catch (error) {
          showToast(error instanceof TypeError ? "The backend could not be reached. Check that it is running and try again." : error.message || "Could not send your rental request. Please try again.", "error");
          break;
        }
      } else {
        appState.booking = { ...b, message };
      }
      saveLocalState();
      navigateTo("booking-success");
      break;
    }
    case "handover-form": {
      const mode = form.dataset.mode === "return" ? "return" : "before";
      if ([0, 1, 2].some((i) => !appState.uploads[mode + "-" + i])) {
        showToast("Add three photos or use the example photos.");
        break;
      }
      if (
        ["equipment1", "equipment2", "equipment3", "condition"].some(
          (k) => !f.has(k),
        )
      ) {
        showToast("Check the equipment and tick every confirmation.");
        break;
      }
      if (mode === "return") {
        appState.returnDone = true;
        showModal(
          /* HTML */ `${renderDialogHeading("Return recorded.")}
            <div class="empty success" style="padding:25px 0 0">
              <div class="empty-icon">${renderIcon("check")}</div>
              <p>
                The return photos and condition report have been saved. You can
                now share your rental experience.
              </p>
              ${renderLink(
                "review",
                "Leave a review",
                "star",
                "btn wide",
              )}${renderLink(
                "rental/current",
                "Back to rental",
                "arrow",
                "link small mt20",
              )}
            </div>`,
        );
      } else {
        appState.handoverDone = true;
        navigateTo("rental/current");
        showToast("Pickup confirmed.");
      }
      break;
    }
    case "review-form":
      appState.reviews.push({
        rating: appState.rating,
        text: String(f.get("text") || ""),
      });
      saveLocalState();
      navigateTo("host/marko");
      showToast("Your review has been published.");
      break;
    case "listing-form": {
      if (appState.listing.imagesLoading) {
        showToast("Please wait until photos are processed.");
        break;
      }
      if (appState.listingStep === 2) {
        const from = parseDateInput(selectElement("#listing-from")?.value);
        const to = parseDateInput(selectElement("#listing-to")?.value);
        if (!from || !to) {
          showToast("Enter valid dates as DD/MM/YYYY.");
          break;
        }
      }
      captureListingDraft();
      const n = appState.listingStep;
      if (n === 2 && appState.listing.to < appState.listing.from) {
        showToast("The availability end date must be after the start date.");
        break;
      }
      if (n < 3) {
        appState.listingStep++;
        renderCurrentRoute();
        window.scrollTo(0, 0);
      } else {
        if (!f.has("listing-terms")) {
          showToast("Confirm that the listing details are accurate.");
          break;
        }
        if (!isSignedIn()) {
          showToast("Sign in to publish a listing.");
          break;
        }
        const submitButton = form.querySelector('button[type="submit"]');
        if (submitButton?.disabled) break;
        if (submitButton) {
          submitButton.disabled = true;
          submitButton.textContent = "Publishing...";
        }
        try {
          const created = currentRoute === "edit-listing" ? await listingService.updateListing(
            appState.editId,
            appState.listing
              ) : await listingService.createListing(
            appState.listing
          );
          appState.editId = null;
          appState.listing.images = [];
          appState.listing.imagesLoading = false;
          // Refresh the server-backed list after a successful creation.
          appState.ownListings = [];
          appState.publicListings = [];
          appState.categoryCounts = null;
          appState.publicListingsStatus = "idle";
          appState.ownListingsStatus = "idle";
          appState.ownListingsError = "";
          appState.listingStep = 0;
          navigateTo("listings");
          if (created.status === "active") {
            showToast("Listing published successfully.");
          } else {
            showToast("Listing submitted for review.");
          }
        } catch (error) {
          showToast(error.message || "Could not publish listing. Please try again.");
        } finally {
          if (submitButton) {
            submitButton.disabled = false;
            submitButton.textContent = "List an item";
          }
        }
      }
      break;
    }
    case "message-form": {
      const msg = String(f.get("message") || "").trim();
      if (!msg) return;
      appState.messages.push({
        chat: appState.chat,
        text: msg,
        time: new Date().toLocaleTimeString("en-GB", {
          hour: "2-digit",
          minute: "2-digit",
        }),
      });
      saveLocalState();
      const body = selectElement("#chat-body");
      body.insertAdjacentHTML(
        "beforeend",
        /* HTML */ `<div class="bubble me">
          ${escapeHtml(msg)}<small>Just now · ✓</small>
        </div>`,
      );
      form.reset();
      body.scrollTop = body.scrollHeight;
      break;
    }
    case "settings-form":
      for (const [k, v] of f.entries()) appState.profile[k] = String(v);
      saveLocalState();
      renderCurrentRoute();
      showToast("Profile changes saved.");
      break;
    case "ticket-form":
      if (!f.has("ticket-terms")) {
        showToast("Confirm that the information is accurate.");
        break;
      }
      appState.tickets.push({
        title: String(f.get("ticket-title")),
        description: String(f.get("description")),
        reason: String(f.get("reason")),
        resolution: String(f.get("resolution")),
        rental: String(f.get("rental")),
      });
      saveLocalState();
      navigateTo("tickets/current");
      showToast("Support request received.");
      break;
    case "ticket-reply-form":
      selectElement("#ticket-replies").insertAdjacentHTML(
        "beforeend",
        /* HTML */ `<div class="ticket-message">
          <div class="host-mini">
            ${renderAvatar("me")}
            <div>
              <h4>${escapeHtml(getFirstName() || "You")}</h4>
              <p>Just now</p>
            </div>
          </div>
          <p>${escapeHtml(f.get("reply"))}</p>
        </div>`,
      );
      form.reset();
      showToast("Reply added.");
      break;
    case "auth-form":
      showToast("Please continue with Google to sign in.");
      break;
    case "forgot-form":
      showModal(
        /* HTML */ `${renderDialogHeading("Check your email.")}
          <div class="empty success" style="padding:20px 0 0">
            <div class="empty-icon">${renderIcon("mail")}</div>
            <p>
              If an account exists, we have sent a recovery link to
              <b>${escapeHtml(f.get("forgot-email"))}</b>.
            </p>
            ${renderLink("login", "Back to sign in", "back", "btn wide mt20")}
          </div>`,
      );
      break;
    case "cancel-form":
      closeModal();
      showToast("Cancellation request sent.");
      break;
    case "assistant-form": {
      const q = String(f.get("question")).toLocaleLowerCase("en");
      let index = q.includes("deposit")
        ? 1
        : q.includes("photo")
          ? 2
          : q.includes("problem") || q.includes("damag")
            ? 3
            : q.includes("cancel")
              ? 4
              : q.includes("listing") || q.includes("publish")
                ? 5
                : 0;
      selectElement("#assistant-conversation").insertAdjacentHTML(
        "beforeend",
        /* HTML */ `<div class="bubble me">
            ${escapeHtml(f.get("question"))}
          </div>
          <div class="notice">${faqs[index][1]}</div>`,
      );
      form.reset();
      break;
    }
    case "admin-note-form":
      selectElement("#admin-notes").insertAdjacentHTML(
        "beforeend",
        /* HTML */ `<div class="notice mt20">
          ${renderIcon("file")}
          <p>
            <b>Ana Kovač · just now</b>
            <br />${escapeHtml(f.get("note"))}
          </p>
        </div>`,
      );
      form.reset();
      showToast("Internal note added.");
      break;
    case "admin-decision-form":
      if (!f.get("decision")) {
        showToast("Choose a proposed outcome.");
        break;
      }
      appState.adminDecision = String(f.get("decision"));
      showModal(
        /* HTML */ `${renderDialogHeading("Outcome recorded.")}
          <p>${escapeHtml(appState.adminDecision)}</p>
          <div class="notice">
            ${renderIcon("file")}
            <p>${escapeHtml(f.get("reason"))}</p>
          </div>
          ${renderLink(
            "admin/tickets",
            "Back to requests",
            "arrow",
            "btn wide mt20",
          )}`,
      );
      break;
    case "moderation-form": {
      const reason = String(f.get("reason") || "").trim();

      if (!reason) {
          showToast("Rejection reason is required.");
          break;
      }

      const submitButton = form.querySelector('button[type="submit"]');
      if (submitButton?.disabled) break;

      try {
          if (submitButton) submitButton.disabled = true;

          await listingService.reviewListing(
              Number(form.dataset.id),
              "rejected",
              reason,
              Number(form.dataset.version)
          );

          closeModal();
          showToast("Change request recorded.");
          await loadPendingListings();

      } catch (error) {
          showToast(error.message);
          await loadPendingListings();
      }

      break;
  }
    case "user-note-form":
      closeModal();
      showToast("Admin note saved.");
      break;
  }
});

document.addEventListener("change", async (event) => {
  const el = event.target;
  if (el.id === "listing-images") {
    const files = Array.from(el.files);
    const draft = appState.listing;

    if ((draft.images || []).length + files.length > 3) {
        showToast("Choose a maximum of 3 photos.");
        el.value = "";
        return;
    }

    draft.imagesLoading = true;
    el.disabled = true;

    try {
        const images = [];

        for (const file of files) {
            images.push(await prepareListingImage(file));
        }

        draft.images = [...(draft.images || []), ...images];

    } catch (error) {
        showToast(error.message);

    } finally {
        draft.imagesLoading = false;

        if (
            appState.listing === draft &&
            (currentRoute === "new-listing" || currentRoute === "edit-listing") &&
            appState.listingStep === 1
        ) {
            renderCurrentRoute();
        }
    }

    return;
  }
  if (el.name === "category-filter") {
    appState.category = el.value;
    renderCurrentRoute();
  }
  if (el.id === "sort") {
    appState.sort = el.value;
    renderCurrentRoute();
  }
  if (el.id === "price-range") {
    appState.maxPrice = Number(el.value);
    renderCurrentRoute();
  }
  if (el.id === "verified-filter") {
    appState.verifiedOnly = el.checked;
    renderCurrentRoute();
  }
  if (el.id === "date-start" || el.id === "date-end") {
    updateBookingPrice({ notify: true });
  }
  if (el.id === "ticket-priority") filterAdminRequests();
  if (el.dataset.upload && el.files?.[0]) {
    const file = el.files[0];
    if (!file.type.startsWith("image/")) {
      showToast("Choose an image file.");
      return;
    }
    if (file.size > 8 * 1024 * 1024) {
      showToast("The maximum photo size is 8 MB.");
      return;
    }
    const url = URL.createObjectURL(file);
    appState.uploads[el.dataset.upload] = url;
    const slot = el.closest(".upload-slot");
    let img = slot.querySelector("img");
    if (!img) {
      img = document.createElement("img");
      slot.prepend(img);
    }
    img.src = url;
    img.alt = "Photo added";
    slot.querySelector(".upload-label").textContent = "Change photo";
    showToast("Photo added.");
  }
});

document.addEventListener("input", (event) => {
  const el = event.target;
  if (el.id === "price-range")
    selectElement("#price-label").textContent = "Up to " + el.value + " €";
  if (el.id === "contact-search")
    selectElements(".chat-contact").forEach(
      (c) =>
        (c.hidden = !c.textContent
          .toLocaleLowerCase("en")
          .includes(el.value.toLocaleLowerCase("en"))),
    );
  if (el.id === "admin-user-search")
    selectElements("#users-table tbody tr").forEach(
      (r) =>
        (r.hidden = !r.textContent
          .toLocaleLowerCase("en")
          .includes(el.value.toLocaleLowerCase("en"))),
    );
  if (el.id === "admin-ticket-search") filterAdminRequests();
  if (el.id === "faq-search") {
    const list = faqs.filter(([q, a]) =>
      (q + " " + a)
        .toLocaleLowerCase("en")
        .includes(el.value.toLocaleLowerCase("en")),
    );
    selectElement("#faq-results").innerHTML = list.length
      ? list
          .map(
            ([q, a]) =>
              /* HTML */ `<details class="faq">
                <summary>${q}</summary>
                <p>${a}</p>
              </details>`,
          )
          .join("")
      : '<p class="small">No answer matches that search. Try another phrase or open a support request.</p>';
  }
});

document.addEventListener("keydown", (event) => {
  if (!selectElement("#modal-root").children.length) return;
  if (event.key === "Escape") closeModal();
  if (event.key === "Tab") {
    const focusable = selectElements(
      "#modal-root a[href], #modal-root button:not([disabled]), #modal-root input, #modal-root select, #modal-root textarea",
    ).filter((el) => !el.hidden);
    const first = focusable[0],
      last = focusable.at(-1);
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  }
});

// Normalize valid dates when the user leaves a field; never interrupt typing.
document.addEventListener("focusout", (event) => {
  const el = event.target;
  if (!["date-start", "date-end", "listing-from", "listing-to"].includes(el.id)) return;
  const iso = parseDateInput(el.value);
  if (iso) el.value = formatDateForInput(iso);
});
