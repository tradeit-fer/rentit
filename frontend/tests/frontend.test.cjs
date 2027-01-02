/** DOM integration tests. Run `npm install` once, then `npm test`. No browser is started. */
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { JSDOM, VirtualConsole } = require("jsdom");
const root = path.resolve(__dirname, "..");

test("My rentals loads saved requests from the API", async () => {
  const saved = {
    id: 12, listing_id: 7, listing_title: "Projector", owner_name: "Owner",
    renter_name: "Renter", start_date: "2027-01-10", end_date: "2027-01-11",
    status: "pending", total_cents: 1320,
  };
  const a = createApp(null, async (url) => {
    if (String(url).includes("/api/v2/rentals/requests")) {
      return { ok: true, json: async () => String(url).includes("perspective=renter") ? [saved] : [] };
    }
    return new Promise(() => {});
  });
  try {
    a.evaluate('setSignedInUser({id:"renter-1",name:"Renter"})');
    a.route("rentals");
    for (let i = 0; i < 10 && a.evaluate("appState.rentalRequestsStatus") !== "loaded"; i++) {
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
    assert.match(a.d.querySelector("main").textContent, /Projector/);
    assert.match(a.d.querySelector("main").textContent, /Awaiting confirmation/);
    a.click('[data-tab="active"]');
    assert.doesNotMatch(a.d.querySelector("main").textContent, /Projector/);
  } finally { a.close(); }
});
// `fetchImpl` stands in for the backend; by default the session check never answers.
function createApp(saved, fetchImpl) {
  const errors = [];
  const consoleBridge = new VirtualConsole();
  consoleBridge.on("jsdomError", (e) => errors.push(e.message));
  const dom = new JSDOM(fs.readFileSync(path.join(root, "index.html"), "utf8"), {
    url: "https://rentit.example/",
    runScripts: "outside-only",
    pretendToBeVisual: true,
    virtualConsole: consoleBridge,
  });
  const w = dom.window;
  w.scrollTo = () => {};
  w.fetch = fetchImpl || (() => new Promise(() => {}));
  w.HTMLElement.prototype.scrollIntoView = () => {};
  w.URL.createObjectURL = () => "blob:sample-image";
  if (saved) w.localStorage.setItem("rentit.frontend.v1", saved);
  const context = dom.getInternalVMContext();
  for (const tag of w.document.querySelectorAll("script[src]")) {
    const source = tag.getAttribute("src");
    new vm.Script(fs.readFileSync(path.join(root, source), "utf8"), {
      filename: source,
    }).runInContext(context);
  }
  const evaluate = (s) => vm.runInContext(s, context);
  function route(p) {
    w.history.replaceState(null, "", "#/" + p);
    evaluate("renderCurrentRoute()");
  }
  function submit(selector) {
    const form = w.document.querySelector(selector);
    assert.ok(form, selector);
    form.dispatchEvent(new w.Event("submit", { bubbles: true, cancelable: true }));
  }
  function click(selector) {
    const el = w.document.querySelector(selector);
    assert.ok(el, selector);
    el.click();
  }
  function field(selector, value) {
    const el = w.document.querySelector(selector);
    assert.ok(el, selector);
    if (el.type === "checkbox") el.checked = value;
    else el.value = value;
    return el;
  }
  return {
    dom,
    w,
    d: w.document,
    errors,
    evaluate,
    route,
    submit,
    click,
    field,
    close: () => dom.window.close(),
  };
}

test("all 35 routes and additional states render with valid local assets and labels", () => {
  const a = createApp();
  try {
    const routes = a.evaluate("screenGroups.flatMap(group=>group[1].map(row=>row[0]))");
    assert.equal(routes.length, 35);
    function check(label) {
      assert.ok(a.d.querySelector("main"), label + ": main");
      const ids = [...a.d.querySelectorAll("[id]")].map((el) => el.id);
      assert.equal(new Set(ids).size, ids.length, label + ": duplicate ids");
      for (const img of a.d.querySelectorAll("img")) {
        assert.ok(img.hasAttribute("alt"), label + ": image alt");
        const src = img.getAttribute("src");
        if (!/^(blob:|data:|https?:)/.test(src))
          assert.ok(fs.existsSync(path.join(root, src)), label + ": " + src);
      }
      for (const el of a.d.querySelectorAll("label[for]"))
        assert.ok(a.d.getElementById(el.htmlFor), label + ": label " + el.htmlFor);
      assert.doesNotMatch(a.d.querySelector("#app").textContent, /\b(?:undefined|NaN)\b/, label);
      assert.equal(a.d.querySelectorAll("en").length, 0, label + ": invalid translated hr");
      for (const el of a.d.querySelectorAll("a,button")) {
        const name =
          el.textContent.trim() ||
          el.getAttribute("aria-label") ||
          el.getAttribute("title") ||
          el.querySelector("img[alt]")?.alt;
        assert.ok(name, label + ": unnamed " + el.outerHTML.slice(0, 170));
      }
    }
    for (const route of routes) {
      a.route(route);
      check(route);
    }
    for (let step = 0; step < 4; step++) {
      a.evaluate("appState.listingStep=" + step);
      a.route("new-listing");
      check("wizard " + step);
    }
    for (const tab of ["profile", "security", "notifications", "privacy"]) {
      a.evaluate("appState.settingsTab=" + JSON.stringify(tab));
      a.route("settings");
      check("settings " + tab);
    }
    a.route("register");
    check("signup");
    assert.deepEqual(a.errors, []);
  } finally {
    a.close();
  }
});

test("Explore sends search, category, price and sorting to Listings API", async () => {
  const urls = [];
  const camera = {id: 51, title: "Camera", category: "Photo & video", location: "Zagreb", description: "Digital camera", price_per_day: 500, deposit: 1000, is_available: true};
  const a = createApp(null, async (url) => {
    const value = String(url);
    if (value.includes("/api/v2/listings?")) {
      urls.push(value);
      return {ok: true, json: async () => [camera]};
    }
    return new Promise(() => {});
  });
  const waitForLoaded = async () => {
    for (let i = 0; i < 20 && a.evaluate("appState.publicListingsStatus") !== "loaded"; i++)
      await new Promise((resolve) => setTimeout(resolve, 0));
    assert.equal(a.evaluate("appState.publicListingsStatus"), "loaded");
  };
  try {
    a.route("explore");
    await waitForLoaded();
    assert.match(a.d.querySelector(".filters").textContent, /All\s*1/);
    a.field('[name="query"]', "camera");
    a.submit("#search-form");
    await waitForLoaded();
    assert.ok(urls.some((url) => url.includes("search=camera")));
    assert.equal(a.d.querySelectorAll(".product-card").length, 1);
    assert.ok(a.d.querySelector('a[href="#/product/api-51"]'));
    a.evaluate('appState.category = "Photo & video"; appState.maxPrice = 20; appState.sort = "price-up"');
    a.route("explore");
    await waitForLoaded();
    const latest = new URL(urls.at(-1));
    assert.equal(latest.searchParams.get("category"), "Photo & video");
    assert.equal(latest.searchParams.get("max_price"), "2000");
    assert.equal(latest.searchParams.get("sort"), "price_asc");
    assert.match(a.d.querySelector(".filters").textContent, /All\s*1/, "category totals stay stable after filtering");
    a.route("dashboard");
    const count = urls.length;
    a.route("explore");
    await waitForLoaded();
    assert.ok(urls.length > count, "re-entering Explore refreshes the catalogue");
    a.route("product/api-51");
    assert.match(a.d.querySelector("#app").textContent, /Digital camera/);
  } finally {
    a.close();
  }
});

test("Stripe return loads the requested listing after a page reload", async () => {
  const listing = { id: 51, title: "Weekend camera", price_per_day: 2500, deposit: 15000, is_available: true };
  const a = createApp(JSON.stringify({ booking: { product: "api-51", apiListingId: 51, start: "2027-01-10", end: "2027-01-11", days: 1 } }), async (url) => {
    if (String(url).endsWith("/api/v2/listings/51")) return { ok: true, json: async () => listing };
    if (String(url).includes("/api/v2/payments/card-status")) return { ok: true, json: async () => ({ has_saved_card: true }) };
    return new Promise(() => {});
  });
  try {
    a.route("booking/api-51");
    for (let i = 0; i < 20 && !a.d.querySelector("#checkout-form"); i++) await new Promise((resolve) => setTimeout(resolve, 0));
    assert.match(a.d.querySelector("#checkout-form").textContent, /Payment method/);
    assert.match(a.d.querySelector("#app").textContent, /Weekend camera/);
    assert.equal(a.d.querySelector("#save-payment-card").dataset.listingId, "api-51");
    assert.equal(a.d.querySelector("#date-start").value, "10/01/2027");
  } finally { a.close(); }
});

test("failed booking listing loads show an error without retrying repeatedly", async () => {
  let requests = 0;
  const a = createApp(null, async (url) => {
    if (String(url).endsWith("/api/v2/listings/51")) {
      requests++;
      return { ok: false, status: 404 };
    }
    return new Promise(() => {});
  });
  try {
    a.route("booking/api-51");
    await new Promise((resolve) => setTimeout(resolve, 10));
    assert.match(a.d.querySelector('[role="alert"]').textContent, /Could not load listing/);
    assert.equal(requests, 1);
  } finally { a.close(); }
});

test("booking enforces the 24-hour limit and calculates the configured platform fee", () => {
  const a = createApp();
  try {
    a.route("product/camera");
    assert.equal(a.d.querySelector("#date-start").type, "text");
    assert.equal(a.d.querySelector("#date-start").placeholder, "DD/MM/YYYY");
    assert.equal(a.evaluate('parseDateInput("20112026")'), "2026-11-20");
    assert.equal(a.evaluate('parseDateInput("31/02/2026")'), null);
    a.field("#date-start", "2026-11-20");
    a.field("#date-end", "2026-11-19");
    a.submit("#product-booking-form");
    assert.equal(a.w.location.hash, "#/product/camera");
    assert.equal(a.evaluate("updateBookingPrice()"), null);
    a.field("#date-end", "2026-11-22");
    a.submit("#product-booking-form");
    assert.equal(a.w.location.hash, "#/product/camera");
    assert.match(a.d.querySelector("#date-error").textContent, /maximum of 24 hours/);
    a.field("#date-end", "2026-11-21");
    a.submit("#product-booking-form");
    assert.equal(a.w.location.hash, "#/booking/camera");
    a.route("booking/camera");
    const result = a.evaluate("updateBookingPrice()");
    assert.equal(result.days, 1);
    assert.equal(result.total, 27.5);
    assert.equal(result.fee, 2.5);
    a.field('[name="terms"]', true);
    a.submit("#checkout-form");
    assert.equal(a.w.location.hash, "#/booking-success");
  } finally {
    a.close();
  }
});

test("booking offers Stripe-hosted card setup without showing a fake saved card", () => {
  const a = createApp();
  try {
    a.route("booking/camera");
    assert.match(a.d.querySelector("#payment-card-status").textContent, /Save a test card with Stripe/);
    assert.equal(a.d.querySelector("#save-payment-card").dataset.listingId, "camera");
    assert.equal(a.d.querySelector('input[name="pay-method"]'), null);
    assert.doesNotMatch(a.d.querySelector("#app").textContent, /Visa •••• 4242/);
  } finally {
    a.close();
  }
});

test("listing wizard requires authentication to publish", () => {
  const a = createApp();
  try {
    a.route("new-listing");
    a.field("#listing-title", "Weekend camera kit");
    a.field("#listing-description", "A clean camera kit with two lenses and a protective carrying case.");
    a.submit("#listing-form");
    assert.equal(a.evaluate("appState.listingStep"), 1);
    a.submit("#listing-form");
    assert.equal(a.evaluate("appState.listingStep"), 2);
    a.field("#listing-price", "20");
    a.field("#listing-deposit", "100");
    a.field("#listing-location", "Zagreb");
    a.field("#listing-from", "01/01/2027");
    a.field("#listing-to", "02/01/2027");
    a.submit("#listing-form");
    assert.equal(a.evaluate("appState.listingStep"), 3);
    a.field('[name="listing-terms"]', true);
    a.submit("#listing-form");
    assert.equal(a.evaluate("appState.ownListings.length"), 0);
  } finally {
    a.close();
  }
});

test("My listings loads authenticated user's listings", async () => {
  const mine = {
    id: 1,
    title: "Calculator",
    price_per_day: 500,
    category: "Learning",
    is_available: true,
    status: "active",
    content_version: 1,
    owner: { id: "user-a" }
  };

  const urls = [];

  const a = createApp(null, async (url) => {
    urls.push(String(url));

    if (String(url).endsWith("/api/v2/listings/me")) {
      return {
        ok: true,
        json: async () => [mine]
      };
    }

    return new Promise(() => {});
  });

  try {
    a.evaluate(
      'setSignedInUser({id:"user-a",name:"Test User",email:"test@example.com"})'
    );

    a.route("listings");

    for (
      let i = 0;
      i < 10 && a.evaluate("appState.ownListingsStatus") !== "loaded";
      i++
    ) {
      await new Promise(resolve => setTimeout(resolve, 0));
    }

    assert.equal(a.evaluate("appState.ownListingsStatus"), "loaded");
    assert.equal(a.evaluate("appState.ownListings.length"), 1);

    assert.match(
      a.d.querySelector("#app").textContent,
      /Calculator/
    );

    assert.ok(
      urls.some(url => url.endsWith("/api/v2/listings/me"))
    );
  } finally {
    a.close();
  }
});

test("My listings refreshes on return and shows the rejection reason as plain text", async () => {
  const reason = "Replace <img src=x> & update the category.";
  let requests = 0;

  const a = createApp(null, async (url) => {
    if (!String(url).endsWith("/api/v2/listings/me")) {
      return new Promise(() => {});
    }

    requests++;

    const status = requests === 1 ? "pending_review" : "rejected";

    return {
      ok: true,
      json: async () => [
        {
          id: 1,
          title: "Camera",
          status,
          rejection_reason: reason
        },
        {
          id: 2,
          title: "Tripod",
          status: "active",
          rejection_reason: "Old reason"
        },
        {
          id: 3,
          title: "Lens",
          status: "rejected",
          rejection_reason: null
        }
      ]
    };
  });

  try {
    a.evaluate(
      'setSignedInUser({id:"user-a",name:"Test User",email:"test@example.com"})'
    );

    a.route("listings");

    await new Promise(resolve => setImmediate(resolve));

    assert.match(
      a.d.querySelector("#app").textContent,
      /Pending review/
    );

    assert.equal(
      a.d.querySelector(".listing-rejection-reason"),
      null
    );

    a.route("dashboard");
    a.route("listings");

    await new Promise(resolve => setImmediate(resolve));

    assert.equal(requests, 2);

    const notes = a.d.querySelectorAll(".listing-rejection-reason");

    assert.equal(notes.length, 1);

    assert.match(
      notes[0].closest("tr").textContent,
      /Camera/
    );

    assert.ok(notes[0].textContent.includes(reason));

    assert.equal(notes[0].querySelector("img"), null);

    assert.doesNotMatch(
      a.d.querySelector("#app").textContent,
      /Old reason/
    );
  } finally {
    a.close();
  }
});

test("messages treat typed HTML as text and persist it", () => {
  const a = createApp();
  try {
    a.route("messages");
    const value = '<img src=x onerror="alert(1)"> Hello!';
    a.field('[name="message"]', value);
    a.submit("#message-form");
    assert.equal(a.d.querySelectorAll('#chat-body img[src="x"]').length, 0);
    assert.ok(a.d.querySelector("#chat-body").textContent.includes(value));
    assert.equal(a.evaluate("appState.messages.at(-1).text"), value);
  } finally {
    a.close();
  }
});

test("return requires evidence and confirmations before opening a review", () => {
  const a = createApp();
  try {
    a.route("return");
    a.submit("#handover-form");
    assert.equal(a.evaluate("appState.returnDone"), false);
    a.click('[data-action="sample-photos"]');
    for (const name of ["equipment1", "equipment2", "equipment3", "condition"])
      a.field('[name="' + name + '"]', true);
    a.submit("#handover-form");
    assert.equal(a.evaluate("appState.returnDone"), true);
    assert.ok(a.d.querySelector('[role="dialog"]'));
    a.route("review");
    a.click('[data-action="rate"][data-rating="4"]');
    a.field('[name="text"]', "An easy rental and friendly pickup.");
    a.submit("#review-form");
    assert.equal(a.evaluate("appState.reviews.at(-1).rating"), 4);
  } finally {
    a.close();
  }
});

test("support requests and admin outcomes retain entered content", () => {
  const a = createApp();
  try {
    a.route("tickets/new");
    a.field('[name="ticket-title"]', "Pickup time needs updating");
    a.field('[name="description"]', "I would like to arrange a later pickup with the owner.");
    a.field('[name="ticket-terms"]', true);
    a.submit("#ticket-form");
    assert.equal(a.evaluate("appState.tickets.at(-1).title"), "Pickup time needs updating");
    a.route("tickets/current");
    assert.ok(a.d.querySelector("#app").textContent.includes("Pickup time needs updating"));
    a.route("admin/ticket/TI-0248");
    const option = a.d.querySelector("#decision option:nth-child(3)").value;
    a.field("#decision", option);
    a.field('[name="reason"]', "Both members have agreed to the revised pickup arrangement.");
    a.submit("#admin-decision-form");
    assert.equal(a.evaluate("appState.adminDecision"), option);
  } finally {
    a.close();
  }
});

test("screen directory, dialog Escape and skip link work without losing the route", () => {
  const a = createApp();
  try {
    a.route("dashboard");
    a.click(".skip-link");
    assert.equal(a.w.location.hash, "#/dashboard");
    assert.equal(a.d.activeElement.id, "main");
    a.click('[data-action="screens"]');
    assert.equal(a.d.querySelectorAll("[data-screen-link]").length, 35);
    a.d.dispatchEvent(new a.w.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    assert.equal(a.d.querySelector('[role="dialog"]'), null);
  } finally {
    a.close();
  }
});

// ---- Signed-in member from GET /api/v1/auth/me -------------------------------------------------
// The app starts an auth check on load that fails in jsdom (no fetch); wait for it to settle first.
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
async function createAppAs(user) {
  const a = createApp();
  await settle();
  a.evaluate(user ? `setSignedInUser(${JSON.stringify(user)})` : "setSignedOut()");
  return a;
}
const ana = { id: "u1", name: "Ana Horvat", email: "ana@example.com", role: "user" };

test("signed-in member sees their own name, initials and email instead of sample data", async () => {
  const a = await createAppAs(ana);
  try {
    a.route("dashboard");
    assert.equal(a.d.querySelector(".header .nav-right .avatar").textContent.trim(), "AH");
    assert.equal(a.d.querySelector(".user-meta .avatar").textContent.trim(), "AH");
    assert.equal(a.d.querySelector(".user-meta h4").textContent.trim(), "Ana Horvat");
    assert.equal(a.d.querySelector(".user-meta p").textContent.trim(), "Personal account");
    assert.match(a.d.querySelector("h1").textContent, /Hi, Ana\./);
    a.route("profile");
    assert.equal(a.d.querySelector(".profile-header h1").textContent.trim(), "Ana Horvat");
    a.route("verification");
    assert.match(a.d.body.textContent, /ana@example\.com/);
    for (const route of ["dashboard", "profile", "settings", "payments", "messages", "tickets/current"]) {
      a.route(route);
      const text = a.d.body.textContent;
      assert.ok(!/Ivan|ivan\.petrovic/.test(text), route + ": sample member still visible");
      assert.ok(!/\bIP\b/.test([...a.d.querySelectorAll(".avatar")].map((e) => e.textContent.trim()).join(" ")), route + ": IP avatar");
    }
    assert.deepEqual(a.errors, []);
  } finally {
    a.close();
  }
});

test("nobody signed in shows a Sign in button and no member name", async () => {
  const a = await createAppAs(null);
  try {
    a.route("explore");
    const link = a.d.querySelector('.header .nav-right a[href="#/login"]');
    assert.ok(link, "Sign in link in header");
    assert.equal(link.textContent.trim(), "Sign in");
    assert.equal(a.d.querySelector(".header .nav-right .avatar"), null);
    a.route("dashboard");
    assert.equal(a.d.querySelector(".user-meta h4").textContent.trim(), "Not signed in");
    assert.equal(a.d.querySelector('[data-action="logout"]'), null);
    assert.ok(a.d.querySelector('.sidebar a[href="#/login"]'), "Sign in link in sidebar");
    assert.ok(!/Ivan/.test(a.d.body.textContent));
  } finally {
    a.close();
  }
});

test("while the session is being checked the header shows neutral placeholders", async () => {
  const a = createApp();
  await settle();
  try {
    a.evaluate('appState.auth = { status: "loading", user: null }; renderCurrentRoute()');
    assert.equal(a.d.querySelector('.header .nav-right a[href="#/login"]'), null);
    assert.equal(a.d.querySelector(".header .nav-right .avatar").textContent.trim(), "");
    a.route("dashboard");
    assert.equal(a.d.querySelector(".user-meta h4").textContent.trim(), "");
    assert.ok(!/Not signed in/.test(a.d.body.textContent));
  } finally {
    a.close();
  }
});

test("administration is offered only to members with the admin role", async () => {
  const user = await createAppAs(ana);
  try {
    user.route("dashboard");
    assert.equal(user.d.querySelector('.sidebar a[href="#/admin"]'), null);
  } finally {
    user.close();
  }
  const admin = await createAppAs({ ...ana, name: "Pavao Admin", role: "admin" });
  try {
    admin.route("dashboard");
    assert.ok(admin.d.querySelector('.sidebar a[href="#/admin"]'));
    admin.route("admin");
    assert.equal(admin.d.querySelector(".user-meta h4").textContent.trim(), "Pavao Admin");
    assert.equal(admin.d.querySelector(".user-meta p").textContent.trim(), "Administrator");
  } finally {
    admin.close();
  }
});

test("logout clears the signed-in member and returns to sign in", async () => {
  const a = await createAppAs(ana);
  try {
    a.evaluate("authService.logout = async () => {}");
    a.route("dashboard");
    a.click('[data-action="logout"]');
    await settle();
    assert.equal(a.evaluate("appState.auth.status"), "anonymous");
    assert.equal(a.evaluate("appState.profile.first"), "");
    assert.equal(a.w.location.hash, "#/login");
  } finally {
    a.close();
  }
});

test("initials and unusual names are handled safely", async () => {
  const a = await createAppAs(null);
  try {
    const initials = (n) => a.evaluate(`getInitials(${JSON.stringify(n)})`);
    assert.equal(initials("Ana Horvat"), "AH");
    assert.equal(initials("Madonna"), "MA");
    assert.equal(initials("  šime   Đurić  "), "ŠĐ");
    assert.equal(initials("Ana Maria Horvat"), "AH");
    assert.equal(initials(""), "");
    a.evaluate('setSignedInUser({ id: "x", name: "", email: "no.name@example.com", role: "user" })');
    assert.equal(a.evaluate("appState.profile.first"), "no.name");
    a.evaluate('setSignedInUser({ id: "x", name: "<img src=x onerror=1> Horvat", email: "e@example.com", role: "user" })');
    a.route("dashboard");
    assert.equal(a.d.querySelector(".user-meta img"), null);
    assert.equal(a.d.querySelector(".header img.avatar"), null);
    assert.ok(a.d.querySelector(".user-meta h4").textContent.includes("<img"));
  } finally {
    a.close();
  }
});

test("the session check on load fills in the member, or shows Sign in", async () => {
  const wait = () => new Promise((resolve) => setTimeout(resolve, 20));
  const reply = (status, body) => async () => ({ ok: status < 400, status, json: async () => body });
  const requests = [];
  const ok = createApp(undefined, async (url, options) => {
    requests.push([url, options]);
    return reply(200, ana)();
  });
  try {
    await wait();
    assert.equal(ok.d.querySelector(".header .nav-right .avatar").textContent.trim(), "AH");
    assert.match(requests[0][0], /\/api\/v2\/me$/);
    assert.equal(requests[0][1].credentials, "include");
  } finally {
    ok.close();
  }
  for (const impl of [
    reply(401, { detail: "Not authenticated" }),
    async () => {
      throw new Error("network down");
    },
  ]) {
    const a = createApp(undefined, impl);
    try {
      await wait();
      assert.equal(a.d.querySelector('.header .nav-right a[href="#/login"]').textContent.trim(), "Sign in");
      assert.equal(a.evaluate("appState.auth.status"), "anonymous");
    } finally {
      a.close();
    }
  }
});


test("v2 profile data fills optional fields and does not show fake verification or profile statistics", async () => {
  const a = await createAppAs({
    id: "u2", name: "Mia Novak", email: "mia@example.com", role: "user",
    display_name: "Mia N", phone: "+385123456", city: "Split", bio: "Hello from Split",
  });
  try {
    a.route("profile");
    const text = a.d.querySelector("main").textContent;
    assert.match(text, /Mia Novak/);
    assert.match(text, /Split/);
    assert.match(text, /Hello from Split/);
    assert.match(text, /\+385123456/);
    assert.doesNotMatch(text, /Identity verified|Phone number verified|Member since 2025|Average rating/);
    a.route("settings");
    assert.match(a.d.querySelector("main").textContent, /Mia N/);
    assert.equal(a.d.querySelector("#settings-form"), null);
  } finally { a.close(); }
});

test("listing availability fields use day/month/year text input", () => {
  const a = createApp();
  try {
    a.evaluate("appState.listingStep = 2");
    a.route("new-listing");
    const from = a.d.querySelector("#listing-from");
    assert.equal(from.type, "text");
    assert.match(from.value, /^\d{2}\/\d{2}\/\d{4}$/);
    a.field("#listing-from", "25112026");
    from.dispatchEvent(new a.w.Event("focusout", { bubbles: true }));
    assert.equal(from.value, "25/11/2026");
    a.evaluate("captureListingDraft()");
    assert.equal(a.evaluate("appState.listing.from"), "2026-11-25");
  } finally { a.close(); }
});
// SCRUM-51
test("Only a confirmed archive updates My listings and clears the public catalogue", async () => {
  const calls = [];
  let archived = false;

  const a = createApp(null, async (url, options) => {
    if (String(url).endsWith("/api/v2/listings/me")) {
      return {
        ok: true,
        json: async () => [
          {
            id: 7,
            title: "Camera <img src=x>",
            status: archived ? "archived" : "active"
          },
          {
            id: 8,
            title: "Lens",
            status: "pending_review"
          },
          {
            id: 9,
            title: "Tripod",
            status: "rejected"
          }
        ]
      };
    }

    if (String(url).endsWith("/api/v1/auth/csrf")) {
      return {
        ok: true,
        json: async () => ({
          csrf_token: "test"
        })
      };
    }

    if (String(url).endsWith("/api/v2/listings/7/archive")) {
      calls.push(options);

      archived = calls.length > 1;

      return {
        ok: archived,
        status: archived ? 204 : 403
      };
    }

    return new Promise(() => {});
  });

  const button = '[data-action="archive-listing"][data-id="7"]';
  const confirm = '[data-action="confirm-archive"]';

  const settle = () => new Promise(
    resolve => setImmediate(resolve)
  );

  try {
    a.evaluate(
      'setSignedInUser({id:"owner",name:"Owner",email:"owner@example.com"})'
    );

    a.evaluate(
      'appState.publicListings = [{id:7}]; appState.categoryCounts = {All:1}'
    );

    a.route("listings");

    await settle();

    assert.equal(
      a.d.querySelectorAll('[data-action="archive-listing"]').length,
      3
    );

    a.click(button);

    assert.equal(
      a.d.querySelector("#modal-root img"),
      null
    );

    a.click('#modal-root .btn[data-action="close"]');

    assert.equal(calls.length, 0);

    a.click(button);
    a.click(confirm);

    await settle();

    assert.match(
      a.d.querySelector("#toast").textContent,
      /permission/
    );

    assert.equal(
      a.evaluate("appState.publicListings.length"),
      1
    );

    a.click(button);
    a.click(confirm);
    a.click(confirm);

    await settle();

    assert.equal(calls.length, 2);
    assert.equal(calls[1].method, "PATCH");
    assert.equal(calls[1].credentials, "include");

    assert.equal(
      calls[1].headers["X-CSRF-Token"],
      "test"
    );

    assert.equal(
      a.evaluate("appState.publicListings.length"),
      0
    );

    assert.equal(
      a.evaluate("appState.categoryCounts"),
      null
    );

    assert.match(
      a.d.querySelector("tbody tr").textContent,
      /Archived/
    );

    assert.equal(
      a.d.querySelector(button),
      null
    );

    assert.equal(
      a.d.querySelector('[data-action="edit-listing"][data-id="7"]'),
      null
    );

    assert.equal(
      a.d.querySelectorAll('[data-action="archive-listing"]').length,
      2
    );

    assert.deepEqual(a.errors, []);

  } finally {
    a.close();
  }
});
