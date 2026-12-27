import { useState, useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import Markdown from "react-markdown";
import gfm from "remark-gfm";
import {
  ChefHat,
  Home,
  Plus,
  Search,
  PanelLeft,
  MessagesSquare,
  ShoppingBag,
  Receipt,
  User,
  LogOut,
  X,
  Send,
  ArrowDown,
  Copy,
  Leaf,
  Flame,
  Clock,
  ShieldCheck,
  Salad,
  MapPin,
  Menu,
  Check,
} from "lucide-react";
import { Cart, Tracking, Checkout } from "./Commerce";
import { useQuery, useQueryClient } from "@tanstack/react-query";
const prompts = [
  [Flame, "Find spicy vegetarian food under ₹300"],
  [Salad, "Order two chicken biryanis"],
  [Clock, "Find a quick meal within 30 minutes"],
  [ShieldCheck, "Show me peanut-free food options"],
  [Leaf, "Recommend a healthy dinner"],
  [MapPin, "Track my latest order"],
];
const blank = () => ({ messages: [], id: null });
const dietLabels = {
  veg: "Vegetarian",
  jain: "Jain",
  eggetarian: "Eggetarian",
  egg: "Contains egg",
  nonveg: "Non-vegetarian",
};

function AddDish({ dish, send, busy }) {
  if (!send) return null;
  return (
    <button
      disabled={busy}
      onClick={() => send(`Add one ${dish.name} (${dish.id}) from ${dish.restaurant} to my cart only.`)}
    >
      <Plus size={16} />
      Add to cart
    </button>
  );
}

function RecommendationCards({ dishes, send, busy }) {
  return (
    <section className="matches" aria-label="Recommended dishes">
      {dishes.map((dish) => {
        const { budget, diet, allergens, spice, delivery } = dish.why;
        return (
          <article className="dish recommendation" key={dish.id}>
            <div className="spread">
              <strong>{dish.name}</strong>
              <b>{dish.price == null ? "Price unavailable" : `₹${dish.price}`}</b>
            </div>
            <p>
              {dish.restaurant} · {dish.rating == null ? "Rating unavailable" : `★ ${dish.rating}/5`}
              {" · "}
              {dish.eta_minutes == null ? "Delivery estimate unavailable" : `Est. ${dish.eta_minutes} min`}
            </p>
            <details>
              <summary>Why this recommendation?</summary>
              <p>
                <b>Budget</b>{" · "}
                {budget.total == null ? "Total unavailable." :
                  `₹${budget.total} for one dish (₹${budget.tax} tax + ₹${budget.delivery} delivery).`}
                {budget.matches != null &&
                  ` ${budget.matches ? "Within" : "Above"} the ₹${budget.limit} budget for one dish.`}
              </p>
              <p>
                <b>Diet</b>{" · "}
                {dietLabels[diet.type] || "Diet information unavailable"}
                {diet.jain_friendly && " · Listed as Jain-friendly"}
                {diet.matches != null &&
                  ` · ${diet.matches ? "Matches" : "Does not match"} the ${diet.filters.map((filter) => dietLabels[filter]).join(" and ")} filter.`}
              </p>
              <p>
                <b>Allergens</b>{" · "}
                {allergens.listed == null ? "Catalogue allergen information unavailable." :
                  allergens.listed.length ? `Listed allergens include ${allergens.listed.join(", ")}.` :
                    "The catalogue lists no allergens."}
                {allergens.matches === true &&
                  ` No catalogue match for excluded allergens (${allergens.excluded.join(", ")}). Cross-contact is unknown.`}
                {allergens.matches === false && " Conflicts with an allergen exclusion."}
              </p>
              <p>
                <b>Spice</b>{" · "}
                {spice.level == null ? "Spice level unavailable." : `Catalogue level ${spice.level}/5.`}
                {spice.matches != null &&
                  ` ${spice.matches ? "Matches" : "Does not match"} the ${spice.exact == null ? `minimum ${spice.minimum}` : `level ${spice.exact}`} spice filter.`}
              </p>
              <p>
                <b>Delivery</b>{" · "}
                {dish.eta_minutes == null ? "Estimate unavailable." : `Estimated ${dish.eta_minutes} min.`}
                {delivery.matches != null &&
                  ` ${delivery.matches ? "Within" : "Above"} the ${delivery.limit} min limit.`}
                {delivery.uses_fallback && " Uses a default travel time."}
              </p>
            </details>
            <AddDish dish={dish} send={send} busy={busy} />
          </article>
        );
      })}
    </section>
  );
}

function SearchSummary({ trace, send, busy }) {
  const result = trace?.findLast(
    (t) => t.tool === "search_restaurants" && t.status === "ok",
  );
  if (!result) return null;
  return (
    <section className="matches">
      {result.effective_budget != null && (
        <small>Search limit ₹{result.effective_budget} including fees</small>
      )}
      {result.code === "NO_OPEN_RESTAURANTS_FOR_FILTERS" && (
        <b>No matching restaurants are open right now.</b>
      )}
      {result.dishes?.length > 0 && (
        <>
          <b>Menu matches at search time</b>
          {result.dishes.map((d) => (
            <div className="dish" key={d.id}>
              <div className="spread">
                <strong>{d.name}</strong>
                <b>₹{d.price}</b>
              </div>
              <p>
                {d.restaurant} · {d.veg_type} · Spice {d.spice_level}/5 · Est.{" "}
                {d.eta_minutes} min
              </p>
              <p>
                Listed allergens · {d.allergens?.join(", ") || "None listed"}
              </p>
              <AddDish dish={d} send={send} busy={busy} />
            </div>
          ))}
        </>
      )}
    </section>
  );
}
function Bubble({ message: m, send, busy }) {
  const [copied, set] = useState("");
  return (
    <div className={"bubble " + (m.mine ? "mine" : "")}>
      {!m.mine && <ChefHat />}
      <div className="content">
        {m.mine ? (
          m.text
        ) : (
          <Markdown
            skipHtml
            remarkPlugins={[gfm]}
            components={{
              img: () => null,
              a: ({ children }) => <span>{children}</span>,
            }}
          >
            {m.text}
          </Markdown>
        )}
        {m.recommendations?.length > 0 ? (
          <RecommendationCards dishes={m.recommendations} send={send} busy={busy} />
        ) : (
          <SearchSummary trace={m.trace} send={send} busy={busy} />
        )}
        <div className="row">
          {m.time && (
            <small>
              {new Date(m.time).toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit",
              })}
            </small>
          )}
          <button
            aria-label="Copy message"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(m.text);
                set("ok");
              } catch {
                set("Copy unavailable");
              }
            }}
          >
            {copied === "ok" ? (
              <Check size={14} />
            ) : (
              copied || <Copy size={14} />
            )}
          </button>
        </div>
        {m.trace?.length > 0 && (
          <details>
            <summary>Activity</summary>
            {m.trace.map((t) => (
              <p key={t.id}>
                {t.tool.replaceAll("_", " ")} · {t.status} {t.code}{" "}
                {t.duration_ms != null && t.duration_ms + " ms"}
              </p>
            ))}
          </details>
        )}
      </div>
    </div>
  );
}
export default function Chat({ api, user, logout, notice }) {
  const storage = "twiggy-history-" + user.email;
  const cache = useQueryClient();
  const dialog = useRef();
  const [target, selectTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [history, save] = useState(() => {
    try {
      return JSON.parse(sessionStorage.getItem(storage)) || [];
    } catch {
      return [];
    }
  });
  const [thread, set] = useState(history[0] || blank()),
    [filter, search] = useState("");
  const [panel, show] = useState(() =>
      window.innerWidth >= 1150 ? "Preferences" : "",
    ),
    [recent, list] = useState(window.innerWidth >= 960),
    [rail, expand] = useState(false);
  const [cart, fill] = useState(),
    [order, track] = useState(),
    [preview, quote] = useState(),
    [second, approve] = useState(false);
  const [busy, lock] = useState(false),
    [progress, status] = useState(""),
    [draft, write] = useState(""),
    [input, type] = useState(""),
    [error, fail] = useState(""),
    [down, jump] = useState(false),
    [warning, warn] = useState("");
  const scroll = useRef(),
    request = useRef(),
    field = useRef();
  const latest = useQuery({
    queryKey: ["orders"],
    enabled: panel === "Tracking" && !order,
    queryFn: ({ signal }) => api("orders", "GET", undefined, signal),
  });
  const current = order || latest.data?.[0];
  const remote = useQuery({
    queryKey: ["conversations"],
    enabled: recent,
    queryFn: ({ signal }) =>
      api("agent/conversations", "GET", undefined, signal),
  });
  const threads = new Map(history.map((t) => [t.id, t]));
  if (Array.isArray(remote.data))
    for (const item of remote.data) {
      const local = threads.get(item.id);
      if (
        !local ||
        (local.messages.at(-1).text !== item.messages.at(-1).text &&
          Date.parse(item.updated) > local.messages.at(-1).time)
      )
        threads.set(item.id, item);
    }
  const updated = (t) => t.messages.at(-1).time ?? Date.parse(t.updated);
  useEffect(() => {
    if (busy || (panel !== "Cart" && !preview)) return;
    const controller = new AbortController();
    async function refresh() {
      if (document.hidden) return;
      try {
        const snapshot = await api("cart", "GET", undefined, controller.signal);
        if (controller.signal.aborted) return;
        fill(snapshot);
        if (
          preview &&
          (snapshot.cart_version !== preview.cart.cart_version ||
            snapshot.total !== preview.final_payable ||
            snapshot.address !== preview.cart.address)
        ) {
          quote(null);
          fail("Your cart changed. Request a fresh preview.");
        }
      } catch (e) {
        if (!controller.signal.aborted) fail(e.message);
      }
    }
    const timer = setInterval(refresh, 15000);
    window.addEventListener("focus", refresh);
    return () => {
      controller.abort();
      clearInterval(timer);
      window.removeEventListener("focus", refresh);
    };
  }, [api, panel, preview, busy]);
  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (!down) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [thread, draft, progress, preview, error, down]);
  function close() {
    if (window.innerWidth < 1150) show("");
    if (window.innerWidth < 960) list(false);
    expand(false);
  }
  useEffect(() => {
    function escape(e) {
      if (e.key === "Escape" && !dialog.current.open) {
        close();
        show("");
        list(false);
      }
    }
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, []);
  function switchTo(t) {
    set(t);
    quote(null);
    type("");
    fail("");
    close();
    jump(false);
    field.current.focus();
  }
  function saveHistory(all) {
    save(all);
    try {
      sessionStorage.setItem(storage, JSON.stringify(all));
    } catch {
      warn("History storage full. New chats may disappear on refresh.");
    }
  }
  async function deleteConversation() {
    if (!target || deleting || busy) return;
    setDeleting(true);
    setDeleteError("");
    try {
      await api("agent/conversations/" + encodeURIComponent(target.id), "DELETE");
      await cache.cancelQueries({ queryKey: ["conversations"] });
      const remaining = (items) => items?.filter((t) => t.id !== target.id);
      cache.setQueryData(["conversations"], remaining);
      saveHistory(remaining(history));
      dialog.current.close();
      if (thread.id === target.id) switchTo(blank());
    } catch (e) {
      setDeleteError(e.message);
    } finally {
      setDeleting(false);
    }
  }
  async function update(id, n) {
    if (busy) return;
    lock(true);
    fail("");
    quote(null);
    const ctrl = (request.current = new AbortController());
    try {
      fill(
        await api(
          id ? "cart/items/" + encodeURIComponent(id) : "cart",
          id ? (n ? "PATCH" : "DELETE") : "GET",
          n ? { quantity: n } : undefined,
          ctrl.signal,
        ),
      );
    } catch (e) {
      fill(null);
      fail(e.message);
    } finally {
      lock(false);
    }
  }
  function open(tab) {
    close();
    show(tab);
    if (tab === "Cart" && !busy && !preview) update();
    if (tab === "Tracking" && !busy) {
      track(null);
      latest.refetch();
    }
  }
  async function send(text) {
    text = text.trim();
    if (!text || busy) return;
    if (
      /^(yes|confirm the order|confirm order|confirm high-value order|place this order|proceed with this order)[.!]*$/i.test(
        text,
      ) &&
      (!preview || Date.parse(preview.confirmation_expires_at) <= Date.now())
    ) {
      fail("Request a fresh preview from your cart before confirming.");
      return;
    }
    close();
    jump(false);
    type("");
    lock(true);
    fail("");
    status("Sending…");
    let next = {
      ...thread,
      messages: [...thread.messages, { mine: true, text, time: Date.now() }],
    };
    set(next);
    let pending = preview,
      recorded,
      trace = [];
    quote(null);
    const ctrl = (request.current = new AbortController());
    try {
      await api(
        "agent/chat",
        "POST",
        { message: text, session_id: thread.id, stream: true },
        ctrl.signal,
        (event, data) => {
          switch (event) {
            case "session":
              next = { ...next, id: data.session_id };
              break;
            case "status":
              status(data.message);
              break;
            case "tool_started":
              status(data.tool.replaceAll("_", " ") + "…");
              break;
            case "tool": {
              const { tool, id, status: state, code, duration_ms } = data;
              trace.push({
                tool,
                id,
                status: state,
                code,
                duration_ms,
                dishes: data.dishes,
                effective_budget: data.effective_budget,
              });
              status(tool.replaceAll("_", " ") + " · " + state);
              break;
            }
            case "response_delta":
              write((s) => s + data.text);
              break;
            case "response_reset":
              write("");
              break;
            case "cart":
              fill(data);
              if (!pending) show("Cart");
              break;
            case "preview":
              pending = data;
              if (data) fill(data.cart);
              break;
            case "order":
              recorded = data;
              track(data);
              show("Tracking");
              break;
            case "result":
              next = {
                ...next,
                id: data.session_id || next.id,
                messages: [
                  ...next.messages,
                  { text: data.reply, time: Date.now(), trace, recommendations: data.recommendations },
                ],
              };
              if (data.order) {
                track(data.order);
                show("Tracking");
              }
              if (data.cart) fill(data.cart);
              if (data.requires_confirmation) {
                quote(data.preview || pending);
                approve(data.requires_high_value_approval);
                close();
              }
              break;
          }
        },
      );
    } catch (e) {
      if (ctrl.signal.aborted) return;
      fail(
        e.message +
          " " +
          (recorded
            ? "Order " + recorded.order_id + " recorded."
            : "Check your cart and orders before repeating a request."),
      );
      if (pending && pending !== preview) {
        quote(pending);
        approve(false);
      }
    } finally {
      if (!ctrl.signal.aborted) {
        set(next);
        if (next.id) {
          const all = [next, ...history.filter((t) => t.id !== next.id)].slice(
            0,
            40,
          );
          saveHistory(all);
        }
        write("");
        lock(false);
        status("");
      }
    }
  }
  const actions = [
    [Plus, "New chat", () => switchTo(blank())],
    [
      MessagesSquare,
      "Conversations",
      () => {
        const visible = recent;
        close();
        list(!visible);
      },
    ],
    [ShoppingBag, "Cart", () => open("Cart")],
    [Receipt, "My orders", "/orders"],
    [User, "Profile", "/profile"],
    [Home, "Home", "/"],
    [LogOut, "Logout", logout],
  ];
  return (
    <main className="desk">
      <dialog
        ref={dialog}
        className="delete-dialog"
        aria-labelledby="delete-title"
        onCancel={(e) => deleting && e.preventDefault()}
        onClose={() => selectTarget(null)}
      >
        <h3 id="delete-title">Delete conversation?</h3>
        <p className="truncate">{target?.messages[0].text}</p>
        <p>This will permanently delete all messages in this conversation.</p>
        {deleteError && <p role="alert">{deleteError}</p>}
        <div className="row">
          <button disabled={deleting} onClick={() => dialog.current.close()}>
            Cancel
          </button>
          <button disabled={deleting} onClick={deleteConversation}>
            {deleting ? "Deleting…" : "Delete"}
          </button>
        </div>
      </dialog>
      {(rail || recent || panel) && (
        <button
          aria-label="Dismiss drawer"
          className={"shade " + (rail || panel ? "wide" : "")}
          onClick={close}
        />
      )}
      <nav className={"rail " + (rail ? "expanded" : "")}>
        <button aria-label="Toggle navigation" onClick={() => expand(!rail)}>
          <ChefHat />
          {rail && "Twiggy"}
        </button>
        {actions.map(([Icon, title, action]) =>
          typeof action === "string" ? (
            <Link key={title} to={action} title={title} aria-label={title}>
              <Icon />
              {rail && title}
            </Link>
          ) : (
            <button
              key={title}
              title={title}
              disabled={busy && title === "New chat"}
              aria-label={title}
              className={
                panel === title || (title === "Conversations" && recent)
                  ? "active"
                  : ""
              }
              onClick={action}
            >
              <Icon />
              {rail && title}
            </button>
          ),
        )}
      </nav>
      {recent && (
        <aside className="recent">
          <div className="spread">
            <h3>Conversations</h3>
            <button aria-label="Hide conversations" onClick={() => list(false)}>
              <X />
            </button>
          </div>
          <button
            className="primary"
            disabled={busy}
            onClick={() => switchTo(blank())}
          >
            <Plus />
            New conversation
          </button>
          <label className="search">
            <Search size={17} />
            <input
              aria-label="Search conversations"
              placeholder="Search chats"
              value={filter}
              onChange={(e) => search(e.target.value)}
            />
          </label>
          <small>
            {remote.error
              ? "Local history · Sync unavailable"
              : "Recent conversations"}
          </small>
          {Array.from(threads.values())
            .sort((a, b) => updated(b) - updated(a))
            .filter((t) =>
              t.messages.some((m) =>
                m.text.toLowerCase().includes(filter.toLowerCase()),
              ),
            )
            .map((t) => (
              <div key={t.id} className="conversation">
                <button
                  disabled={busy}
                  className={thread.id === t.id ? "active" : ""}
                  onClick={() => switchTo(t)}
                >
                  <b>{t.messages[0].text}</b>
                  <span>{t.messages.at(-1).text}</span>
                  <small>{new Date(updated(t)).toLocaleString()}</small>
                </button>
                <button
                  disabled={busy}
                  aria-label={"Delete conversation: " + t.messages[0].text}
                  onClick={() => {
                    selectTarget(t);
                    setDeleteError("");
                    dialog.current.showModal();
                  }}
                >
                  <X size={16} />
                </button>
              </div>
            ))}
        </aside>
      )}
      <section className="workspace">
        <header className="spread">
          <div className="row">
            <button
              className="mobile"
              aria-label="Menu"
              onClick={() => expand(true)}
            >
              <Menu />
            </button>
            <button
              aria-label="Toggle conversations"
              onClick={() => list(!recent)}
            >
              <PanelLeft />
            </button>
            <ChefHat className="avatar" />
            <div>
              <b>Genie · Twiggy AI</b>
              <small>
                {thread.messages[0]?.text || "Your food ordering assistant"}
              </small>
            </div>
          </div>
          <div className="row">
            <button
              aria-label="Start new chat"
              disabled={busy}
              onClick={() => switchTo(blank())}
            >
              <Plus />
            </button>
            <button
              aria-label="Toggle cart"
              onClick={() => (panel === "Cart" ? show("") : open("Cart"))}
            >
              <ShoppingBag />
            </button>
          </div>
        </header>
        <div
          className="feed"
          ref={scroll}
          onScroll={({ currentTarget: s }) =>
            jump(s.scrollHeight - s.scrollTop - s.clientHeight > 100)
          }
        >
          {!thread.messages.length && (
            <section className="welcome">
              {notice && <p role="status">{notice}</p>}
              <ChefHat className="avatar" />
              <h1>
                What are you <em>craving</em> today?
              </h1>
              <p>
                Tell me what you’d like to eat, your budget and any dietary
                restrictions.
              </p>
              <div className="suggest">
                {prompts.map(([Icon, title]) => (
                  <button
                    disabled={busy}
                    key={title}
                    onClick={() => send(title)}
                  >
                    <Icon />
                    {title}
                  </button>
                ))}
              </div>
            </section>
          )}
          {thread.messages.map((m, i) => (
            <Bubble
              key={(thread.id || "new") + i}
              message={m}
              busy={busy}
              send={i === thread.messages.length - 1 && !preview ? send : null}
            />
          ))}
          {draft && (
            <div className="content">
              {draft.replace(/\[\[dish:[\s\S]*$|\[\[(?:d|di|dis|dish)?$|\[$/, "")}
            </div>
          )}
          {progress && <p role="status">{progress}</p>}
          {preview && (
            <Checkout quote={preview} second={second} busy={busy} send={send} />
          )}
          {warning && <p role="alert">{warning}</p>}
        </div>
        {down && (
          <button aria-label="Scroll to bottom" onClick={() => jump(false)}>
            <ArrowDown />
          </button>
        )}
        {error && (
          <div role="alert">
            {error} <button onClick={() => open("Cart")}>Check cart</button>{" "}
            <button onClick={() => open("Tracking")}>Check latest order</button>
          </div>
        )}
        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            send(input);
          }}
        >
          <textarea
            ref={field}
            rows={2}
            maxLength={4000}
            aria-label="Message"
            value={input}
            onChange={(e) => type(e.target.value)}
            placeholder="Ask Twiggy what you'd like to eat..."
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault();
                send(input);
              }
            }}
          />
          <button
            className="primary"
            disabled={busy || !input.trim()}
            aria-label="Send"
          >
            <Send />
          </button>
        </form>
      </section>
      {panel && (
        <aside className="context">
          <div className="spread">
            <h3>{panel}</h3>
            <button aria-label="Close panel" onClick={() => show("")}>
              <X />
            </button>
          </div>
          <div className="tabs">
            {["Preferences", "Cart", "Tracking"].map((t) => (
              <button
                key={t}
                className={panel === t ? "active" : ""}
                onClick={() => open(t)}
              >
                {t}
              </button>
            ))}
          </div>
          {panel === "Cart" &&
            (error && !cart ? (
              <button disabled={busy} onClick={() => update()}>
                Refresh cart
              </button>
            ) : (
              <Cart {...{ cart, update, busy, send }} />
            ))}
          {panel === "Preferences" && (
            <>
              <h3>{user.name}</h3>
              {Object.entries({
                City: user.city,
                Diet: user.diet,
                Allergens: user.allergens?.join(", "),
                Budget: user.budget != null ? "₹" + user.budget : null,
                Address: user.address,
              }).map(([k, v]) => (
                <p key={k}>
                  <small>{k}</small>
                  {v || "Not set"}
                </p>
              ))}
              <Link className="outline" to="/profile">
                Edit preferences
              </Link>
            </>
          )}
          {panel === "Tracking" && (
            <>
              {current ? (
                <Tracking order={current} api={api} />
              ) : (
                <p>
                  {latest.error?.message ||
                    (latest.isFetching ? "Loading…" : "No orders yet.")}
                </p>
              )}
              <Link to="/orders">My orders</Link>
            </>
          )}
          {error && <p role="alert">{error}</p>}
        </aside>
      )}
    </main>
  );
}
