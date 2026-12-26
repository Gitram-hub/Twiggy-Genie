import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Minus, Plus, Trash2, ArrowLeft, ShoppingBag } from "lucide-react";
import { Logo } from "./Home";
const stages = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];
function Status({ status }) {
  return (
    <span className={"badge " + status}>{status.replaceAll("_", " ")}</span>
  );
}
export function Tracking({ api, order }) {
  const [live, set] = useState(order),
    [error, fail] = useState("");
  const id = order.order_id;
  useEffect(() => {
    set(order);
    fail("");
    if (["DELIVERED", "CANCELLED"].includes(order.status)) return;
    const ctrl = new AbortController();
    let timer,
      terminal = false;
    async function connect() {
      try {
        await api(
          "orders/" + encodeURIComponent(id) + "/stream",
          "GET",
          undefined,
          ctrl.signal,
          (type, data) => {
            if (type === "order") {
              set(data);
              fail("");
              terminal = ["DELIVERED", "CANCELLED"].includes(data.status);
            }
          },
        );
      } catch (e) {
        if (!ctrl.signal.aborted && !terminal) fail(e.message);
      }
      if (!terminal && !ctrl.signal.aborted) timer = setTimeout(connect, 5000);
    }
    connect();
    return () => {
      ctrl.abort();
      clearTimeout(timer);
    };
  }, [api, id, order]);
  return (
    <section aria-live="polite">
      <h3>Order {id}</h3>
      <Status status={live.status} />
      {live.status !== "CANCELLED" && (
        <ol className="timeline">
          {stages.map((stage, i) => (
            <li
              className={i <= stages.indexOf(live.status) ? "done" : ""}
              key={stage}
            >
              {stage.replaceAll("_", " ").toLowerCase()}
            </li>
          ))}
        </ol>
      )}
      {error && <p role="alert">{error} Reconnecting…</p>}
    </section>
  );
}
export function Cart({ cart, update, busy, send, quote }) {
  if (!cart) return <p>Loading cart…</p>;
  if (!cart.items.length)
    return (
      <div className="center">
        <ShoppingBag />
        <p>Your cart is empty.</p>
      </div>
    );
  return (
    <div className="cart">
      <h3>{cart.restaurant?.name}</h3>
      {cart.items.map(
        ({ item_id: id, name, quantity: q, unit_price, line_total }) => (
          <section key={id}>
            <b>{name}</b>
            <div className="spread">
              <span>
                {q} × ₹{unit_price}
              </span>
              ₹{line_total}
            </div>
            {update && (
              <div className="row">
                {[
                  [Minus, q - 1, "Decrease"],
                  [Plus, q + 1, "Increase"],
                  [Trash2, null, "Remove"],
                ].map(([Icon, n, label]) => (
                  <button
                    key={label}
                    aria-label={label + " " + name}
                    disabled={busy || n === 0 || n > 20}
                    onClick={() => update(id, n)}
                  >
                    <Icon size={17} />
                  </button>
                ))}
              </div>
            )}
          </section>
        ),
      )}
      {[
        ["Subtotal", cart.subtotal],
        ["Delivery", cart.delivery_fee],
        ["Taxes", cart.taxes],
        ["Total", quote?.final_payable ?? cart.total],
      ].map(([k, v]) => (
        <div className="spread" key={k}>
          <span>{k}</span>
          <strong>₹{v}</strong>
        </div>
      ))}
      <p>{cart.address}</p>
      {quote ? (
        <p>Estimated delivery in {quote.eta_minutes} minutes</p>
      ) : (
        <button
          className="primary"
          disabled={busy}
          onClick={() => send("Preview my order")}
        >
          Preview order
        </button>
      )}
    </div>
  );
}
export function Checkout({ quote, second, send, busy }) {
  const expires = Date.parse(quote.confirmation_expires_at);
  const [expired, set] = useState(Date.now() >= expires);
  useEffect(() => {
    const remaining = expires - Date.now();
    set(remaining <= 0);
    if (remaining <= 0) return undefined;
    const timer = setTimeout(() => set(true), remaining);
    return () => clearTimeout(timer);
  }, [expires]);
  return (
    <article className="quote">
      <h3>Order preview</h3>
      <Cart cart={quote.cart} quote={quote} />
      {expired ? (
        <p role="alert">
          Preview expired. Request a new preview from your cart.
        </p>
      ) : (
        <>
          <p>
            {second
              ? "Second approval required for this high-value order."
              : quote.requires_additional_confirmation
                ? "This order requires two separate approvals."
                : "Confirm to place this order."}
          </p>
          <button
            className="primary"
            disabled={busy}
            onClick={() =>
              send(second ? "Confirm high-value order" : "Confirm the order")
            }
          >
            {second ? "Confirm high-value order" : "Confirm order"}
          </button>
        </>
      )}
    </article>
  );
}
function Receipt({ api, order, refresh }) {
  const [track, toggle] = useState(false),
    [error, fail] = useState(""),
    [busy, set] = useState(false);
  const { order_id: id, restaurant_id: rid, status } = order;
  const restaurant = useQuery({
    queryKey: ["restaurant", rid],
    enabled: !!rid,
    queryFn: () => api("restaurants/" + encodeURIComponent(rid)),
    staleTime: 60000,
  });
  async function cancel() {
    if (!window.confirm("Cancel order " + id + "?")) return;
    set(true);
    fail("");
    try {
      await api("orders/" + encodeURIComponent(id) + "/cancel", "POST", {});
    } catch (e) {
      fail(e.message);
    }
    await refresh();
    set(false);
  }
  return (
    <article>
      <Status status={status} />
      <h3>{restaurant.data?.name || rid}</h3>
      <p>
        Order {id} · {new Date(order.created_at).toLocaleString()}
      </p>
      {order.items.map((i) => (
        <div key={i.item_id}>
          {i.quantity} × {i.name}
        </div>
      ))}
      <strong>Total ₹{order.total}</strong>
      <div className="row">
        <button className="outline" onClick={() => toggle(!track)}>
          {track ? "Hide tracking" : "Track order"}
        </button>
        {order.cancellable && stages.slice(0, 3).includes(status) && (
          <button disabled={busy} onClick={cancel}>
            Cancel order
          </button>
        )}
      </div>
      {track && <Tracking api={api} order={order} />}
      {error && <p role="alert">{error}</p>}
    </article>
  );
}
export function Orders({ api }) {
  const list = useQuery({
    queryKey: ["orders"],
    queryFn: ({ signal }) => api("orders", "GET", undefined, signal),
  });
  return (
    <main className="wrap orders">
      <header className="top">
        <Logo />
        <Link to="/chat">
          <ArrowLeft /> Back to chat
        </Link>
      </header>
      <h1>My orders</h1>
      {list.isPending && <p>Loading orders…</p>}
      {list.error && (
        <p role="alert">
          {list.error.message}
          <button onClick={() => list.refetch()}>Retry</button>
        </p>
      )}
      {list.data?.length === 0 && <p>No orders yet.</p>}
      {list.data?.map((o) => (
        <Receipt key={o.order_id} api={api} order={o} refresh={list.refetch} />
      ))}
    </main>
  );
}
