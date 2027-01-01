import { Analytics } from "./Analytics";
import { Operations } from "./Operations";
import { Menu, X, LayoutDashboard, Settings2, ChartColumn } from "lucide-react";
import { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  QueryClientProvider,
  useMutation,
  useQuery,
} from "@tanstack/react-query";
import { Quality } from "./Quality";
import { Activity, GitCompareArrows } from "lucide-react";
import { Approvals } from "./Approvals";
import { ClipboardCheck } from "lucide-react";
import { Matching } from "./Matching";
import { BrowserRouter, NavLink, useLocation } from "react-router-dom";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import {
  Layers3,
  ArrowRight,
  Database,
  Users,
  LogOut,
  Eye,
  EyeOff,
  Plus,
  ShieldCheck,
  Building2,
  Server,
  Boxes,
} from "lucide-react";
import { api, client, type Profile } from "./api";
import "./style.css";
import "./workspace.css";
function Logo() {
  return (
    <div className="logo">
      <Layers3 size={31} />
      SupplyGuard <span>AI</span>
    </div>
  );
}
function MapArt() {
  return (
    <svg viewBox="0 0 520 270" className="map" aria-hidden="true">
      <defs>
        <pattern id="grid" width="84" height="44" patternUnits="userSpaceOnUse">
          <path d="M0 0L84 44M0 44L84 0" stroke="#8ee6da" opacity=".13" />
        </pattern>
        <g id="box">
          <path fill="#19857f" d="M0 0L44 23V71L0 48Z" />
          <path fill="#0b555b" d="M44 23L88 0V48L44 71Z" />
          <path fill="#7ce4cf" d="M0 0L44 -23L88 0L44 23Z" />
          <path
            fill="none"
            stroke="#d5fff5"
            strokeWidth="6"
            d="M23 -12L67 11V27"
          />
          <path stroke="#96ecdd" strokeWidth="3" d="M10 38L25 46M10 32L20 37" />
        </g>
      </defs>
      <path fill="url(#grid)" d="M0 0H520V270H0Z" />
      <path
        fill="none"
        stroke="#72dfca"
        strokeWidth="2"
        strokeDasharray="6 6"
        d="M10 194L151 120L305 201L491 104M151 120L309 39L463 119"
      />
      {[
        [10, 194],
        [151, 120],
        [305, 201],
        [491, 104],
        [309, 39],
      ].map(([x, y]) => (
        <circle
          key={x}
          cx={x}
          cy={y}
          r="6"
          fill="#74f5cb"
          stroke="#147d76"
          strokeWidth="4"
        />
      ))}
      <use href="#box" x="334" y="78" />
      <use href="#box" x="243" y="78" />
      <use href="#box" x="289" y="102" />
      <use href="#box" x="289" y="52" />
      <use href="#box" transform="translate(64 95) scale(.8)" />
    </svg>
  );
}
const schema = z.object({
  email: z.string().trim().email(),
  password: z.string().min(1).max(256),
});
function Login() {
  const [show, toggle] = useState(false);
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm({ resolver: zodResolver(schema) });
  const login = useMutation({
    mutationFn: (v: z.infer<typeof schema>) => api<Profile>("auth/login", v),
    onSuccess: (u) => client.setQueryData(["me"], u),
  });
  return (
    <main className="login">
      <section className="story">
        <Logo />
        <div>
          <small>SUPPLY CHAIN OPERATIONS</small>
          <h1>
            Know where your
            <br />
            data <em>comes from.</em>
          </h1>
          <MapArt />
        </div>
        <div className="row note">
          <ShieldCheck size={18} /> Organisation-specific access
        </div>
      </section>
      <section className="credentials">
        <form onSubmit={handleSubmit((v) => login.mutate(v))} noValidate>
          <small>WORKSPACE ACCESS</small>
          <h2>Sign in</h2>
          <p>Use your organisation’s SupplyGuard account.</p>
          <label htmlFor="email">Email address</label>
          <input
            id="email"
            type="email"
            placeholder="name@company.com"
            autoComplete="username"
            {...register("email")}
          />
          <label htmlFor="password">Password</label>
          <div className="relative">
            <input
              id="password"
              type={show ? "text" : "password"}
              autoComplete="current-password"
              placeholder="Enter your password"
              {...register("password")}
            />
            <button
              className="peek"
              type="button"
              aria-label={show ? "Hide password" : "Show password"}
              onClick={() => toggle(!show)}
            >
              {show ? <EyeOff /> : <Eye />}
            </button>
          </div>
          {(login.error || errors.email || errors.password) && (
            <p role="alert">
              {login.error?.message || "Enter a valid email and password."}
            </p>
          )}
          <button className="primary" disabled={login.isPending}>
            {login.isPending ? "Signing in…" : "Sign in"}
            <ArrowRight size={18} />
          </button>
          <p className="help">
            Need access? Contact your workspace administrator.
          </p>
        </form>
      </section>
    </main>
  );
}
type Source = { id: string; name: string; domain: string };
function Sources({ user }: { user: Profile }) {
  const [open, set] = useState(false);
  const { data, error, isPending, refetch } = useQuery({
    queryKey: ["sources", user.org_id],
    queryFn: () => api<Source[]>("sources"),
  });
  const add = useMutation({
    mutationFn: (v: FormData) =>
      api("sources", Object.fromEntries(v), user.csrf),
    onSuccess: () => {
      set(false);
      refetch();
    },
  });
  return (
    <>
      <div className="heading">
        <h1>Data sources</h1>
        {user.role !== "analyst" && !open && (
          <button
            className="primary"
            onClick={() => {
              add.reset();
              set(true);
            }}
          >
            <Plus size={17} />
            Register source
          </button>
        )}
      </div>
      <p>Keep a directory of the systems that supply your records.</p>
      {open && (
        <form
          className="card"
          onSubmit={(e) => {
            e.preventDefault();
            add.mutate(new FormData(e.currentTarget));
          }}
        >
          <h3>Register a source</h3>
          <p>Register the source here, then import files under Datasets.</p>
          <label>
            Source name
            <input
              name="name"
              placeholder="e.g. Warehouse ERP"
              minLength={2}
              maxLength={80}
              required
            />
          </label>
          <label>
            Domain
            <select name="domain">
              {[
                "Products",
                "Suppliers",
                "Purchase orders",
                "Shipments",
                "Inventory",
              ].map((d) => (
                <option key={d}>{d}</option>
              ))}
            </select>
          </label>
          {add.error && <p role="alert">{add.error.message}</p>}
          <div className="row mt-6">
            <button className="primary" disabled={add.isPending}>
              Save source
            </button>
            <button type="button" onClick={() => set(false)}>
              Cancel
            </button>
          </div>
        </form>
      )}
      <section className="card">
        {isPending ? (
          "Loading sources…"
        ) : error ? (
          <p role="alert">
            {error.message} <button onClick={() => refetch()}>Retry</button>
          </p>
        ) : !data.length ? (
          <div className="empty">
            <Boxes size={42} />
            <h3>No sources registered</h3>
            <p>
              {user.role === "analyst"
                ? "An administrator or steward can add a source."
                : "Register the first source for your organisation."}
            </p>
          </div>
        ) : (
          data.map((d) => (
            <div className="entry" key={d.id}>
              <Database size={18} />
              <strong>{d.name}</strong>
              <span>{d.domain}</span>
            </div>
          ))
        )}
      </section>
    </>
  );
}
function Team() {
  const { data, error } = useQuery({
    queryKey: ["members"],
    queryFn: () => api<Pick<Profile, "name" | "email" | "role">[]>("members"),
  });
  return (
    <>
      <h1>Workspace members</h1>
      <section className="card">
        {error ? (
          <p role="alert">{error.message}</p>
        ) : (
          (data?.map((u) => (
            <div className="entry" key={u.email}>
              <strong>{u.email}</strong>
              <span>{u.role}</span>
            </div>
          )) ?? "Loading members…")
        )}
      </section>
    </>
  );
}
import { Datasets } from "./Datasets";
import { Files } from "lucide-react";
function Workspace({ user }: { user: Profile }) {
  const { pathname } = useLocation();
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    document
      .querySelector(".shell nav a.active")
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [pathname, expanded]);
  const health = useQuery({
    queryKey: ["status"],
    queryFn: () => api<{ pgvector: string }>("health"),
    refetchInterval: 30000,
  });
  const logout = useMutation({
    mutationFn: () => api("auth/logout", {}, user.csrf),
    onSuccess: () => {
      client.clear();
      location.replace("/");
    },
  });
  useEffect(() => {
    const timer = setInterval(
      () => {
        if (!document.hidden)
          api<Profile>("auth/refresh", {}, user.csrf)
            .then((u) => client.setQueryData(["me"], u))
            .catch(() => client.invalidateQueries({ queryKey: ["me"] }));
      },
      20 * 60 * 1000,
    );
    return () => clearInterval(timer);
  }, [user.csrf]);
  return (
    <main className="shell">
      <a className="skipWorkspace" href="#workspace-content">
        Skip to content
      </a>
      <aside>
        <Logo />
        <button
          className="navToggle"
          aria-expanded={expanded}
          aria-controls="workspace-nav"
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? <X size={18} /> : <Menu size={18} />} Menu
        </button>
        <nav
          id="workspace-nav"
          aria-label="Workspace"
          className={expanded ? "expanded" : ""}
          onClick={(e) => {
            if ((e.target as Element).closest("a")) setExpanded(false);
          }}
        >
          <span className="navLabel">Workspace</span>
          <NavLink to="/">
            <LayoutDashboard />
            Overview
          </NavLink>
          <NavLink to="/sources">
            <Database />
            Data sources
          </NavLink>
          <NavLink to="/datasets">
            <Files />
            Datasets
          </NavLink>
          <span className="navLabel">Review</span>
          <NavLink to="/quality">
            <Activity />
            Data quality
          </NavLink>
          <NavLink to="/matching">
            <GitCompareArrows />
            Product matching
          </NavLink>
          <NavLink to="/approvals">
            <ClipboardCheck /> Approvals
          </NavLink>
          <span className="navLabel">Insights</span>
          <NavLink to="/analytics">
            <ChartColumn />
            SQL copilot
          </NavLink>
          <NavLink to="/operations">
            <Settings2 />
            Operations
          </NavLink>

          {user.role === "admin" && (
            <NavLink to="/members">
              <Users />
              Members
            </NavLink>
          )}
        </nav>
        <footer>
          <b>{user.name}</b>
          <div>{user.email}</div>
          <button onClick={() => logout.mutate()}>
            <LogOut size={16} />
            Sign out
          </button>
          {logout.error && <p role="alert">{logout.error.message}</p>}
        </footer>
      </aside>
      <section className="workspace">
        <header>
          <Building2 size={19} />
          {user.organisation}
          <span>{user.role}</span>
        </header>
        <article id="workspace-content" tabIndex={-1}>
          {pathname === "/" || pathname === "/operations" ? (
            <Operations
              key={pathname + user.email}
              user={user}
              diagnostics={pathname === "/operations"}
            />
          ) : pathname === "/analytics" ? (
            <Analytics key={user.email} user={user} />
          ) : pathname === "/approvals" ? (
            <Approvals user={user} />
          ) : pathname === "/matching" ? (
            <Matching key={user.org_id} user={user} />
          ) : pathname === "/quality" ? (
            <Quality key={user.org_id} user={user} />
          ) : pathname === "/datasets" ? (
            <Datasets key={user.org_id} user={user} />
          ) : pathname === "/members" && user.role === "admin" ? (
            <Team />
          ) : (
            <Sources user={user} />
          )}
          <div className="row status">
            <Server size={16} />
            {health.error
              ? "Service unavailable. Retrying…"
              : health.data
                ? "PostgreSQL connected · pgvector " + health.data.pgvector
                : "Checking connection…"}
          </div>
        </article>
      </section>
    </main>
  );
}
function App() {
  const q = useQuery({
    queryKey: ["me"],
    queryFn: () => api<Profile | null>("auth/me"),
    refetchOnWindowFocus: true,
  });
  if (q.error || q.isPending)
    return (
      <div className="empty">
        {q.error ? (
          <>
            <p role="alert">{q.error.message}</p>
            <button onClick={() => q.refetch()}>Retry connection</button>
          </>
        ) : (
          "Opening workspace…"
        )}
      </div>
    );
  return q.data ? <Workspace user={q.data} /> : <Login />;
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </QueryClientProvider>,
);
