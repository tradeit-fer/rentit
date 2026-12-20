"use strict";

const paymentService = {
  async startCardSetup(listingId) {
    const csrfToken = await authService.getCsrfToken();
    const response = await fetch(`${API_URL}/api/v2/payments/card-setup`, {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify({ listing_id: listingId }),
    });
    if (!response.ok) {
      if (response.status === 401) throw new Error("Sign in before saving a payment card.");
      throw new Error("Could not start Stripe card setup. Check that the backend is running.");
    }
    return response.json();
  },

  async getCardStatus() {
    const response = await fetch(`${API_URL}/api/v2/payments/card-status`, {
      credentials: "include",
      cache: "no-store",
    });
    if (!response.ok) throw new Error("Could not check the saved payment card.");
    return response.json();
  },

  async refreshBookingCardStatus() {
    const status = document.querySelector("#payment-card-status");
    const button = document.querySelector("#save-payment-card");
    if (!status || !button) return;
    try {
      const result = await this.getCardStatus();
      appState.hasSavedPaymentCard = result.has_saved_card === true;
      if (result.has_saved_card) {
        status.textContent = "A card is saved securely with Stripe for the refundable deposit.";
        button.textContent = "Update saved card";
        button.dataset.hasSavedCard = "true";
      }
    } catch {
      appState.hasSavedPaymentCard = false;
      // The form remains usable in local demo mode while the API is unavailable.
    }
  },
};
