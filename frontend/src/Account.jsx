import { useState } from "react";
import { Link } from "react-router-dom";
import { Eye, EyeOff, ArrowLeft } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { Logo } from "./Home";
export default function Account({
  mode,
  api,
  user = {},
  login,
  notice,
  logout,
}) {
  const edit = mode === "profile",
    signup = mode === "signup";
  const [show, toggle] = useState(false),
    [busy, setBusy] = useState(false),
    [error, fail] = useState(""),
    [saved, save] = useState(false);
  const cache = useQueryClient();
  async function submit(e) {
    e.preventDefault();
    if (busy) return;
    const data = Object.fromEntries(new FormData(e.currentTarget));
    save(false);
    fail("");
    if (signup && data.password !== data.confirm)
      return fail("Passwords do not match.");
    delete data.confirm;
    if (edit || signup) {
      data.name = data.name.trim();
      if (!data.name) return fail("Enter your full name.");
      data.allergens = data.allergens
        .split(",")
        .map((a) => a.trim().toLowerCase().replaceAll(" ", "_"))
        .filter(Boolean);
      if (data.allergens.length > 30) return fail("Enter up to 30 allergens.");
      for (const k of ["budget", "lat", "lng"])
        if (data[k]) data[k] = Number(data[k]);
        else if (edit) data[k] = null;
        else delete data[k];
    }
    setBusy(true);
    try {
      if (edit) {
        cache.setQueryData(["profile"], await api("profile", "PATCH", data));
        save(true);
      } else {
        const result = await api("auth/" + mode, "POST", data);
        if (!result.access_token)
          throw Error("No session returned. Please sign in.");
        login(result.access_token, signup ? "Account created." : "");
      }
    } catch (e) {
      fail(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="account">
      <aside>
        <Logo />
        <img src="/feast.png" alt="" />
        <h2>
          Great food.
          <br />
          <em>Just ask Twiggy.</em>
        </h2>
      </aside>
      <section>
        <form onSubmit={submit}>
          <Link to={edit ? "/chat" : "/"}>
            <ArrowLeft />
            Back to {edit ? "chat" : "Home"}
          </Link>
          <h1>
            {edit
              ? "Your profile"
              : signup
                ? "Create an account"
                : "Welcome back"}
          </h1>
          <p>
            {edit
              ? user.email
              : signup
                ? "Set your food preferences to get started."
                : "Sign in to continue ordering."}
          </p>
          {!edit && notice && <p role="status">{notice}</p>}
          {(edit || signup) && (
            <label>
              Full name
              <input
                name="name"
                autoComplete="name"
                defaultValue={user.name}
                maxLength={100}
                required
              />
            </label>
          )}
          {!edit && (
            <>
              <label>
                Email
                <input
                  type="email"
                  name="email"
                  autoComplete="email"
                  required
                />
              </label>
              <label>
                Password
                <span className="pass">
                  <input
                    type={show ? "text" : "password"}
                    name="password"
                    autoComplete={signup ? "new-password" : "current-password"}
                    minLength={signup ? 8 : 1}
                    maxLength={128}
                    placeholder={signup ? "At least 8 characters" : ""}
                    required
                  />
                  <button
                    type="button"
                    aria-label={show ? "Hide password" : "Show password"}
                    onClick={() => toggle(!show)}
                  >
                    {show ? <EyeOff /> : <Eye />}
                  </button>
                </span>
              </label>
              {signup && (
                <label>
                  Confirm password
                  <input
                    name="confirm"
                    type={show ? "text" : "password"}
                    autoComplete="new-password"
                    required
                  />
                </label>
              )}
            </>
          )}
          {(edit || signup) && (
            <>
              <div className="pair">
                <label>
                  City
                  <select name="city" defaultValue={user.city}>
                    {[
                      "Bengaluru",
                      "Mumbai",
                      "Delhi",
                      "Hyderabad",
                      "Chennai",
                      "Pune",
                    ].map((c) => (
                      <option key={c}>{c}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Diet
                  <select name="diet" defaultValue={user.diet}>
                    {Object.entries({
                      veg: "Vegetarian",
                      nonveg: "Non-vegetarian",
                      jain: "Jain",
                      eggetarian: "Eggetarian",
                    }).map(([v, label]) => (
                      <option key={v} value={v}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <label>
                Delivery address
                <input
                  name="address"
                  defaultValue={user.address}
                  placeholder="Optional"
                />
              </label>
              <div className="pair">
                <label>
                  Allergens
                  <input
                    name="allergens"
                    placeholder="Peanut, milk"
                    defaultValue={user.allergens?.join(", ")}
                  />
                </label>
                <label>
                  Budget (₹)
                  <input
                    type="number"
                    min="0"
                    name="budget"

                    defaultValue={user.budget}
                    placeholder="Optional"
                  />
                </label>
              </div>
              {edit && (
                <div className="pair">
                  {[
                    ["lat", "Latitude", 90],
                    ["lng", "Longitude", 180],
                  ].map(([k, title, max]) => (
                    <label key={k}>
                      {title}
                      <input
                        name={k}
                        type="number"
                        step="any"
                        max={max}
                        min={-max}

                        defaultValue={user[k]}
                      />
                    </label>
                  ))}
                </div>
              )}
            </>
          )}
          {error && <p role="alert">{error}</p>}
          {saved && <p role="status">Preferences saved.</p>}
          <button className="primary" disabled={busy}>
            {busy
              ? "Please wait…"
              : edit
                ? "Save preferences"
                : signup
                  ? "Sign Up"
                  : "Sign In"}
          </button>
          {edit ? (
            <button type="button" onClick={logout}>
              Logout
            </button>
          ) : (
            <p>
              {signup ? "Already registered?" : "New to Twiggy?"}{" "}
              <Link to={signup ? "/login" : "/signup"}>
                {signup ? "Sign In" : "Create Account"}
              </Link>
            </p>
          )}
        </form>
      </section>
    </main>
  );
}
