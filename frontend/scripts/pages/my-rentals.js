/** My rentals displays requests saved by the backend. */
"use strict";

function renderRentalsPage() {
  const tab = appState.rentalsTab;
  const requests = appState.rentalRequests;
  const active = requests.filter((r) => ["confirmed", "active"].includes(r.rental_status));
  const completed = requests.filter((r) => r.rental_status === "completed");
  const pending = requests.filter((r) => !["confirmed", "active", "completed"].includes(r.rental_status));
  const groups = { active, requests: pending, completed, owner: appState.ownerRentalRequests };
  const rows = groups[tab] || [];
  const statusLabels = {
    pending: "Awaiting confirmation",
    payment_pending: "Payment pending",
    confirmed: "Confirmed",
    active: "Active rental",
    completed: "Completed",
    rejected: "Rejected",
    cancelled: "Cancelled",
  };

  function renderRequest(r) {
    const status = statusLabels[r.rental_status || r.status] || r.rental_status || r.status;
    const image = r.listing_image && /^(data:image\/(jpeg|png|webp);base64,|https?:\/\/)/i.test(r.listing_image)
      ? r.listing_image : null;
    const acceptAction = tab === "owner" && r.status === "pending"
      ? `<button type="button" class="btn small" data-action="accept-rental" data-request-id="${Number(r.id)}">Accept request</button>`
      : "";
    return `<article class="rental-card">
      ${image ? `<img src="${escapeHtml(image)}" alt="${escapeHtml(r.listing_title)}" />` : renderImage("calculator.svg", r.listing_title)}
      <div>
        <span class="small muted">REQUEST #${escapeHtml(r.id)}</span>
        <h3>${escapeHtml(r.listing_title)}</h3>
        <p>${renderIcon("calendar")} ${formatDate(r.start_date)} – ${formatDate(r.end_date)}</p>
        <p class="mt12">${tab === "owner" ? "Renter: " + escapeHtml(r.renter_name) : "Owner: " + escapeHtml(r.owner_name)}</p>
      </div>
      <div class="rental-actions">
        ${renderBadge(escapeHtml(status), ["pending", "payment_pending"].includes(r.status) ? "amber" : "")}
        ${r.total_cents == null ? "" : `<div><b>${formatCurrency(r.total_cents / 100)}</b><br /><small>total including fees</small></div>`}
        ${acceptAction}
        ${renderLink("product/api-" + Number(r.listing_id), "View listing", "arrow", "btn small light")}
      </div>
    </article>`;
  }

  let content;
  if (!isSignedIn()) {
    content = `<div class="card empty"><h2>Sign in to see your rentals</h2>${renderLink("login", "Sign in")}</div>`;
  } else if (appState.rentalRequestsStatus === "loading" || appState.rentalRequestsStatus === "idle") {
    content = `<div class="card empty"><p>Loading your rentals…</p></div>`;
  } else if (appState.rentalRequestsStatus === "error") {
    content = `<div class="card empty"><p>${escapeHtml(appState.rentalRequestsError)}</p>${renderButton("retry-rental-requests", "Try again")}</div>`;
  } else {
    content = rows.length ? rows.map(renderRequest).join("") :
      `<div class="card empty"><div class="empty-icon">${renderIcon("calendar")}</div>
        <h2>No ${tab === "owner" ? "owner requests" : tab === "requests" ? "rental requests" : tab + " rentals"} yet.</h2>
        <p>${tab === "requests" ? "Requests you send to owners will appear here." : "Your rentals will appear here when their status changes."}</p>
        ${renderLink("explore", "Find your next rental", "search")}</div>`;
  }
  return renderAccountLayout(`${renderPageHeading("My rentals", "Keep track of your rental requests and agreements.", renderLink("explore", "Find a new rental", "plus", "btn small"))}
    <div class="tabs">${[
      ["active", "Active", active.length],
      ["requests", "My requests", pending.length],
      ["completed", "Completed", completed.length],
      ["owner", "As an owner", appState.ownerRentalRequests.length],
    ].map(([id, label, count]) => renderButton("rental-tab", `${label} <b>${count}</b>`, "", `tab ${tab === id ? "active" : ""}`, `data-tab="${id}"`)).join("")}</div>
    ${content}
    <div class="notice mt28">${renderIcon("help")}<p>Need help with a rental? ${renderLink("support", "Help centre", "", "link")}</p></div>`);
}
