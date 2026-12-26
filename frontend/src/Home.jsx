import { useState } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import {
  ChefHat,
  Menu,
  X,
  ArrowRight,
  Sparkles,
  MessageCircle,
  Clock,
  ShieldCheck,
  Leaf,
  IndianRupee,
  MapPin,
  ShoppingBag,
  Search,
  TriangleAlert,
  CirclePlay,
} from "lucide-react";
export function Logo() {
  return (
    <Link className="logo" to="/">
      <ChefHat size={40} strokeWidth={2.5} />
      Twiggy
    </Link>
  );
}
const links = (
  <>
    <a href="#home">Home</a>
    <a href="#how">How It Works</a>
    <a href="#features">Features</a>
    <a href="#about">About</a>
  </>
);
const steps = [
  [
    MessageCircle,
    "Tell us your craving",
    "Share a dish, your budget and any food restrictions.",
  ],
  [
    Search,
    "Explore your options",
    "Compare matching dishes and estimated delivery times.",
  ],
  [
    ShoppingBag,
    "Review and confirm",
    "Check every item and fee before placing your order.",
  ],
];
const features = [
  [Sparkles, "AI food discovery"],
  [IndianRupee, "Budget filters"],
  [Leaf, "Dietary preferences"],
  [TriangleAlert, "Allergen filters"],
  [Clock, "Delivery estimates"],
  [ShieldCheck, "Explicit checkout approval"],
  [MapPin, "Live order tracking"],
  [MessageCircle, "Conversational ordering"],
];
export default function Home({ signed }) {
  const [open, toggle] = useState(false);
  const start = signed ? "/chat" : "/signup";
  return (
    <main id="home">
      <header className="wrap top">
        <Logo />
        <nav className={open ? "open" : ""} onClick={() => toggle(false)}>
          {links}
        </nav>
        <div className="row">
          {!signed && <Link to="/login">Sign In</Link>}
          <Link className="primary" to={start}>
            {signed ? "Open Chat" : "Sign Up"}
          </Link>
          <button
            className="mobile"
            aria-label="Navigation"
            aria-expanded={open}
            onClick={() => toggle(!open)}
          >
            {open ? <X /> : <Menu />}
          </button>
        </div>
      </header>
      <section className="wrap hero">
        <div>
          <span className="badge">
            <Sparkles size={17} /> AI-powered food ordering
          </span>
          <h1>
            Great Food.
            <br />
            Just One
            <br />
            <em>Conversation</em>
            <br />
            Away.
          </h1>
          <p>
            Tell Twiggy what you’re craving, your budget and your dietary
            preferences. Our AI assistant helps you find and order the right
            meal in seconds.
          </p>
          <div className="row">
            <Link className="primary" to={start}>
              Start Ordering <ArrowRight />
            </Link>
            <a className="outline" href="#how">
              <CirclePlay />
              How It Works
            </a>
          </div>
        </div>
        <motion.img
          initial={useReducedMotion() ? false : { opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          src="/feast.png"
          alt="Illustrated cheeseburger, pizza, golden fries and a cold drink"
        />
      </section>
      <section className="paper" id="how">
        <div className="wrap block">
          <span className="over">Three simple steps</span>
          <h2>
            How it <em>works</em>
          </h2>
          <div className="grid3">
            {steps.map(([Icon, title, desc], i) => (
              <article key={title}>
                <Icon />
                <small>0{i + 1}</small>
                <h3>{title}</h3>
                <p>{desc}</p>
              </article>
            ))}
          </div>
          <div className="sample">
            <strong>Example conversation</strong>
            <p className="mine">
              Find me something spicy under ₹300 that arrives in 30 minutes. I’m
              vegetarian and allergic to peanuts.
            </p>
            <p>
              <ChefHat /> I’ll check vegetarian options, listed allergens and
              delivery estimates. Would you prefer rice or a wrap?
            </p>
          </div>
        </div>
      </section>
      <section id="features" className="wrap block">
        <span className="over">Features</span>
        <h2>Order on your terms</h2>
        <div className="grid4">
          {features.map(([Icon, title]) => (
            <article key={title}>
              <Icon />
              {title}
            </article>
          ))}
        </div>
        <p>
          Delivery times are estimates. Allergen filters rely on menu data and
          can’t assess cross-contact.
        </p>
      </section>
      <section className="block banner">
        <h2>Hungry? Just ask Twiggy.</h2>
        <Link className="primary" to={start}>
          Get Started <ArrowRight />
        </Link>
      </section>
      <footer className="wrap block" id="about">
        <Logo />
        <p>
          Twiggy is a conversational food ordering project for the India AI Open
          challenge.
        </p>
        <div className="row">{links}</div>© {new Date().getFullYear()} Twiggy
      </footer>
    </main>
  );
}
