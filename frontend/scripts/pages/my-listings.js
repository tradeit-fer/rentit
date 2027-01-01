/** My listings — real, authenticated account listings from GET /api/v2/listings. */
"use strict";

function renderMyListingStatus(listing) {
  switch (listing.status) {
    case "active":
      return renderBadge("Active");

    case "pending_review":
      return renderBadge("Pending review", "amber");

    case "archived":
      return renderBadge("Archived", "gray");

    case "rejected": {
      const badge = renderBadge("Rejected", "red");
      const reason = listing.rejection_reason?.trim();

      if (!reason) return badge;

      return `${badge}
        <p class="listing-rejection-reason">
          <strong>Rejection reason</strong><br>${escapeHtml(reason)}
        </p>`;
    }

    default:
      return renderBadge("Unavailable", "gray");
  }
}

function renderMyListingActions(listing) {
  if (!["active", "pending_review", "rejected"].includes(listing.status)) {
    return "—";
  }

  const attrs = `data-id="${escapeHtml(listing.id)}"`;

  return `<div class="flex gap8">
    ${renderButton("edit-listing", "Edit", "", "btn light small", attrs)}
    ${renderButton("archive-listing", "Archive", "", "btn light small", attrs)}
  </div>`;
}

function renderMyListingsPage() {
  const status = appState.ownListingsStatus;
  const listings = appState.ownListings;
  const content = !isSignedIn()
    ? '<p class="muted">Sign in to view your listings.</p>'
    : status === "loading" || status === "idle"
      ? '<p class="muted">Loading your listings…</p>'
      : status === "error"
        ? `<p role="alert">${escapeHtml(appState.ownListingsError)}</p>`
        : !listings.length
          ? '<p class="muted">You have not published any listings yet.</p>'
          : `<div class="table-scroll"><table class="my-listings-table">
              <thead><tr><th>Item</th><th>Price / day</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>${listings.map((p) => /* HTML */ `<tr>
                <td><div class="flex">
                  <div><div class="table-name">${escapeHtml(p.title || "Untitled listing")}</div>
                  <div class="table-sub">${escapeHtml(p.category || "")}</div></div>
                </div></td>
                <td class="listing-price">${formatCurrency(Number(p.price_per_day || 0) / 100)}</td>
                <td class="listing-status">${renderMyListingStatus(p)}</td>
                <td class="listing-actions">${renderMyListingActions(p)}</td>
              </tr>`).join("")}</tbody></table></div>`;
  return renderAccountLayout(
    /* HTML */ `${renderPageHeading("My listings", "Your things could be someone else's next great plan.", renderLink("new-listing", "New listing", "plus", "btn small"))}
      <div class="grid3">
        ${renderStatisticCard("My listings", status === "loaded" ? String(listings.length) : "—", "box")}
        ${renderStatisticCard("Views this month", "—", "eye")}
        ${renderStatisticCard("Rental earnings", "—", "wallet")}
      </div>
      <section class="section-card mt28">
        <div class="section-card-head"><h3>All listings</h3></div>
        <div style="padding: 18px 24px">${content}</div>
      </section>
      <div class="notice mt28">${renderIcon("info")}
        <p><b>A great listing starts with a great photo.</b> Show the item from several angles,
        include accessories and describe its condition honestly.</p>
      </div>`,
  );
}
