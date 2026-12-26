import { useState, useEffect, useMemo, lazy, Suspense } from "react";
import { BrowserRouter, Routes, Route, Navigate, Link } from "react-router-dom";
import {
  useQuery,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { client, key } from "./api";
import Home from "./Home";
import Account from "./Account";
const Chat = lazy(() => import("./Chat"));
const Orders = lazy(() =>
  import("./Commerce").then((m) => ({ default: m.Orders })),
);
function clearLocalChats() {
  for (const name of Object.keys(sessionStorage)) {
    if (name.startsWith("twiggy-history-")) sessionStorage.removeItem(name);
  }
}
export default function App() {
  const [token, set] = useState(() => localStorage.getItem(key));
  const [notice, note] = useState("");
  function login(value, message = "") {
    clearLocalChats();
    if (value) localStorage.setItem(key, value);
    else localStorage.removeItem(key);
    set(value);
    note(message);
  }
  useEffect(() => {
    function sync(e) {
      if (e.key === key || e.key === null) {
        clearLocalChats();
        set(localStorage.getItem(key));
        note("");
      }
    }
    window.addEventListener("storage", sync);
    if (!token) return () => window.removeEventListener("storage", sync);
    let delay;
    try {
      delay =
        JSON.parse(
          atob(token.split(".")[1].replaceAll("-", "+").replaceAll("_", "/")),
        ).exp *
          1000 -
        Date.now();
    } catch {
      delay = 0;
    }
    const timer = setTimeout(
      () => login(null, "Session expired. Sign in again."),
      Math.min(delay, 2147483647),
    );
    return () => {
      clearTimeout(timer);
      window.removeEventListener("storage", sync);
    };
  }, [token]);
  return (
    <BrowserRouter>
      <Session key={token || "guest"} {...{ token, login, notice }} />
    </BrowserRouter>
  );
}
function Session({ token, login, notice }) {
  const [cache] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { retry: false, refetchOnWindowFocus: false },
        },
      }),
  );
  const api = useMemo(
    () =>
      client(token, () => {
        if (localStorage.getItem(key) === token)
          login(null, "Session expired. Sign in again.");
      }),
    [token],
  );
  const profile = useQuery(
    {
      queryKey: ["profile"],
      enabled: !!token,
      queryFn: ({ signal }) => api("profile", "GET", undefined, signal),
    },
    cache,
  );
  const props = {
    api,
    login,
    notice,
    user: profile.data,
    logout: () => login(null),
  };
  function protect(page) {
    if (!token) return <Navigate replace to="/login" />;
    if (profile.error)
      return (
        <main className="center">
          <p role="alert">{profile.error.message}</p>
          <button onClick={() => profile.refetch()}>Retry</button>
          <button onClick={props.logout}>Logout</button>
        </main>
      );
    return profile.data ? page : <p role="status">Loading account…</p>;
  }
  return (
    <QueryClientProvider client={cache}>
      <Suspense fallback={<p role="status">Loading…</p>}>
        <Routes>
          <Route path="/" element={<Home signed={!!token} />} />
          {["login", "signup"].map((mode) => (
            <Route
              key={mode}
              path={"/" + mode}
              element={
                token ? (
                  <Navigate replace to="/chat" />
                ) : (
                  <Account key={mode} mode={mode} {...props} />
                )
              }
            />
          ))}
          <Route
            path="/profile"
            element={protect(<Account mode="profile" {...props} />)}
          />
          <Route path="/chat" element={protect(<Chat {...props} />)} />
          <Route path="/orders" element={protect(<Orders {...props} />)} />
          <Route
            path="*"
            element={
              <main className="center">
                <h1>Page not found</h1>
                <Link className="primary" to="/">
                  Back to Home
                </Link>
              </main>
            }
          />
        </Routes>
      </Suspense>
    </QueryClientProvider>
  );
}
