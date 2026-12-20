/** Booking and rental requests backed by the RentIt API. */
"use strict";

const rentalService = {
  async getRequests(perspective = "renter") {
    const response = await fetch(`${API_URL}/api/v2/rentals/requests?perspective=${encodeURIComponent(perspective)}`, {
      credentials: "include",
      cache: "no-store",
    });
    if (!response.ok) throw new Error("Could not load rental requests. Please try again.");
    const requests = await response.json();
    if (!Array.isArray(requests)) throw new Error("Unexpected rental requests response.");
    return requests;
  },
  async createBooking({ listingId, startDate, endDate, message, termsVersion = "v1.0" }) {
    const csrfToken = await authService.getCsrfToken();
    const response = await fetch(`${API_URL}/api/v2/rentals`, {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify({
        listing_id: Number(listingId),
        start_date: startDate,
        end_date: endDate,
        message_to_owner: message || null,
        accepted_terms_version: termsVersion,
      }),
    });

    if (!response.ok) {
      if (response.status === 401) throw new Error("Sign in before requesting a rental.");
      if (response.status === 403) throw new Error("Your session expired. Please sign in again.");
      if (response.status === 400) throw new Error("This listing could not be booked for the selected dates. It may be unavailable. Choose another date or listing.");
      throw new Error("We couldn't send your rental request. Please try again.");
    }

    return response.json();
  },
};
