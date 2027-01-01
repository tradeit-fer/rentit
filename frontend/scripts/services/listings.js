/** Create listings using the authenticated backend API. */
"use strict";

const listingService = {
  /** Load all public listings, including subsequent pages. */
  async getPublicListings(filters = {}) {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(filters)) {
      if (value !== null && value !== undefined && value !== "") params.set(key, String(value));
    }
    const results = [];
    const limit = 100;
    for (let page = 1; ; page++) {
      const response = await fetch(`${API_URL}/api/v2/listings?${params.toString()}${params.size ? "&" : ""}page=${page}&limit=${limit}`, {
        credentials: "include",
        cache: "no-store",
      });
      if (!response.ok) throw new Error(`Could not load public listings (${response.status}).`);
      const batch = await response.json();
      if (!Array.isArray(batch)) throw new Error("Unexpected listings response.");
      results.push(...batch);
      if (batch.length < limit) return results;
    }
  },
  async getPublicListing(listingId) {
    const response = await fetch(`${API_URL}/api/v2/listings/${encodeURIComponent(listingId)}`, {
      credentials: "include",
      cache: "no-store",
    });
    if (!response.ok) throw new Error(`Could not load listing (${response.status}).`);
    return response.json();
  },
  // The public endpoint is paginated and has no owner filter. Fetch every page
  // before selecting the signed-in user's listings.
  async getMyListings(ownerId) {
    if (!ownerId) return [];
    const response = await fetch(
        `${API_URL}/api/v2/listings/me`,
        {
            credentials: "include",
            cache: "no-store",
        }
    );
    if (!response.ok) {
        throw new Error(
            `Could not load listings (${response.status}).`
        );
    }
    return response.json();
  },
  async createListing(draft) {
    const payload = this.buildListingPayload(draft);
    if (!payload.title || !payload.category || !payload.location ||
        !Number.isSafeInteger(payload.price_per_day) || payload.price_per_day < 0 ||
        !Number.isSafeInteger(payload.deposit) || payload.deposit < 0) {
      throw new Error("Please enter valid listing details and prices.");
    }
    // Re-fetch on each create to avoid stale tokens after a login/session change.
    const csrfToken = await authService.getCsrfToken();
    const response = await fetch(`${API_URL}/api/v2/listings`, {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      let detail;
      try {
        const body = await response.json();
        detail = typeof body.detail === "string" ? body.detail : body.detail?.message;
      } catch (_) { /* Response may not be JSON. */ }
      if (response.status === 401) throw new Error("Sign in to publish a listing.");
      if (response.status === 403) throw new Error("Session expired. Please sign in again.");
      throw new Error(detail || `Publishing failed (${response.status}).`);
    }
    return response.json();
  },
  async getPendingListings() {
    const response = await fetch(
        `${API_URL}/api/v2/listings/pending-review`,
        {
            credentials: "include",
            cache: "no-store"
        }
    );

    if (!response.ok) {
        throw new Error("Could not load pending listings.");
    }

    return response.json();
  },
  async getAiModeration(listingId) {
    const response = await fetch(
        `${API_URL}/api/v2/listings/${listingId}/moderation`,
        {
            credentials: "include",
            cache: "no-store"
        }
    );

    if (!response.ok) {
        throw new Error("Could not load AI moderation.");
    }

    return response.json();
  },
  async reviewListing(listingId, status, reason, contentVersion) {
    const csrfToken = await authService.getCsrfToken();

    const response = await fetch(
        `${API_URL}/api/v2/listings/${listingId}/review`,
        {
            method: "PATCH",
            credentials: "include",
            headers: {
                "Content-Type": "application/json",
                "X-CSRF-Token": csrfToken
            },
            body: JSON.stringify({
                status: status,
                reason: reason,
                content_version: contentVersion
            })
        }
    );

    if (!response.ok) {
        if (response.status === 409) {
            throw new Error("Listing has changed. Please refresh.");
        }

        throw new Error("Could not review listing.");
    }

    return response.json();
  },
  buildListingPayload(draft) {
    const euroToCents = value => Math.round(Number(value) * 100);

    return {
        title: String(draft.title || "").trim(),
        description: String(draft.description || "").trim(),
        category: String(draft.category || "").trim(),
        location: String(draft.location || "").trim(),
        price_per_day: euroToCents(draft.price),
        deposit: euroToCents(draft.deposit),
        tags: draft.tags || [],
        features: draft.features || [],
        images: draft.images || []
    };
  },
  async archiveListing(listingId) {
    const csrfToken = await authService.getCsrfToken();
    const response = await fetch(
      `${API_URL}/api/v2/listings/${listingId}/archive`,
      {
        method: "PATCH",
        credentials: "include",
        headers: {
          "X-CSRF-Token": csrfToken
        }
      }
    );

    if (!response.ok) {
      if (response.status === 401) {
        throw new Error("Please sign in again.");
      }

      if (response.status === 403) {
        throw new Error("You do not have permission to archive this listings.");
      }

      if (response.status === 409) {
        throw new Error("Listing cannot be archived.");
      }

      throw new Error("Could not archive listing.");
    }
  },
  async updateListing(listingId, draft) {
    const payload = {
        ...this.buildListingPayload(draft),
        content_version: draft.content_version
    };

    const csrfToken = await authService.getCsrfToken();

    const response = await fetch(
        `${API_URL}/api/v2/listings/${listingId}`,
        {
            method: "PUT",
            credentials: "include",
            headers: {
                "Content-Type": "application/json",
                "X-CSRF-Token": csrfToken
            },
            body: JSON.stringify(payload)
        }
    );

    if (!response.ok) {
        if (response.status === 409) {
            throw new Error(
                "Listing has changed. Reopen it before editing."
            );
        }

        throw new Error("Could not update listing.");
    }

    return response.json();
  },
};
