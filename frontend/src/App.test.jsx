// @vitest-environment jsdom
import { test, expect, vi, afterEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  cleanup,
  waitFor,
} from "@testing-library/react";
import App from "./App";
import { key, client } from "./api";
import { Checkout } from "./Commerce";
const token =
  "test." +
  btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 1000 })) +
  ".test";
const profile = {
  name: "Test",
  email: "test@example.org",
  diet: "veg",
  city: "Delhi",
  allergens: [],
};
const cart = {
  items: [
    {
      item_id: "1",
      name: "Rice",
      unit_price: 1100,
      line_total: 2200,
      quantity: 2,
    },
  ],
  subtotal: 2200,
  delivery_fee: 0,
  taxes: 110,
  total: 2310,
};
const preview = {
  cart,
  final_payable: 2310,
  eta_minutes: 25,
  confirmation_expires_at: new Date(Date.now() + 60000).toISOString(),
  requires_additional_confirmation: true,
};
const stream = (...events) =>
  new Response(
    events
      .map(
        ([name, data]) =>
          "event: " + name + "\ndata: " + JSON.stringify(data) + "\n\n",
      )
      .join(""),
  );
const click = (text) => fireEvent.click(screen.getByText(text));
function start(path, auth = false) {
  history.replaceState(null, "", path);
  if (auth) localStorage.setItem(key, token);
  return render(<App />);
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
  sessionStorage.clear();
});
test("landing and signup validation", async () => {
  start("/");
  click("Sign Up");
  expect(screen.getByLabelText("Email").checkValidity()).toBe(false);
  fireEvent.change(screen.getByLabelText("Confirm password"), {
    target: { value: "mismatch" },
  });
  fireEvent.submit(screen.getByLabelText("Email").form);
  expect(await screen.findByRole("alert")).toHaveProperty(
    "textContent",
    "Passwords do not match.",
  );
});
test("protected route, login, refresh and logout", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url) =>
      Response.json(url.endsWith("/login") ? { access_token: token } : profile),
    ),
  );
  const view = start("/orders");
  const email = await screen.findByLabelText("Email");
  fireEvent.change(email, { target: { value: "invalid" } });
  expect(email.checkValidity()).toBe(false);
  fireEvent.change(email, { target: { value: profile.email } });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: "password" },
  });
  click("Sign In");
  await screen.findByText("Genie · Twiggy AI", {}, { timeout: 5000 });
  view.unmount();
  start("/chat");
  await screen.findByText("Genie · Twiggy AI");
  sessionStorage.setItem("twiggy-history-test", "private");
  fireEvent.click(screen.getByLabelText("Logout"));
  await screen.findByText("Welcome back");
  expect(localStorage.getItem(key)).toBeNull();
  expect(sessionStorage.getItem("twiggy-history-test")).toBeNull();
});
test("cancel, retry and delete the active conversation from both histories", async () => {
  const saved = {
    id: "saved",
    updated: new Date().toISOString(),
    messages: [{ mine: true, text: "Dinner" }, { text: "Soup" }],
  };
  const storage = "twiggy-history-" + profile.email;
  sessionStorage.setItem(storage, JSON.stringify([saved]));
  const remove = vi.fn()
    .mockResolvedValueOnce(Response.json({ detail: "Try again" }, { status: 503 }))
    .mockResolvedValueOnce(Response.json({ deleted: true }));
  vi.stubGlobal("fetch", async (url, options) => {
    if (url.endsWith("/profile")) return Response.json(profile);
    if (url.endsWith("/conversations")) return Response.json([saved]);
    return remove(url, options);
  });
  start("/chat", true);
  const cross = await screen.findByLabelText("Delete conversation: Dinner");
  const dialog = document.querySelector("dialog");
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; };
  fireEvent.click(cross);
  click("Cancel");
  expect(remove).not.toHaveBeenCalled();
  fireEvent.click(cross);
  click("Delete");
  await screen.findByText("Try again");
  expect(sessionStorage.getItem(storage)).toContain("saved");
  click("Delete");
  await screen.findByText("craving");
  expect(remove).toHaveBeenCalledWith("/api/agent/conversations/saved",
    expect.objectContaining({ method: "DELETE", headers: { Authorization: "Bearer " + token } }),
  );
  expect(screen.queryByLabelText("Delete conversation: Dinner")).toBeNull();
  expect(JSON.parse(sessionStorage.getItem(storage))).toEqual([]);
});
test("resume a server conversation and render only returned menu matches", async () => {
  const saved = {
    id: "saved",
    updated: new Date().toISOString(),
    messages: [
      { mine: true, text: "Dinner ideas" },
      { mine: false, text: "Which cuisine?" },
    ],
  };
  let sent;
  vi.stubGlobal("fetch", async (url, options) => {
    if (url.endsWith("/profile")) return Response.json(profile);
    if (url.endsWith("/conversations")) return Response.json([saved]);
    sent = JSON.parse(options.body);
    return stream(
      ["session", { session_id: "saved" }],
      [
        "tool",
        {
          id: "abc",
          tool: "search_restaurants",
          status: "ok",
          effective_budget: 500,
          dishes: [
            {
              id: "D1",
              name: "Soup",
              restaurant: "Kitchen",
              price: 125,
              veg_type: "veg",
              eta_minutes: 18,
              spice_level: 2,
              allergens: [],
            },
          ],
        },
      ],
      ["result", { session_id: "saved", reply: "Here is a match." }],
    );
  });
  start("/chat", true);
  fireEvent.click(await screen.findByText("Dinner ideas"));
  fireEvent.change(screen.getByLabelText("Message"), {
    target: { value: "Find soup" },
  });
  fireEvent.click(screen.getByLabelText("Send"));
  await screen.findByText("Soup");
  expect(sent.session_id).toBe("saved");
  expect(screen.getByText("₹125")).toBeTruthy();
});
test("stream and restore recommendation cards with catalogue explanations", async () => {
  const recommendations = [{
    id: "D1", name: "Pepper Soup", restaurant: "Kitchen", price: 200,
    rating: 4.5, eta_minutes: 18,
    why: {
      budget: { total: 259, delivery: 49, tax: 10, limit: 260, matches: true },
      diet: { type: "veg", filters: ["veg"], matches: true },
      allergens: { listed: null, excluded: [], matches: null },
      spice: { level: 4, minimum: 4, matches: true },
      delivery: { limit: 30, matches: true },
    },
  }];
  const reply = "Here is my pick.";
  vi.stubGlobal("fetch", async (url) => {
    if (url.endsWith("/profile")) return Response.json(profile);
    if (url.endsWith("/conversations")) return Response.json([{
      id: "saved",
      updated: new Date().toISOString(),
      messages: [
        { mine: true, text: "Earlier meal" },
        { mine: false, text: reply, recommendations },
      ],
    }]);
    return stream(
      ["response_delta", { text: reply + " [[dish:D1]]" }],
      ["result", { session_id: "new", reply, recommendations }],
    );
  });
  start("/chat", true);
  fireEvent.change(await screen.findByLabelText("Message"), {
    target: { value: "Recommend a meal" },
  });
  fireEvent.click(screen.getByLabelText("Send"));
  await screen.findByText("Pepper Soup");
  expect(screen.getByText("₹200")).toBeTruthy();
  expect(screen.getByText("Kitchen · ★ 4.5/5 · Est. 18 min")).toBeTruthy();
  const summary = screen.getByText("Why this recommendation?");
  expect(summary.parentElement.open).toBe(false);
  fireEvent.click(summary);
  expect(summary.parentElement.open).toBe(true);
  expect(screen.getByText(/₹259 for one dish/)).toBeTruthy();
  expect(screen.getByText(/Catalogue allergen information unavailable/)).toBeTruthy();
  expect(screen.queryByText(/\[\[dish:/)).toBeNull();
  fireEvent.click(await screen.findByText("Earlier meal"));
  expect(await screen.findByText("Pepper Soup")).toBeTruthy();
});

test("cart preview, separate approvals, tracking and local chat switching", async () => {
  const turns = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url, opts) => {
      if (url.endsWith("/profile")) return Response.json(profile);
      if (url.endsWith("/cart")) return Response.json(cart);
      if (url.endsWith("/stream"))
        return stream(["order", { order_id: "A", status: "DELIVERED" }]);
      if (!url.endsWith("/chat")) throw Error("Unexpected request");
      turns.push(JSON.parse(opts.body));
      return stream(
        ["session", { session_id: "one" }],
        ["response_delta", { text: "Working" }],
        [
          "result",
          [
            { reply: "Check your meal", preview, requires_confirmation: true },
            {
              reply: "Approve again",
              requires_confirmation: true,
              requires_high_value_approval: true,
            },
            {
              reply: "Order recorded",
              order: { order_id: "A", status: "PLACED" },
            },
          ][turns.length - 1],
        ],
      );
    }),
  );
  start("/chat", true);
  fireEvent.click(await screen.findByLabelText("Toggle cart"));
  fireEvent.click(await screen.findByText("Preview order"));
  fireEvent.click(await screen.findByText("Confirm order"));
  const second = await screen.findByText("Confirm high-value order");
  expect(turns).toHaveLength(2);
  fireEvent.click(second);
  await screen.findByText("DELIVERED");
  expect(turns[2]).toEqual({
    session_id: "one",
    message: "Confirm high-value order",
    stream: true,
  });
  fireEvent.click(screen.getByLabelText("Start new chat"));
  expect(screen.queryByText("Check your meal")).toBeNull();
  click("Preview my order");
  await screen.findByText("Check your meal");
});
test("401 clears the session", async () => {
  vi.stubGlobal("fetch", async () => new Response(null, { status: 401 }));
  start("/chat", true);
  await waitFor(() => expect(localStorage.getItem(key)).toBeNull());
});
test("incomplete streams fail without replay", async () => {
  const fetch = vi.fn(async () => stream(["session", { session_id: "abc" }]));
  vi.stubGlobal("fetch", fetch);
  await expect(
    client(token)("agent/chat", "POST", {}, undefined, () => {}),
  ).rejects.toThrow("interrupted");
  expect(fetch).toHaveBeenCalledTimes(1);
});
test("retry reset removes provisional assistant text", async () => {
  vi.stubGlobal("fetch", async (url) => {
    if (url.endsWith("/profile")) return Response.json(profile);
    if (url.endsWith("/conversations")) return Response.json([]);
    return stream(
      ["session", { session_id: "retry" }],
      ["response_delta", { text: "Provisional answer" }],
      ["response_reset", {}],
      ["response_delta", { text: "Final answer" }],
      ["result", { session_id: "retry", reply: "Final answer" }],
    );
  });
  start("/chat", true);
  fireEvent.change(await screen.findByLabelText("Message"), {
    target: { value: "Hello" },
  });
  fireEvent.click(screen.getByLabelText("Send"));
  await waitFor(() =>
    expect(screen.getAllByText("Final answer").length).toBeGreaterThan(0),
  );
  expect(screen.queryByText("Provisional answer")).toBeNull();
});
test("phone drawers and cart changes invalidate a preview", async () => {
  vi.stubGlobal("innerWidth", 390);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url, options) => {
      if (url.endsWith("/profile")) return Response.json(profile);
      if (url.endsWith("/chat"))
        return stream([
          "result",
          {
            session_id: "mobile",
            reply: "Review",
            preview,
            requires_confirmation: true,
          },
        ]);
      if (options.method === "DELETE") return Response.json({ items: [] });
      return Response.json(cart);
    }),
  );
  start("/chat", true);
  await screen.findByText("Genie · Twiggy AI");
  expect(screen.queryByText("New conversation")).toBeNull();
  fireEvent.click(screen.getByLabelText("Toggle conversations"));
  click("New conversation");
  fireEvent.click(screen.getByLabelText("Toggle cart"));
  fireEvent.click(await screen.findByText("Preview order"));
  await screen.findByText("Confirm order");
  fireEvent.click(screen.getByLabelText("Toggle cart"));
  fireEvent.click(screen.getByLabelText("Remove Rice"));
  await screen.findByText("Your cart is empty.");
  expect(screen.queryByText("Confirm order")).toBeNull();
});
test("profile changes use numeric fields and normalized allergens", async () => {
  const fetch = vi.fn(async (url, opts) =>
    Response.json({ ...profile, ...JSON.parse(opts.body || "{}") }),
  );
  vi.stubGlobal("fetch", fetch);
  start("/profile", true);
  fireEvent.change(await screen.findByLabelText("Budget (₹)"), {
    target: { value: "500" },
  });
  fireEvent.change(screen.getByLabelText("Allergens"), {
    target: { value: "Milk, Peanut" },
  });
  click("Save preferences");
  await screen.findByText("Preferences saved.");
  const opts = fetch.mock.calls.at(-1)[1];
  expect(opts.method).toBe("PATCH");
  expect(JSON.parse(opts.body)).toMatchObject({
    budget: 500,
    allergens: ["milk", "peanut"],
  });
});
test("order history hides cancellation after dispatch", async () => {
  vi.stubGlobal("fetch", async (url) =>
    Response.json(
      url.endsWith("/profile")
        ? profile
        : [
            {
              ...cart,
              order_id: "ABC",
              created_at: new Date().toISOString(),
              cancellable: false,
              status: "OUT_FOR_DELIVERY",
            },
          ],
    ),
  );
  start("/orders", true);
  await screen.findByText("Track order");
  expect(screen.queryByText("Cancel order")).toBeNull();
});
test("a fresh checkout preview replaces an expired preview", async () => {
  const expired = {
    ...preview,
    confirmation_expires_at: new Date(Date.now() - 1000).toISOString(),
  };
  const fresh = {
    ...preview,
    confirmation_expires_at: new Date(Date.now() + 60000).toISOString(),
  };
  const view = render(
    <Checkout quote={expired} second={false} send={vi.fn()} busy={false} />,
  );
  expect(screen.getByText(/Preview expired/)).toBeTruthy();
  view.rerender(
    <Checkout quote={fresh} second={false} send={vi.fn()} busy={false} />,
  );
  expect(await screen.findByText("Confirm order")).toBeTruthy();
});
