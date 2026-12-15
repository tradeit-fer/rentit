/**
 * @file scripts/pages/admin-listing-review.js
 * Page template: admin listing review. Keep presentation here and data operations in the core/service layer.
 */
"use strict";

/**
 * Render the admin listing review screen using the shared RentIt design system.
 * @returns {string} HTML for this view.
 */
function renderAdminModerationPage() {
    if (!isAdmin()) {
        return renderAccountLayout(
            "<p>Administrator access required.</p>",
            true
        );
    }

    const listings = appState.pendingListings;

    let content;

    if (
        appState.pendingListingsStatus === "loading" ||
        appState.pendingListingsStatus === "idle"
    ) {
        content = "<p>Loading listings...</p>";

    } else if (appState.pendingListingsStatus === "error") {
        content = `<p>${escapeHtml(appState.pendingListingsError)}</p>`;

    } else if (listings.length === 0) {
        content = "<p>No listings awaiting review.</p>";

    } else {
        content = listings.map(p => `
            <article class="rental-card">

                <div class="grow">
                    ${renderBadge("Review required", "amber")}

                    <h3>${escapeHtml(p.title)}</h3>

                    <p>${escapeHtml(p.category)}</p>

                    <p>${escapeHtml(p.description)}</p>

                    <p>
                        <b>AI reason:</b>
                        ${escapeHtml(
                            p.moderation.content_version === p.content_version
                                ? p.moderation.reason
                                : "Listing has changed. Please refresh."
                        )}
                    </p>

                    <p>Content version: ${escapeHtml(p.content_version)}</p>

                    <p>Images: ${p.images?.length || 0}</p>
                    <div class="flex gap8" style="flex-wrap:wrap;">
                        ${(p.images || [])
                            .filter(image =>
                                image.startsWith("data:image/jpeg;base64,")
                            )
                            .map((image, index) => `
                                <img
                                    class="moderation-photo"
                                    src="${escapeHtml(image)}"
                                    alt="Listing photo ${index + 1}"
                                    style="max-width:100%;
                                        max-height:320px;
                                        object-fit:contain;"
                                />
                            `).join("")}
                    </div>
                </div>

                <div class="rental-actions">
                    <b>${formatCurrency(p.price_per_day / 100)}</b>

                    <div class="flex">
                        ${renderButton(
                            "moderate-reject",
                            "Request changes",
                            "",
                            "btn light small",
                            `data-id="${escapeHtml(p.id)}"
                             data-version="${escapeHtml(p.content_version)}"
                             ${p.moderation.content_version !== p.content_version ? "disabled" : ""}`
                        )}

                        ${renderButton(
                            "moderate-approve",
                            "Approve",
                            "check",
                            "btn small",
                            `data-id="${escapeHtml(p.id)}"
                             data-version="${escapeHtml(p.content_version)}"
                             ${p.moderation.content_version !== p.content_version || (p.images || []).some(image => !image.startsWith("data:image/jpeg;base64,")) ? "disabled" : ""}`
                        )}
                    </div>
                </div>

            </article>
        `).join("");
    }

    return renderAccountLayout(`
        ${renderPageHeading(
            "Listing review",
            "Automatic checks help. The final review is yours.",
            renderBadge(`${listings.length} awaiting review`, "amber")
        )}

        <div class="stack mt28">
            ${content}
        </div>
    `, true);
}
